# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The GPU temperature page. It opens from Settings and has no sidebar entry.

Like Settings, every change applies at once (``changed``); there is no Save button."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.constants import APP_NAME
from nv_guardian.gpu_temp import ASLEEP, OK, Card, Reading, Thresholds
from nv_guardian.settings import TEMP_POLL_RANGE, TEMP_RANGE, TEMP_REPEAT_RANGE, Settings
from nv_guardian.sounds import Sound
from nv_guardian.ui.main_window import bold_font, card, page_title, title_font
from nv_guardian.ui.theme import mark_label

BACK = "← Back to Settings"
SHOW = "Show the temperature on the tray icon"
SHOW_NOTE = "White is normal, yellow is warm and red is hot."
BLINK = "Blink when too hot"
SOUND = "Play a sound when too hot"
SOUND_NOTE = "It plays even if notification sounds are muted on your desktop."
CUSTOM = "Custom…"
UNAVAILABLE_NOTE = "The temperature can't be read right now. It needs the NVIDIA driver to be running."
ASLEEP_NOTE = "GPU idle - temperature paused"
RESET = "Reset to card defaults"
TEST_TITLE = "Test alert"
TEST_TEXT = "See and hear what happens when your card gets hot. It stops when you leave this page."
TEST_OFF = f"To use this, first turn on “{SHOW}”."
SIMULATE = "Simulate temperature"
SIMULATE_RANGE = (30, 110)
BANNER = "Simulating {temp}°C - the real temperature is paused."
_CUSTOM_KEY = "custom"


