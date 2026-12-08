# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The GPU temperature on the tray icon: reads it, and tells the tray, the page and the
sound player what to do.

It's read (in a worker thread) only while the setting is on or the GPU temperature page
is open. Blinking has its own timer, which runs only while the card is too hot.

"Test alert" on the page: ``simulated`` takes the reading's place, with the card's own
limits, and the card isn't read meanwhile. It's never saved, and the controller ends it
when the page is left or the window is closed."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFileDialog

from nv_guardian import sounds
from nv_guardian.gpu_temp import (
    ASLEEP,
    HOT,
    OK,
    UNAVAILABLE,
    Alarm,
    Band,
    GpuReader,
    Reading,
    Thresholds,
    card_thresholds,
    could_work,
    degrees_past,
    limits_in_use,
)
from nv_guardian.settings import Settings
from nv_guardian.ui.sound_player import SoundPlayer
from nv_guardian.ui.temp_icon import TempLook
from nv_guardian.ui.temperature_page import ASLEEP_NOTE

log = logging.getLogger(__name__)

BLINK_MS = 500             # half a blink
UNAVAILABLE_MS = 30_000    # how often to look again while there's nothing to read
STOP_SECONDS = 3


class _Worker(QObject):
    """One thread for every call to the reader, so a slow card never blocks the window.

    Not a QThreadPool: that one waits for its threads when it's deleted, also for a card
    that never answers. (Tests: QTest.qWait doesn't let Python threads run.)"""

    done = Signal(object)  # a Reading; emitted in the thread, received in the window's

    def __init__(self, reader, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._reader = reader
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    def read(self, uuid: str | None, quiet_below: int) -> None:
        if self._thread is None:
            # daemon: a card that never answers can't keep NV Guardian from quitting.
            self._thread = threading.Thread(target=self._run, name="gpu-temperature", daemon=True)
            self._thread.start()
        self._jobs.put((uuid, quiet_below))

    def stop(self) -> None:
        """Closes the reader after the read that's under way."""
        if self._thread is not None:
            self._jobs.put(None)
            self._thread.join(STOP_SECONDS)
            if self._thread.is_alive():
                log.warning("the GPU didn't answer in time; quitting anyway")

    def _run(self) -> None:
        while (job := self._jobs.get()) is not None:
            try:
                reading = self._reader.read(*job)
            except Exception:  # noqa: BLE001 - report, never crash the worker
                log.exception("reading the GPU temperature failed")
                reading = Reading()
            self.done.emit(reading)
        self._reader.close()


class TemperatureControl(QObject):
    """``page_open``: is the GPU temperature page on the screen? ``save``: write the settings."""

    availability_changed = Signal()

    def __init__(self, tray, page, settings: Settings, *, save: Callable[[], None],
                 page_open: Callable[[], bool], sounds_folder: Path, reader=None,
                 player: SoundPlayer | None = None, clock: Callable[[], float] = time.monotonic,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray, self.page, self._settings = tray, page, settings
        self._save, self._page_open, self._folder = save, page_open, sounds_folder
        self._pretend = reader is not None
        self.player = player or SoundPlayer(self)
        self._clock = clock
        self.reading: Reading | None = None
        self.available = False
        self._peaks: dict[str, int] = {}
        self._band, self._alarm = Band(), Alarm()
        self.simulated: int | None = None
        self._test_alarm = Alarm()  # its own: a test neither uses up nor repeats a real alarm
        self._dimmed = False
        self._pending = self._stopped = self._again = False
        self._dialog: QFileDialog | None = None
        self._worker = _Worker(reader or GpuReader(), self)
        self._worker.done.connect(self._on_reading, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.timeout.connect(lambda: self._tick())
        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(BLINK_MS)
        self._blink_timer.timeout.connect(self._blink)

        tray.temperature_toggled.connect(self.set_enabled)
        page.changed.connect(self._page_changed)
        page.gpu_chosen.connect(self._choose_gpu)
        page.sound_chosen.connect(self._choose_sound)
        page.custom_requested.connect(self._pick_file)
        page.test_requested.connect(self._play)
        page.reset_requested.connect(self._reset)
        page.simulate_requested.connect(self.simulate)
        self.player.problem.connect(page.show_sound_problem)

    # ---- on and off ---------------------------------------------------------------

    def start(self) -> None:
        self.look()
        self._apply()

    def stop(self) -> None:
        if self._stopped:
            return
        self.simulate(None)
        self._stopped = True
        self._timer.stop()
        self._blink_timer.stop()
        self.player.stop()
        self._worker.stop()

    def look(self) -> None:
        """Could the temperature be read? Without asking the card, unless it's being read anyway."""
        if self._stopped:
            return
        if self._timer.isActive() and self.reading is not None:
            available = self.reading.kind != UNAVAILABLE
        else:
            available = self._pretend or could_work()
        if available != self.available:
            self.available = available
            self.availability_changed.emit()
        self._tray.set_temperature_option(available, self._settings.temp_enabled)

    def simulate(self, temp: int | None) -> None:
        """``temp``: instead of the real one; None: back to that, at once."""
        if temp is not None and not (self._settings.temp_enabled and self.available):
            temp = None
        if self._stopped or temp == self.simulated:
            return
        if temp is None or self.simulated is None:
            log.info("simulated GPU temperature: %s", "off" if temp is None else "on")
            self._band.reset()
            self._test_alarm = Alarm()
        self.simulated = temp
        if temp is None and self._wanted():
            self._tick()
        self._show()

    def set_enabled(self, on: bool) -> None:
        if on != self._settings.temp_enabled:
            self._settings.temp_enabled = on
            log.info("GPU temperature on the tray icon: %s", "on" if on else "off")
            self._save()
        self._apply()

    def open_page(self) -> None:
        """The page is about to be shown, or is shown now."""
        self._load_sounds()
        self.page.show_sound_problem("")
        self._apply()

    # ---- reading -------------------------------------------------------------------

    def _wanted(self) -> bool:
        return not self._stopped and (self._settings.temp_enabled or self._page_open())

    def _apply(self) -> None:
        """Settings changed, or the page opened: everything follows at once."""
        if self._stopped:
            return
        if not self._settings.temp_enabled:
            self.simulate(None)
        if self._wanted():
            self._set_interval()
            if not self._timer.isActive():
                self._timer.start()
                self._tick()
        else:
            self._timer.stop()
        self._show()

    def _set_interval(self) -> None:
        lost = self.reading is not None and self.reading.kind == UNAVAILABLE
        ms = UNAVAILABLE_MS if lost else self._settings.temp_poll_seconds * 1000
        if ms != self._timer.interval():
            self._timer.setInterval(ms)

    def _tick(self, read: bool = False) -> None:
        """``read``: also while the temperature is simulated (for another card's limits)."""
        if not self._wanted():
            self._timer.stop()
            return
        if self.simulated is not None and self.reading is not None and not read:
            self._show()  # the sound may be due again
            return
        if self._pending:
            self._again = True
            return
        self._pending, self._again = True, False
        self._worker.read(self._settings.temp_gpu, self.limits().yellow)

    def _on_reading(self, reading: Reading) -> None:
        self._pending = False
        if self._stopped:
            return
        self.reading = reading
        if reading.kind == OK and reading.card is not None:
            uuid = reading.card.uuid
            self._peaks[uuid] = max(reading.temp, self._peaks.get(uuid, reading.temp))
        self._set_interval()
        self.look()
        if not self.available:
            self.simulate(None)
        self._show()
        if self._again:
            self._tick(read=True)

    # ---- showing --------------------------------------------------------------------

    def defaults(self) -> Thresholds:
        return card_thresholds(self.reading.limit if self.reading else None)

    def limits(self) -> Thresholds:
        return limits_in_use(self.reading.limit if self.reading else None, self._own())

    def _own(self) -> Thresholds:
        s = self._settings
        return Thresholds(s.temp_yellow, s.temp_red, s.temp_alert)

    def past(self) -> Thresholds | None:
        """How far past each threshold the shown temperature is."""
        temp = self.shown_temp()
        if temp is None:
            return None
        margin = self.reading.margin if self.simulated is None else None
        return degrees_past(temp, self.limits(), margin, self._own())

    def peak(self) -> int | None:
        card = self.reading.card if self.reading else None
        return self._peaks.get(card.uuid) if card else None

    def shown_temp(self) -> int | None:
        if self.simulated is not None:
            return self.simulated
        r = self.reading
        return r.temp if self._settings.temp_enabled and r is not None and r.kind == OK else None

    def is_blinking(self) -> bool:
        return self._blink_timer.isActive()

    def _show(self) -> None:
        s, temp, past = self._settings, self.shown_temp(), self.past()
        if past is not None and past.alert >= 0 and s.temp_blink:
            if not self._blink_timer.isActive():
                self._dimmed = False
                self._blink_timer.start()
        else:
            self._blink_timer.stop()
            self._dimmed = False
        self._show_icon()
        test = self.simulated is not None
        if not s.temp_enabled or not s.temp_sound_enabled:
            self._alarm, self._test_alarm = Alarm(), Alarm()
        elif (self._test_alarm if test else self._alarm).due(
                past.alert if past else None, s.temp_repeat_seconds, self._clock()):
            log.info("the GPU is at %d°C%s: playing the sound", temp, " (simulated)" if test else "")
            self._play()
        self._tray.set_temperature_option(self.available, s.temp_enabled)
        if self._page_open():
            r = self.reading
            self.page.load(s, self.limits(), self.defaults(), r.limit if r else None)
            self.page.show_reading(r, self.available, self.peak())
            self.page.show_simulation(self.simulated)

    def _show_icon(self) -> None:
        temp = self.shown_temp()
        if temp is None:
            self._band.reset()
            self._tray.set_temperature(None, self.tooltip())
            return
        band = HOT if self._blink_timer.isActive() else self._band.update(self.past())
        self._tray.set_temperature(TempLook(temp, band, self._dimmed), self.tooltip(),
                                   simulated=self.simulated is not None)

    def _blink(self) -> None:
        self._dimmed = not self._dimmed
        self._show_icon()

    def tooltip(self) -> list[str]:
        r = self.reading
        if self.simulated is not None:
            return [f"{r.card.name if r and r.card else 'GPU'}: {self.simulated}°C"]
        if not self._settings.temp_enabled or r is None:
            return []
        if r.kind == ASLEEP:
            return [ASLEEP_NOTE]
        if r.kind != OK:
            return []
        facts = [f"fan {r.fan}%" if r.fan is not None else "",
                 f"load {r.load}%" if r.load is not None else ""]
        limit = f"Limit: {r.limit}°C" if r.limit else ""
        lines = [f"{r.card.name}: {r.temp}°C", ", ".join(f for f in facts if f).capitalize(), limit,
                 f"Highest this session: {self.peak()}°C"]
        return [line for line in lines if line]

    # ---- the page ---------------------------------------------------------------------

    def _page_changed(self) -> None:
        was = self._settings.temp_enabled
        own = self._own()
        self.page.apply_to(self._settings)
        if own != self._own():
            self._band.reset()  # new thresholds count at once
        if was != self._settings.temp_enabled:
            log.info("GPU temperature on the tray icon: %s", "on" if not was else "off")
        self._save()
        self._apply()

    def _reset(self) -> None:
        s = self._settings
        s.temp_yellow = s.temp_red = s.temp_alert = 0
        self._band.reset()
        self._save()
        self._apply()

    def _choose_gpu(self, uuid: str) -> None:
        s = self._settings
        if self.reading is not None and self.reading.card and self.reading.card.uuid == uuid:
            return
        s.temp_gpu = uuid
        s.temp_yellow = s.temp_red = s.temp_alert = 0  # they were for the other card
        self._save()
        self._alarm = Alarm()
        self._band.reset()
        self._tick(read=True)

    # ---- sounds -------------------------------------------------------------------------

    def _all_sounds(self) -> list[sounds.Sound]:
        return sounds.theme_sounds() + sounds.own_sounds(self._folder)

    def _load_sounds(self) -> None:
        found = self._all_sounds()
        self.page.set_sounds(found, sounds.find(self._settings.temp_sound, found)
                             or sounds.default_sound(found))

    def _play(self) -> None:
        found = self._all_sounds()
        default = sounds.default_sound(found)
        chosen = sounds.find(self._settings.temp_sound, found)
        fallback = default.path if default else None
        if chosen is None and self._settings.temp_sound is None:
            chosen = default
        self.player.play(chosen.path if chosen else None, self._settings.temp_volume, fallback)

    def _choose_sound(self, key: str) -> None:
        self._settings.temp_sound = key
        self._save()
        self._play()

    def _pick_file(self) -> None:
        if self._dialog is None:
            kinds = " ".join(f"*{t}" for t in sounds.OWN_TYPES)
            self._dialog = QFileDialog(self.page.window(), "Choose a sound", str(Path.home()),
                                       f"Sounds ({kinds})")
            self._dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
            self._dialog.fileSelected.connect(self.add_file)
            self._dialog.finished.connect(self._picker_closed)
        self._dialog.open()

    def _picker_closed(self) -> None:
        """KDE's dialog saves its size and the last file when it's deleted (diagnostics.
        file_dialog_state). At the app's exit, that would be after an uninstall removed it."""
        dialog, self._dialog = self._dialog, None
        if dialog is not None:
            dialog.deleteLater()

    def add_file(self, name: str) -> None:
        try:
            sound = sounds.add_own(Path(name), self._folder)
        except (OSError, ValueError) as exc:
            log.info("couldn't use the sound %s: %s", name, exc)
            self.page.show_sound_problem(str(exc) if isinstance(exc, ValueError)
                                         else "That file couldn't be copied.")
            return
        self._settings.temp_sound = sound.key
        self._save()
        self._load_sounds()
        self._play()
