"""Game compatibility and Settings pages of the main window.

Game compatibility shows ``signed-nvidia check --json`` in plain words; the
backend's own messages and the commands that fix each item are only under
"Show details". "Open setup assistant" goes to the Setup page.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.constants import APP_NAME, SNOOZE_CHOICES_DAYS
from nvidia_guardian.models import CheckResult
from nvidia_guardian.settings import Settings
from nvidia_guardian.snapshot import CHECK_NAMES, CHECK_PROBLEMS, NO_CHECK
from nvidia_guardian.ui.main_window import bold_font, card, page_title
from nvidia_guardian.ui.notifications import snooze_label

_MARK = {"pass": "✔", "warn": "⚠", "fail": "✘"}
_MARK_COLOUR = {"pass": "#2e9d44", "warn": "#e0a000", "fail": "#d62d20"}


class CompatibilityPage(QWidget):
    """Plain-language pass/fail list for anti-cheat games."""

    setup_requested = Signal()
    recheck_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(page_title("Game compatibility check"))
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setFont(bold_font(self.summary))
        layout.addWidget(self.summary)

        box, self._list_layout = card()
        self._list_layout.setSpacing(4)
        layout.addWidget(box)
        self._rows: list[tuple[str, str]] = []

        note = QLabel("The setup assistant walks you through fixing anything marked ✘.")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QHBoxLayout()
        self.recheck_button = QPushButton("Check again")
        self.recheck_button.clicked.connect(self.recheck_requested.emit)
        self.setup_button = QPushButton("Open setup assistant")
        self.setup_button.clicked.connect(self.setup_requested.emit)
        buttons.addWidget(self.recheck_button)
        buttons.addWidget(self.setup_button)
        buttons.addStretch()
        layout.addLayout(buttons)

        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.toggled.connect(self._set_details_visible)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setFixedHeight(200)
        layout.addWidget(self.details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.details)
        self._set_details_visible(False)

    def _set_details_visible(self, visible: bool) -> None:
        self.details.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def _clear_rows(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        self._rows = []

    def show_check(self, check: CheckResult | None) -> None:
        self._clear_rows()
        self.details.clear()
        if check is None:
            self.summary.setText(NO_CHECK)
            return
        overall = {"pass": "Ready for anti-cheat games.",
                   "warn": "Ready for anti-cheat games, with warnings.",
                   "fail": "Not ready yet: fix the items marked ✘."}.get(check.overall or "", NO_CHECK)
        self.summary.setText(overall)
        for item in check.items:
            name = CHECK_NAMES.get(item.id, item.id)
            if item.status == "fail":
                name = CHECK_PROBLEMS.get(item.id, name)
            row = QLabel(f'<span style="color:{_MARK_COLOUR[item.status]}">{_MARK[item.status]}</span>'
                         f"&nbsp;&nbsp;{name}")
            row.setWordWrap(True)
            self._list_layout.addWidget(row)
            self._rows.append((item.status, name))
            self.details.appendPlainText(f"[{item.status}] {item.id}: {item.message}")
            if item.fix_hint:
                self.details.appendPlainText(f"    fix: {item.fix_hint}")

    def lines(self) -> list[str]:
        return [f"{_MARK[status]}  {name}" for status, name in self._rows]


class SettingsPage(QWidget):
    """Choices are applied with Save; ``load`` refills the page from settings."""

    saved = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(page_title("Settings"))

        box, bl = card()
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.notifications = QCheckBox("Show a popup when a driver update is available")
        self.snooze = QComboBox()
        for days in SNOOZE_CHOICES_DAYS:
            self.snooze.addItem(snooze_label(days), days)
        self.autostart = QCheckBox(f"Start {APP_NAME} when I sign in")
        form.addRow(self.notifications)
        form.addRow("“Remind me later” default:", self.snooze)
        form.addRow(self.autostart)
        bl.addLayout(form)
        layout.addWidget(box)

        skip_box, sl = card()
        row = QHBoxLayout()
        self.skipped_label = QLabel()
        self.skipped_label.setWordWrap(True)
        self.clear_skip = QPushButton("Forget skipped version")
        self.clear_skip.clicked.connect(self._on_clear_skip)
        row.addWidget(self.skipped_label, 1)
        row.addWidget(self.clear_skip)
        sl.addLayout(row)
        layout.addWidget(skip_box)

        buttons = QHBoxLayout()
        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(self.saved.emit)
        self.status_label = QLabel()
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.status_label)
        buttons.addStretch()
        layout.addLayout(buttons)
        self._clear_skip_requested = False

    def load(self, settings: Settings, autostart: bool) -> None:
        self.notifications.setChecked(settings.notifications_enabled)
        self.snooze.setCurrentIndex(max(0, self.snooze.findData(settings.default_snooze_days)))
        self.autostart.setChecked(autostart)
        self.skipped_label.setText(
            f"Skipped: NVIDIA {settings.skipped_driver}" if settings.skipped_driver
            else "No skipped version.")
        self.clear_skip.setEnabled(settings.skipped_driver is not None)
        self._clear_skip_requested = False
        self.status_label.setText("")

    def _on_clear_skip(self) -> None:
        self._clear_skip_requested = True
        self.skipped_label.setText("The skipped version will be forgotten when you save.")
        self.clear_skip.setEnabled(False)

    def apply_to(self, settings: Settings) -> bool:
        """Copy the choices into ``settings``; returns the autostart choice."""
        settings.notifications_enabled = self.notifications.isChecked()
        settings.default_snooze_days = int(self.snooze.currentData())
        if self._clear_skip_requested:
            settings.clear_skip()
            self._clear_skip_requested = False
        return self.autostart.isChecked()

    def show_saved(self, ok: bool = True) -> None:
        self.status_label.setText("Saved." if ok else "Couldn't save the settings.")