def _note(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label


class _WheelGuard(QObject):
    """Scrolling the page must not change a setting that happens to be under the mouse."""

    def eventFilter(self, widget: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt name)
        if event.type() == QEvent.Type.Wheel and not widget.hasFocus():
            event.ignore()
            return True
        return False


class TemperaturePage(QWidget):
    back_requested = Signal()
    changed = Signal()
    gpu_chosen = Signal(str)     # UUID
    sound_chosen = Signal(str)   # a Sound's key
    custom_requested = Signal()  # the file picker, please
    test_requested = Signal()
    reset_requested = Signal()
    simulate_requested = Signal(object)  # a temperature, or None to stop

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._defaults = Thresholds(0, 0, 0)
        self._available = False
        self._real: int | None = None
        self._cards: tuple[Card, ...] = ()
        self._sounds: list[Sound] = []
        self._sound_key = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        self.back = QPushButton(BACK)
        self.back.clicked.connect(lambda: self.back_requested.emit())
        layout.addWidget(self.back, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(page_title("GPU temperature"))
        self.banner = self._banner()
        layout.addWidget(self.banner)

        box, bl = card()
        self.now = QLabel("…")
        self.now.setFont(title_font(self.now, 2.0))
        self.details = _note()
        bl.addWidget(self.now)
        bl.addWidget(self.details)
        self.gpu_row = QWidget()
        row = QFormLayout(self.gpu_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.gpu = QComboBox()
        row.addRow("Graphics card:", self.gpu)
        self.gpu_row.setVisible(False)
        bl.addWidget(self.gpu_row)
        layout.addWidget(box)

        box, bl = card()
        self.show_temp = QCheckBox(SHOW)
        bl.addWidget(self.show_temp)
        bl.addWidget(_note(SHOW_NOTE))
        layout.addWidget(box)

        self.options = QWidget()
        ol = QVBoxLayout(self.options)
        ol.setContentsMargins(0, 0, 0, 0)
        ol.setSpacing(14)
        layout.addWidget(self.options)

        box, bl = card()
        title = _note("When it's too hot")
        title.setFont(bold_font(title))
        bl.addWidget(title)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.alert = self._spin(TEMP_RANGE, "°C")
        form.addRow("Too hot from:", self.alert)
        bl.addLayout(form)
        self.blink = QCheckBox(BLINK)
        self.sound_on = QCheckBox(SOUND)
        bl.addWidget(self.blink)
        bl.addWidget(self.sound_on)
        bl.addWidget(_note(SOUND_NOTE))
        self.sound_box = QWidget()
        form = QFormLayout(self.sound_box)
        form.setContentsMargins(0, 0, 0, 0)
        self.sound = QComboBox()
        self.sound.setMaxVisibleItems(16)
        self.test = QPushButton("Test")
        row = QHBoxLayout()
        row.addWidget(self.sound, 1)
        row.addWidget(self.test)
        form.addRow("Sound:", row)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setTracking(False)  # saved when it's let go
        self.volume_label = QLabel()
        self.volume_label.setMinimumWidth(self.volume_label.fontMetrics().horizontalAdvance("100%"))
        row = QHBoxLayout()
        row.addWidget(self.volume, 1)
        row.addWidget(self.volume_label)
        form.addRow("Volume:", row)
        self.sound_problem = _note()
        self.sound_problem.setVisible(False)
        form.addRow(self.sound_problem)
        bl.addWidget(self.sound_box)
        ol.addWidget(box)

        self.advanced = QToolButton()
        self.advanced.setText("Advanced")
        self.advanced.setCheckable(True)
        self.advanced.setAutoRaise(True)
        self.advanced.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced.toggled.connect(self._show_advanced)
        ol.addWidget(self.advanced, alignment=Qt.AlignmentFlag.AlignLeft)
        self.advanced_box, bl = card()
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        self.yellow = self._spin(TEMP_RANGE, "°C")
        self.red = self._spin(TEMP_RANGE, "°C")
        self.poll = self._spin(TEMP_POLL_RANGE, " seconds")
        self.repeat = self._spin(TEMP_REPEAT_RANGE, " seconds")
        self.repeat.setSingleStep(5)
        form.addRow("Yellow from:", self.yellow)
        form.addRow("Red from:", self.red)
        form.addRow("Check the temperature every:", self.poll)
        form.addRow("Repeat the sound at most every:", self.repeat)
        bl.addLayout(form)
        self.reset = QPushButton(RESET)
        self.reset_note = _note()
        bl.addWidget(self.reset, alignment=Qt.AlignmentFlag.AlignLeft)
        bl.addWidget(self.reset_note)
        ol.addWidget(self.advanced_box)
        self._show_advanced(False)

        box, bl = card()
        title = _note(TEST_TITLE)
        title.setFont(bold_font(title))
        bl.addWidget(title)
        self.test_note = _note(TEST_OFF)
        bl.addWidget(self.test_note)
        self.test_box = QWidget()
        tl = QVBoxLayout(self.test_box)
        tl.setContentsMargins(0, 0, 0, 0)
        self.simulate = QCheckBox(SIMULATE)
        tl.addWidget(self.simulate)
        self.simulated = QSlider(Qt.Orientation.Horizontal)
        self.simulated.setRange(*SIMULATE_RANGE)
        self.simulated.setEnabled(False)
        self.simulated_label = QLabel()
        self.simulated_label.setMinimumWidth(
            self.simulated_label.fontMetrics().horizontalAdvance("110°C"))
        row = QHBoxLayout()
        row.addWidget(self.simulated, 1)
        row.addWidget(self.simulated_label)
        tl.addLayout(row)
        # Again here: the one at the top may be scrolled away.
        self.test_banner = self._banner()
        tl.addWidget(self.test_banner)
        bl.addWidget(self.test_box)
        layout.addWidget(box)

        # clicked / activated fire only for the user's own changes; the rest is blocked in load().
        for box in (self.show_temp, self.blink, self.sound_on):
            box.clicked.connect(lambda _on: self.changed.emit())
        for spin in (self.alert, self.yellow, self.red, self.poll, self.repeat):
            spin.valueChanged.connect(lambda _value: self.changed.emit())
        self.volume.sliderMoved.connect(lambda value: self.volume_label.setText(f"{value}%"))
        self.volume.valueChanged.connect(lambda _value: self.changed.emit())
        self.gpu.activated.connect(lambda _i: self.gpu_chosen.emit(self.gpu.currentData()))
        self.sound.activated.connect(self._on_sound)
        self.test.clicked.connect(lambda: self.test_requested.emit())
        self.reset.clicked.connect(lambda: self.reset_requested.emit())
        self.simulate.clicked.connect(self._on_simulate)
        self.simulated.valueChanged.connect(lambda value: self.simulate_requested.emit(value))
        self._guard = _WheelGuard(self)
        for widget in (self.alert, self.yellow, self.red, self.poll, self.repeat, self.volume,
                       self.gpu, self.sound, self.simulated):
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)  # not by the mouse wheel
            widget.installEventFilter(self._guard)

    @staticmethod
    def _banner() -> QLabel:
        label = _note()
        mark_label(label, "warn")
        label.setVisible(False)
        return label

    @staticmethod
    def _spin(limits: tuple[int, int], suffix: str) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(*limits)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)  # "8" on the way to "86" isn't a choice
        return spin

    def _show_advanced(self, on: bool) -> None:
        self.advanced.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.advanced_box.setVisible(on)

    # ---- filling the page ---------------------------------------------------------

    def load(self, settings: Settings, limits: Thresholds, defaults: Thresholds,
             limit: int | None) -> None:
        """``limits``: in use now. ``defaults``: what the card's own limit suggests."""
        self._defaults = defaults
        for widget, value in ((self.alert, limits.alert), (self.yellow, limits.yellow),
                              (self.red, limits.red), (self.poll, settings.temp_poll_seconds),
                              (self.repeat, settings.temp_repeat_seconds),
                              (self.volume, settings.temp_volume)):
            if widget.value() != value:  # otherwise it would undo what's being typed
                widget.blockSignals(True)
                widget.setValue(value)
                widget.blockSignals(False)
        if not self.volume.isSliderDown():
            self.volume_label.setText(f"{settings.temp_volume}%")
        self.show_temp.setChecked(settings.temp_enabled)
        self.blink.setChecked(settings.temp_blink)
        self.sound_on.setChecked(settings.temp_sound_enabled)
        self.reset.setEnabled(limits != defaults)
        suggested = f"{defaults.yellow}, {defaults.red} and {defaults.alert}°C"
        self.reset_note.setText(
            f"Your card is made for up to {limit}°C. Its defaults are {suggested}." if limit
            else f"Your card doesn't say how hot it may get. The defaults are {suggested}.")
        self._enable()

    def apply_to(self, settings: Settings) -> None:
        settings.temp_enabled = self.show_temp.isChecked()
        settings.temp_blink = self.blink.isChecked()
        settings.temp_sound_enabled = self.sound_on.isChecked()
        for name, spin in (("yellow", self.yellow), ("red", self.red), ("alert", self.alert)):
            value = spin.value()
            setattr(settings, f"temp_{name}", 0 if value == getattr(self._defaults, name) else value)
        settings.temp_poll_seconds = self.poll.value()
        settings.temp_repeat_seconds = self.repeat.value()
        settings.temp_volume = self.volume.value()

    def _enable(self) -> None:
        self.show_temp.setEnabled(self._available)
        self.gpu.setEnabled(self._available)
        self.options.setEnabled(self._available and self.show_temp.isChecked())
        self.sound_box.setEnabled(self.sound_on.isChecked())
        usable = self._available and self.show_temp.isChecked()
        self.test_box.setEnabled(usable)
        self.test_note.setText(TEST_TEXT if usable or not self._available else TEST_OFF)

    def set_sounds(self, sounds: list[Sound], current: Sound | None) -> None:
        self._sounds = sounds
        self.sound.clear()
        theme = [s for s in sounds if s.key.startswith("theme:")]
        own = [s for s in sounds if s not in theme]
        for group in (theme, own):
            for sound in group:
                self.sound.addItem(sound.label, sound.key)
            if group:
                self.sound.insertSeparator(self.sound.count())
        self.sound.addItem(CUSTOM, _CUSTOM_KEY)
        self._sound_key = current.key if current else ""
        self._select_sound()

    def _select_sound(self) -> None:
        self.sound.setCurrentIndex(self.sound.findData(self._sound_key) if self._sound_key else -1)

    def show_sound_problem(self, text: str) -> None:
        self.sound_problem.setText(text)
        self.sound_problem.setVisible(bool(text))

    def show_reading(self, reading: Reading | None, available: bool, peak: int | None) -> None:
        self._available = available
        self._real = reading.temp if reading is not None else None
        if reading is not None and reading.kind == OK:
            self.now.setText(f"{reading.temp}°C")
            lines = [reading.card.name if reading.card else ""]
            if peak is not None:
                lines.append(f"Highest since {APP_NAME} started: {peak}°C")
            if reading.limit:
                lines.append(f"Limit: {reading.limit}°C")
        elif reading is not None and reading.kind == ASLEEP:
            self.now.setText("–")
            lines = [reading.card.name if reading.card else "", ASLEEP_NOTE]
        else:
            self.now.setText("–" if not available or reading is not None else "…")
            lines = [] if available and reading is None else [UNAVAILABLE_NOTE]
        self.details.setText("\n".join(line for line in lines if line))
        self._show_cards(reading)
        self._enable()

    def show_simulation(self, temp: int | None) -> None:
        on = temp is not None
        self.simulate.setChecked(on)
        self.simulated.setEnabled(on)
        self.simulated_label.setText(f"{temp}°C" if on else "")
        if on:
            self.now.setText(f"{temp}°C (simulated)")
        for banner in (self.banner, self.test_banner):
            banner.setText(BANNER.format(temp=temp) if on else "")
            banner.setVisible(on)

    def _show_cards(self, reading: Reading | None) -> None:
        cards = reading.cards if reading is not None else ()
        if cards != self._cards:
            self._cards = cards
            self.gpu.clear()
            for c in cards:
                self.gpu.addItem(c.label, c.uuid)
        if reading is not None and reading.card is not None and not self.gpu.view().isVisible():
            self.gpu.setCurrentIndex(self.gpu.findData(reading.card.uuid))
        self.gpu_row.setVisible(len(cards) > 1)

    # ---- the user ------------------------------------------------------------------

    def _on_simulate(self, on: bool) -> None:
        if on:  # from where it is now, so nothing jumps
            self.simulated.blockSignals(True)
            self.simulated.setValue(self._real if self._real is not None else 45)
            self.simulated.blockSignals(False)
        self.simulate_requested.emit(self.simulated.value() if on else None)

    def _on_sound(self, _index: int) -> None:
        key = self.sound.currentData()
        if key == _CUSTOM_KEY:
            self._select_sound()  # until a file is picked
            self.custom_requested.emit()
        elif key:
            self._sound_key = key
            self.sound_chosen.emit(key)
