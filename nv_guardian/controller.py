# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Glue between the backend and the UI.

Flow:
    available.json changes (QFileSystemWatcher) / timer / after an action
      → SnapshotLoader (status --json, check --json, available.json)
      → tray state + main window pages + maybe the update popup
    popup / tray menu / sidebar / in-page buttons
      → the one main window, at the right page (``navigate``)
      → ActionRunner (pkexec helper <action>) → refresh
    Setup page (opened on startup only until setup is confirmed; after that
    a start is tray-only and the window opens from the tray or a popup)
      → run_action() on the same runner; the assistant shows the results
    Settings page: applied at once; the daily check, going back to RPM
    Fusion and taking over from / removing the old tools run helper actions
    like the rest
    GPU temperature page (from Settings): ``ui/temperature.py`` does all of it
    Uninstall page (app menu entry or Settings): runs the steps of
    ``nv_guardian.uninstall`` one after another; one failing stops the rest

One helper action runs at a time. The popup is shown once per update per
session unless the user snoozes it (then it returns after the snooze) or
runs "Check for updates" (shows it again, still honouring skip/snooze).
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from nv_guardian.backend import CHECK_ACTION
from nv_guardian.constants import (
    APP_ID,
    APP_NAME,
    DRIVER_READY_TEXT,
    DRIVER_RECHECK_MS,
    CHECK_BUSY_TEXT,
    DISCOVER_FAILED,
    DISCOVER_UPDATES,
    EXIT_BUSY,
    EXIT_LEFTOVERS,
    EXIT_NO_COPY,
    EXIT_REBOOT_REQUIRED,
    EXIT_UNAVAILABLE,
    EXIT_UNVERIFIED,
    EXIT_UPDATE_AVAILABLE,
    NO_COPY_SHORT,
    PKEXEC_CANCELLED_EXITS,
    REFRESH_INTERVAL_MS,
    RUNNING_INTERVAL_MS,
    SUCCESS_EXITS,
    TOPIC_SNAPSHOT_CHANGED,
    UPDATES_DONE,
    UPDATES_STOPPED,
    WAIT_TEXT,
    update_failed_text,
)
from nv_guardian.diagnostics import build_diagnostics, current_log_path
from nv_guardian.events import LocalEventBus, event_bus
from nv_guardian.setup_stage import driver_is_ublue
from nv_guardian.settings import (
    Settings,
    autostart_enabled,
    load_settings,
    save_settings,
    set_autostart,
    settings_path,
)
from nv_guardian.snapshot import (
    CANT_VERIFY,
    CHECK_FAILED,
    Snapshot,
    TrayState,
    derive_tray_state,
    friendly_time,
    is_test_computer,
    needs_repair,
    popup_text,
    recovery_note,
    recovery_text,
    RUN_RUNNING,
    run_note,
    update_headline,
)
from nv_guardian.state import StateStore
from nv_guardian.driver_info import UNKNOWN_GPU
from nv_guardian.ui import theme
from nv_guardian.ui.notifications import (
    ACTION_LATER,
    ACTION_SKIP,
    ACTION_UPDATE,
    ACTION_DETAILS,
    UpdatePromptResult,
)
from nv_guardian.ui.main_window import (
    PAGE_ABOUT,
    PAGE_COMPAT,
    PAGE_HOME,
    PAGE_SETTINGS,
    PAGE_SETUP,
    PAGE_TEMPERATURE,
    PAGE_UNINSTALL,
    PAGE_UPDATE,
)
from nv_guardian.ui.temperature import TemperatureControl
from nv_guardian.ui.update_page import END_REBOOT, END_WAITING
from nv_guardian import links
from nv_guardian import uninstall as un
from nv_guardian.ui.processes import (
    ActionRunner,
    DriverReadyLoader,
    RemovalPreviewLoader,
    SnapshotLoader,
)

log = logging.getLogger(__name__)

CHECK_OK_EXITS = frozenset({0, EXIT_UPDATE_AVAILABLE})
# Helper actions started from the Settings page (their output goes there).
SETTINGS_ACTIONS = ("timer-on", "timer-off", "restore", "remove-old-tool",
                    "remove-old-flatpak-sync")
FLATPAK_BACKUP = "nvidia-flatpak-sync.actions.bak"
UPDATE_ACTIONS = ("update", "update-without-copy")
OUTPUT_KEEP_LINES = 2000
PREVIEW_TIMEOUT_MS = 60_000
TRAY_HINT = (f"{APP_NAME} is in your system tray and will let you know when a new driver is "
             "available.")
TIMER_FAILED = "Couldn't change the daily check. Copy diagnostics for the details."
OLD_TOOL_FAILED = ("fortnite-on-linux couldn't be removed; nothing was deleted. "
                   "Copy diagnostics for the details.")
OLD_FLATPAK_FAILED = ("nvidia-flatpak-sync couldn't be removed; nothing was deleted. "
                      "Copy diagnostics for the details.")
TAKE_OVER_FAILED = ("NV Guardian couldn't take over from nvidia-flatpak-sync; nothing was "
                    "changed. Copy diagnostics for the details.")
TAKE_OVER_DONE = ("NV Guardian took over from nvidia-flatpak-sync. Its files are still "
                  "installed, switched off; you can remove them now.")


class AppController(QObject):
    message = Signal(str, str)  # title, body: a desktop notification (shield logo)
    snapshot_changed = Signal(object)
    quit_requested = Signal()   # "Close NV Guardian" after uninstalling

    def __init__(
        self,
        backend,
        tray,
        notifications,
        main,
        *,
        settings: Settings | None = None,
        settings_file: Path | None = None,
        autostart_file: Path | None = None,
        bus: LocalEventBus = event_bus,
        state: StateStore | None = None,
        loader: SnapshotLoader | None = None,
        runner: ActionRunner | None = None,
        assistant_factory: Callable | None = None,
        temperature_reader=None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.backend = backend
        self.tray = tray
        self.notifications = notifications
        if backend.fake:
            notifications.muted = True  # they'd look like a real driver update
        self.main = main
        self.update_window = main.update_page
        self.home = main.home
        self.compat = main.compat
        self.settings_page = main.settings_page
        self._settings_file = settings_file
        self._autostart_file = autostart_file
        self.settings = settings if settings is not None else load_settings(settings_file)
        self._bus = bus
        self.state = state or StateStore()
        self.loader = loader or SnapshotLoader(backend, self)
        self.runner = runner or ActionRunner(self)
        self._assistant_factory = assistant_factory
        self.assistant = None
        # The setup assistant started the running action and shows its result.
        self._external_action = False
        self.snapshot: Snapshot | None = None
        self.gpu = ""
        self._prompted: set[tuple[str, str]] = set()
        self._prompt_key: tuple[str, str] | None = None
        # "" / "running" (check-update started) / "done" (next snapshot reports it)
        self._manual_check = ""
        self._quiet_check = False  # the one that Setup starts
        self._watcher: QFileSystemWatcher | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(500)
        self._debounce.timeout.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_INTERVAL_MS)
        self._timer.timeout.connect(self.refresh)
        # "Isn't available right now": look again now and then until it is.
        self._ready_loader = DriverReadyLoader(backend, self)
        self._ready_loader.loaded.connect(self._on_driver_ready)
        self._ready_timer = QTimer(self)
        self._ready_timer.setInterval(DRIVER_RECHECK_MS)
        self._ready_timer.timeout.connect(self.look_for_driver)
        # An update goes on that an earlier NV Guardian started: see how it ends.
        self._running_timer = QTimer(self)
        self._running_timer.setSingleShot(True)
        self._running_timer.setInterval(RUNNING_INTERVAL_MS)
        self._running_timer.timeout.connect(self.refresh)
        self._started = False
        self._stopped = False
        # Output of the latest run of each helper action (for diagnostics).
        self._outputs: dict[str, deque[str]] = {}
        self._current_action = ""
        # Uninstall: the planned steps, the one-time password (only until the
        # steps that need it are done), and whether everything is removed.
        self._un_steps: list[un.Step] = []
        self._un_password: bytes | None = None
        self._un_removed: list[str] = []
        self._un_index = -1
        # Waiting for the blue screen, also if a later try didn't queue it itself.
        self._un_enroll = self._un_delete = False
        self.uninstalled = False
        self._flatpak_takeover = False
        self._tray_hint = False  # setup just finished; not said yet
        self._last_update = "update"  # or "update-without-copy"
        self._recovery_told: str | None = None  # the recovery a notification was sent for
        self._run_told = ""  # what a notification said about an update that ended without us
        self._repair_told = False  # the update or repair that just failed said so itself
        self._preview_loader = RemovalPreviewLoader(backend, self)
        self._preview_loader.loaded.connect(self._on_removal_preview)
        self._preview_for: dict = {}  # page waiting for a preview -> the driver it asked about
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(PREVIEW_TIMEOUT_MS)
        self._preview_timer.timeout.connect(self._preview_timed_out)
        self.about = main.about
        self.uninstall_page = main.uninstall
        self.temperature = TemperatureControl(
            tray, main.temperature, self.settings, save=self._save,
            page_open=lambda: main.is_showing(PAGE_TEMPERATURE),
            sounds_folder=self._sounds_folder(), reader=temperature_reader, parent=self)

    # ---- lifecycle ------------------------------------------------------------

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.loader.loaded.connect(self.on_snapshot)
        self.runner.output.connect(self._on_output)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_action_finished)
        self.tray.check_requested.connect(self.check_now)
        self.tray.open_main_requested.connect(self.open_home)
        self.tray.open_update_requested.connect(self.open_update_window)
        self.tray.readiness_requested.connect(self.open_readiness)
        self.tray.settings_requested.connect(self.open_settings)
        self.main.page_requested.connect(self.navigate)
        self.main.closed.connect(self._save_geometry)
        self.main.closed.connect(self._show_tray_hint)
        self.update_window.update_requested.connect(self.start_update)
        self.update_window.update_without_copy_requested.connect(
            lambda: self.start_update(without_copy=True))
        self.update_window.reboot_requested.connect(self.reboot)
        self.update_window.snooze_requested.connect(self.snooze_update)
        self.update_window.skip_requested.connect(self.skip_update)
        self.update_window.check_requested.connect(self.check_now)
        self.update_window.discover_requested.connect(self.open_discover_updates)
        self.update_window.home_requested.connect(self.open_home)
        self.home.check_requested.connect(self.check_now)
        self.home.readiness_requested.connect(self.open_readiness)
        self.home.update_requested.connect(self.open_update_window)
        self.home.recovery_seen.connect(self._recovery_seen)
        self.home.repair_requested.connect(self._repair)
        self.home.setup_requested.connect(self.open_setup)
        self.home.detected.connect(self._on_detected)
        self.compat.setup_requested.connect(self.open_setup)
        self.compat.recheck_requested.connect(self.refresh)
        self.compat.flatpak_fix_requested.connect(self.fix_flatpak)
        self.settings_page.changed.connect(self.apply_settings_page)
        self.settings_page.timer_requested.connect(self.set_daily_check)
        self.settings_page.restore_requested.connect(self.restore_driver)
        self.settings_page.preview_requested.connect(
            lambda driver: self.preview_removal(driver, self.settings_page))
        self.settings_page.remove_old_tool_requested.connect(self.remove_old_tool)
        self.settings_page.remove_old_flatpak_requested.connect(self.old_flatpak_clicked)
        self.settings_page.uninstall_requested.connect(self.open_uninstall)
        self.settings_page.temperature_requested.connect(self.open_temperature)
        self.main.temperature.back_requested.connect(self.open_settings)
        # A simulated temperature never outlasts its page, however it's left.
        self.main.page_shown.connect(
            lambda page: None if page == PAGE_TEMPERATURE else self.temperature.simulate(None))
        self.main.closed.connect(lambda: self.temperature.simulate(None))
        self.tray.temperature_toggled.connect(lambda _on: self._show_temperature_setting())
        self.temperature.availability_changed.connect(self._show_temperature_setting)
        self.settings_page.support_requested.connect(self.open_support)
        self.about.url_requested.connect(self.open_url)
        self.uninstall_page.preview_requested.connect(
            lambda driver: self.preview_removal(driver, self.uninstall_page))
        self.uninstall_page.start_requested.connect(self.start_uninstall)
        self.uninstall_page.retry_requested.connect(self.retry_uninstall)
        self.uninstall_page.change_requested.connect(self.open_uninstall)
        self.uninstall_page.restart_requested.connect(self.restart_after_uninstall)
        self.uninstall_page.quit_requested.connect(self.quit_requested.emit)
        self.uninstall_page.home_requested.connect(self.leave_uninstall)
        self.settings_page.diagnostics_requested.connect(self.copy_diagnostics)
        self.settings_page.reboot_requested.connect(self.reboot)
        self.main.restore_geometry_hex(self.settings.window_geometry)
        self.setup_assistant()
        self._watch()
        self._timer.start()
        self.temperature.start()
        if self.settings.waiting_for_driver:
            self._ready_timer.start()
            self.look_for_driver()
        self.refresh()

    def stop(self) -> None:
        if self._started and self.main.isVisible():
            self._save_geometry()
        self._stopped = True
        self.temperature.stop()
        self._running_timer.stop()
        self._tray_hint = False  # quitting closes the window too
        self._preview_timer.stop()
        self._timer.stop()
        self._ready_timer.stop()
        self._debounce.stop()
        self.notifications.close()
        self.notifications.close_action()
        self._unwatch()

    def busy(self) -> bool:
        return self.runner.is_running()

    def checking(self) -> bool:
        """Is an update check started here running? (Not the daily one.)"""
        return self.busy() and self._current_action == CHECK_ACTION

    def can_quit(self) -> bool:
        if self.busy():
            self.message.emit(APP_NAME, WAIT_TEXT)
            return False
        return True

    # ---- waiting for a driver that isn't available yet ------------------------------

    def _wait_for_driver(self, waiting: bool) -> None:
        if waiting:
            self._ready_timer.start()
        else:
            self._ready_timer.stop()
        if self.settings.waiting_for_driver != waiting:
            self.settings.waiting_for_driver = waiting
            self._save()

    def look_for_driver(self) -> None:
        if self.settings.waiting_for_driver and not self.busy():
            self._ready_loader.load()

    def _on_driver_ready(self, ready: bool | None) -> None:
        log.info("driver available now: %s", ready)
        if ready and self.settings.waiting_for_driver and not self.busy():
            self._wait_for_driver(False)
            self.message.emit(APP_NAME, DRIVER_READY_TEXT)

    # ---- watching available.json ------------------------------------------------

    def _watch(self) -> None:
        path = Path(self.backend.available_path)
        self._watcher = QFileSystemWatcher(self)
        if path.parent.is_dir():
            self._watcher.addPath(str(path.parent))  # sees atomic replace (rename)
        if path.is_file():
            self._watcher.addPath(str(path))
        self._watcher.directoryChanged.connect(self._on_fs_change)
        self._watcher.fileChanged.connect(self._on_fs_change)

    def _unwatch(self) -> None:
        # Destroy the watcher now, not whenever Python's GC gets to it: letting
        # it die late (after the controller) corrupted the heap under PySide.
        watcher, self._watcher = self._watcher, None
        if watcher is None:
            return
        watcher.directoryChanged.disconnect(self._on_fs_change)
        watcher.fileChanged.disconnect(self._on_fs_change)
        paths = watcher.files() + watcher.directories()
        if paths:
            watcher.removePaths(paths)
        watcher.setParent(None)  # Python owns it now; dropping the last reference deletes it

    def _on_fs_change(self, _path: str) -> None:
        path = str(self.backend.available_path)
        if self._watcher is not None and Path(path).is_file() and path not in self._watcher.files():
            self._watcher.addPath(path)
        self._debounce.start()

    # ---- snapshot -> UI -----------------------------------------------------------

    def refresh(self) -> None:
        self.loader.load()

    def on_snapshot(self, snap: Snapshot) -> None:
        self.snapshot = snap
        self.temperature.look()
        self.main.set_test_mode(bool(snap.status is not None and snap.status.test_no_gpu))
        self.update_tray()
        self._bus.publish(TOPIC_SNAPSHOT_CHANGED, snap)
        self.snapshot_changed.emit(snap)
        self.compat.show_check(snap.check, is_test_computer(snap.status))
        self.compat.checked(snap.check is not None)
        self._refresh_update_page()
        self._show_recovery()
        if self.uninstall_page.current_part() == "choose":
            self.uninstall_page.set_facts(un.Facts.from_status(snap.status))
            if snap.status is not None:
                self.uninstall_page.set_backups(snap.status.old_tool_backups)
        manual = self._manual_check == "done"
        if manual:
            self._manual_check = ""
        self.maybe_prompt(manual=manual)

    def _update_key(self):
        av = self.snapshot.available if self.snapshot else None
        return av.update_key if av is not None else None

    def current_tray_state(self) -> TrayState:
        snap = self.snapshot or Snapshot()
        return derive_tray_state(snap, busy=self.busy(), checking=self.checking(),
                                 skipped=self.settings.is_skipped(self._update_key()))

    def update_tray(self) -> None:
        state = self.current_tray_state()
        self.tray.set_state(state, update_ready=self._update_key() is not None)
        self.state.set(state, self.snapshot)
        self.main.set_nav_enabled(not self.busy())
        self.home.set_busy(self.busy())
        self.update_window.set_checking(self.checking())
        if self.snapshot is not None:
            self.home.show_snapshot(self.snapshot, state,
                                    skipped=self.settings.is_skipped(self._update_key()))
        self._show_settings_status()

    def maybe_prompt(self, manual: bool = False) -> bool:
        st = self.snapshot.status if self.snapshot else None
        if needs_repair(st):  # comes first, and ends with the same update
            if manual:
                self._notify_recovery(st, restored=False)
            return False
        key = self._update_key()
        if key is None:
            if manual:
                self.message.emit(APP_NAME, "No driver update is available. "
                                  + self._last_check_note())
            return False
        if manual:
            self._prompted.discard(key)
            if not self.settings.should_prompt(key):
                why = "skipped" if self.settings.is_skipped(key) else "snoozed"
                if not self.settings.notifications_enabled:
                    why = "notifications are off"
                self.message.emit(APP_NAME, f"{update_headline(self.snapshot.available)} "
                                  f"({why}; use “Install driver update…” in the tray menu.)")
                return False
        if key in self._prompted or not self.settings.should_prompt(key) or self.busy():
            return False
        if self._update_on_screen():
            self._prompted.add(key)
            return False
        self._prompted.add(key)
        self._prompt_key = key
        self.notifications.show_update_available(
            popup_text(self.snapshot.available), self.settings.default_snooze_days,
            self.on_prompt_result)
        return True

    def _update_on_screen(self) -> bool:
        """The window is open and already shows the update; a popup would only repeat it."""
        home = self.main.is_showing(PAGE_HOME) and not self.main.isMinimized()
        return self._on_screen(self.update_window) or (home and not self.home.update_card.isHidden())

    def _last_check_note(self) -> str:
        av = self.snapshot.available if self.snapshot else None
        if av is None:
            return ""
        if av.unverified:
            return CANT_VERIFY
        if av.error:
            return CHECK_FAILED
        return f"Last checked {friendly_time(av.checked_at)}." if av.checked_at else ""

    def on_prompt_result(self, result: UpdatePromptResult) -> None:
        key, self._prompt_key = self._prompt_key, None
        log.info("popup choice: %s", result)
        if key is None:
            return
        if result.action in (ACTION_UPDATE, ACTION_DETAILS):
            self.open_update_window()
        elif result.action == ACTION_LATER:
            self.settings.snooze(key, result.snooze_days or self.settings.default_snooze_days)
            self._prompted.discard(key)  # may prompt again once the snooze ends
            self._save()
        elif result.action == ACTION_SKIP:
            self.settings.skip(key)
            self._save()
            self.update_tray()

    def _save(self) -> None:
        if self.uninstalled:
            return  # the settings file was removed on purpose
        try:
            save_settings(self.settings, self._settings_file)
        except OSError as exc:
            log.error("could not save settings: %s", exc)
            self.message.emit(APP_NAME, f"Could not save settings: {exc}")

    # ---- the main window's pages --------------------------------------------------

    def navigate(self, page: str) -> None:
        """A sidebar section was picked: fill the page with fresh data and show it."""
        {
            PAGE_HOME: self.open_home,
            PAGE_UPDATE: self.open_update_window,
            PAGE_COMPAT: self.open_readiness,
            PAGE_SETUP: self.open_setup,
            PAGE_SETTINGS: self.open_settings,
            PAGE_ABOUT: self.open_about,
            PAGE_UNINSTALL: self.open_uninstall,
            PAGE_TEMPERATURE: self.open_temperature,
        }[page]()

    def open_home(self) -> None:
        self.main.show_page(PAGE_HOME)
        if self._update_on_screen():
            self.notifications.close()

    def open_update_window(self) -> bool:
        """Driver update page. True if it offers an update (or one is running)."""
        page, st = self.update_window, self.snapshot.status if self.snapshot else None
        # A question stays until it's answered, a finished install until the restart.
        if page.running or page.end_state == END_WAITING or (
                page.end_state == END_REBOOT and st is not None and st.reboot_required):
            page.present()
            return True
        return self._fill_update_page(present=True)

    def _fill_update_page(self, present: bool) -> bool:
        """The repair, the update or "no update". True if there's something to start."""
        snap = self.snapshot or Snapshot()
        av = snap.available if snap.available is not None and snap.available.has_update else None
        repair = needs_repair(snap.status)
        if av is None and not repair:
            self._show_no_update(present=present)
            return False
        if present:
            self.notifications.close()
        self.update_window.open(av, snap.status, self.gpu, self.settings.default_snooze_days,
                                present=present, repair=repair)
        self.home.detect_once()  # opened from a notification: Home wasn't shown yet
        return True

    def _refresh_update_page(self) -> None:
        """Keep an open Driver update page current, without bringing it forward."""
        page = self.update_window
        if page.running:
            return
        page.show_installed(self.snapshot.status)  # only after an install
        if page.is_visible() and page.end_state is None:
            self._fill_update_page(present=False)

    def _show_no_update(self, present: bool = True) -> None:
        av = self.snapshot.available if self.snapshot else None
        unverified = av is not None and av.unverified
        self.update_window.show_no_update(
            self._last_check_note(), present=present, unverified=unverified,
            details=(av.error or "") if unverified else "")

    def snooze_update(self, days: int) -> None:
        key = self._update_key()
        if key is None:
            return
        self.settings.snooze(key, days)
        self._prompted.discard(key)  # may prompt again once the snooze ends
        self._save()
        self.update_tray()
        self.open_home()

    def skip_update(self) -> None:
        key = self._update_key()
        if key is None:
            return
        self.settings.skip(key)
        self._save()
        self.update_tray()
        self.open_home()

    def open_readiness(self) -> None:
        snap = self.snapshot or Snapshot()
        self.compat.show_check(snap.check, is_test_computer(snap.status))
        self.main.show_page(PAGE_COMPAT)
        self.refresh()

    def _on_detected(self, info) -> None:
        if info is not None:
            self.gpu = "" if info.gpu_model == UNKNOWN_GPU else info.gpu_model
            self.update_window.set_gpu(self.gpu)

    def _save_geometry(self) -> None:
        self.settings.window_geometry = self.main.geometry_hex()
        self._save()

    def setup_assistant(self):
        if self.assistant is None:
            if self._assistant_factory is None:
                from nv_guardian.ui.processes import SetupLoader
                from nv_guardian.ui.setup_assistant import SetupAssistant

                self._assistant_factory = lambda c: SetupAssistant(
                    c, SetupLoader(c.backend, c), host=c.main, parent=c)
            self.assistant = self._assistant_factory(self)
            self.assistant.completed.connect(self._on_setup_completed)
        return self.assistant

    def open_setup(self) -> None:
        self.setup_assistant().open()

    def check_setup_on_startup(self) -> None:
        """First run (setup not confirmed yet): open the Setup page if anything
        still needs doing. Once setup is confirmed, starts are tray-only, except
        after a restart that Setup asked for."""
        s = self.settings
        resume, done = s.resume_setup, s.setup_complete
        if resume:
            s.resume_setup = False
            if done and s.autostart_for_setup:
                self.set_autostart(False)  # as the user had it
            s.autostart_for_setup = False
            self._save()
        if done and not resume:
            log.info("setup already confirmed: starting in the tray only")
            return
        self.setup_assistant().check_on_startup(show_done=resume)

    def _on_setup_completed(self) -> None:
        self._tray_hint = True
        if not self.main.isVisible() or self.main.isMinimized():
            self._show_tray_hint()
        self.refresh()

    def _show_tray_hint(self) -> None:
        """Once after setup, and only when the window is gone: at once if it's
        already closed, otherwise when the user closes it."""
        if self._tray_hint and not self.uninstalled:
            self.message.emit(APP_NAME, TRAY_HINT)
        self._tray_hint = False

    def save(self) -> None:
        self._save()

    def autostart_on(self) -> bool:
        return autostart_enabled(self._autostart_file)

    def set_autostart(self, enabled: bool) -> None:
        if self.uninstalled:
            return
        try:
            set_autostart(enabled, self._autostart_file)
        except OSError as exc:
            log.error("could not change autostart: %s", exc)
        self.settings_page.autostart.setChecked(self.autostart_on())

    def open_settings(self) -> None:
        self.settings_page.load(self.settings, self.autostart_on())
        self.settings_page.show_error("")
        if not self.busy():
            self.settings_page.set_timer_result("")
            self.settings_page.set_diagnostics_status("")
        self._show_settings_status()
        self.temperature.look()
        self._show_temperature_setting()
        self.main.show_page(PAGE_SETTINGS)
        self.refresh()

    def open_temperature(self) -> None:
        self.main.show_page(PAGE_TEMPERATURE)
        self.temperature.open_page()

    def _show_temperature_setting(self) -> None:
        self.settings_page.show_temperature(self.temperature.available, self.settings.temp_enabled)

    def _sounds_folder(self) -> Path:
        """Copies of the user's own sounds for the temperature alert."""
        return (self._settings_file or settings_path()).parent / "sounds"

    def apply_settings_page(self) -> None:
        """A setting changed on the page: apply and save it now."""
        system_colors = self.settings.use_system_colors
        autostart = self.settings_page.apply_to(self.settings)
        self.settings.autostart_for_setup = False  # it's the user's own choice now
        if self.settings.use_system_colors != system_colors:
            theme.apply(QApplication.instance(), self.settings.use_system_colors)
        error = ""
        try:
            save_settings(self.settings, self._settings_file)
            if autostart != self.autostart_on():
                set_autostart(autostart, self._autostart_file)
        except OSError as exc:
            log.error("could not save settings: %s", exc)
            error = f"Couldn't save the settings: {exc.strerror or exc}"
        self.settings_page.load(self.settings, self.autostart_on())
        self.settings_page.show_error(error)
        self.update_tray()

    def offers_old_flatpak(self) -> str:
        """nvidia-flatpak-sync is installed and NV Guardian manages the driver:
        "take-over" while its dnf hook is still active, "remove" once it's
        backed up, "" otherwise."""
        st = self.snapshot.status if self.snapshot else None
        if st is None or not st.nvidia_flatpak_sync or not st.managed_driver:
            return ""
        return "remove" if FLATPAK_BACKUP in st.old_tool_backups else "take-over"

    def offers_old_tool_removal(self) -> bool:
        """fortnite-on-linux is still installed, but NV Guardian took over from it."""
        st = self.snapshot.status if self.snapshot else None
        return bool(st is not None and st.fortnite_on_linux and st.managed_driver)

    def can_restore(self) -> bool:
        st = self.snapshot.status if self.snapshot else None
        return bool(st is not None and (st.managed_driver or driver_is_ublue(st))
                    and st.replaced_driver != "none")  # there's no RPM Fusion driver to go back to

    def _show_settings_status(self) -> None:
        flatpak = self.offers_old_flatpak()
        self.settings_page.show_status(
            self.snapshot.status if self.snapshot else None, busy=self.busy(),
            offer_old_tool=self.offers_old_tool_removal(), offer_old_flatpak=bool(flatpak),
            can_restore=self.can_restore())
        self.settings_page.autostart.setChecked(self.autostart_on())
        self.settings_page.set_old_flatpak_mode(flatpak)

    def set_daily_check(self, on: bool) -> bool:
        self.settings_page.set_timer_waiting()
        if not self._run("timer-on" if on else "timer-off"):
            self._show_settings_status()
            return False
        return True

    def restore_driver(self, stdin: bytes) -> bool:
        """Back to RPM Fusion (the page showed the warning and took the password)."""
        if not self._run("restore", stdin):
            self.settings_page.restore_finished("failed")
            return False
        return True

    def remove_old_tool(self) -> bool:
        self.settings_page.set_old_tool_status("Waiting for your password…")
        if not self._run("remove-old-tool"):
            self.settings_page.set_old_tool_status(OLD_TOOL_FAILED)
            return False
        return True

    def old_flatpak_clicked(self) -> bool:
        """Take over from nvidia-flatpak-sync (adopt again, keeping the daily
        check as it is), or remove its files once that's done."""
        page = self.settings_page
        page.set_old_flatpak_status("Waiting for your password…")
        if self.offers_old_flatpak() == "take-over":
            st = self.snapshot.status
            self._flatpak_takeover = True
            if self._run("adopt" if st.check_timer == "enabled" else "adopt-no-timer"):
                return True
            self._flatpak_takeover = False
            page.set_old_flatpak_status(TAKE_OVER_FAILED)
            return False
        if not self._run("remove-old-flatpak-sync"):
            page.set_old_flatpak_status(OLD_FLATPAK_FAILED)
            return False
        return True

    def fix_flatpak(self) -> bool:
        from nv_guardian.ui.pages import FLATPAK_WORKING, WAITING

        self.compat.set_flatpak_status(WAITING, busy=True)
        if not self._run("flatpak-sync"):
            self.compat.set_flatpak_status("", busy=False)
            return False
        self.compat.set_flatpak_status(FLATPAK_WORKING, busy=True)
        return True

    # ---- About / support --------------------------------------------------------------

    def open_about(self) -> None:
        self.main.show_page(PAGE_ABOUT)

    def open_url(self, url: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        log.info("opening %s", url)
        QDesktopServices.openUrl(QUrl(url))

    def open_discover_updates(self) -> bool:
        """Discover's Updates page, for "install Fedora's updates first"."""
        from PySide6.QtCore import QProcess

        started = QProcess.startDetached(DISCOVER_UPDATES[0], list(DISCOVER_UPDATES[1:]))
        ok = started[0] if isinstance(started, tuple) else bool(started)
        log.info("opening Discover's updates: %s", "started" if ok else "failed")
        if not ok:
            self.message.emit(APP_NAME, DISCOVER_FAILED)
        return ok

    def open_support(self) -> None:
        """Settings' "Support development" link: GitHub Sponsors."""
        self.open_url(links.SPONSORS_URL)

    # ---- uninstall --------------------------------------------------------------------

    def open_uninstall(self) -> None:
        """Always the choices, unless an uninstall is running or finished. Steps that
        an earlier try did are safe to repeat."""
        running = any(s.state == un.RUNNING for s in self._un_steps)
        finished = bool(self._un_steps) and all(s.state == un.DONE for s in self._un_steps)
        self.main.show_page(PAGE_UNINSTALL)
        if running or finished:
            return
        self._un_steps, self._un_password, self._un_index = [], None, -1
        st = self.snapshot.status if self.snapshot else None
        self.uninstall_page.reset(packages=self.backend.installed_packages(),
                                  old_tool_backups=st.old_tool_backups if st else [])
        self.refresh()  # the choices wait for it

    def preview_removal(self, driver: str, page) -> None:
        """What else would go with the driver? A dry run: no password, no changes.
        ``page`` (Settings or Uninstall) gets the answer."""
        self._preview_for[page] = driver
        self._preview_timer.start()
        self._preview_loader.load_for(driver)

    def _on_removal_preview(self, preview: un.Preview) -> None:
        pages = [p for p, driver in self._preview_for.items() if driver == preview.driver]
        if not pages:
            return  # for an earlier choice; the one for this choice follows
        log.info("removal preview (%s): ok=%s, removed: %s, may be removed: %s", preview.driver,
                 preview.ok, [p.name for p in preview.removed], [p.name for p in preview.maybe])
        for page in pages:
            del self._preview_for[page]
            page.set_preview(preview)
        if not self._preview_for:
            self._preview_timer.stop()

    def _preview_timed_out(self) -> None:
        log.warning("removal preview: no answer")
        waiting, self._preview_for = self._preview_for, {}
        for page, driver in waiting.items():
            page.set_preview(un.Preview(driver))

    def leave_uninstall(self) -> None:
        self._un_steps, self._un_password, self._un_index = [], None, -1
        self.open_home()

    def start_uninstall(self, choices: un.Choices, password: bytes | None) -> bool:
        if self.busy():
            return False
        self._un_steps = un.plan_steps(choices, self.backend.installed_packages())
        self._un_password = password
        log.info("uninstall: %s", ", ".join(s.key for s in self._un_steps))
        return self._uninstall_next()

    def retry_uninstall(self) -> bool:
        for step in self._un_steps:
            if step.state in (un.FAILED, un.NOT_RUN):
                step.state = un.PENDING
                # Gone after all (then the helper is gone too and can't be asked).
                if step.key == un.STEP_PACKAGES and not self.backend.installed_packages():
                    step.state = un.DONE
        return self._uninstall_next()

    def _uninstall_next(self) -> bool:
        page = self.uninstall_page
        index = next((i for i, s in enumerate(self._un_steps) if s.state == un.PENDING), None)
        if index is None:
            self._uninstall_done()
            return True
        step = self._un_steps[index]
        self._un_index = index
        step.state, step.output = un.RUNNING, []
        page.set_steps(self._un_steps)
        if step.action is None:
            self._remove_user_files(step)
            return self._uninstall_next()
        stdin = self._un_password if step.password else None
        if not self._run(step.action, stdin):
            self._uninstall_step_failed(step)
            return False
        return True

    def _uninstall_step_running(self, action: str) -> bool:
        if not 0 <= self._un_index < len(self._un_steps):
            return False
        step = self._un_steps[self._un_index]
        return step.state == un.RUNNING and step.action == action

    def _uninstall_step_finished(self, code: int, cancelled: bool) -> None:
        step = self._un_steps[self._un_index]
        step.code = code
        step.output = self.action_output(step.action or "")
        if code in SUCCESS_EXITS:
            step.state = un.DONE
            self._un_removed += un.changed_lines(step.output)
            self._un_enroll |= any(un.AKMODS_KEY_QUEUED in line for line in step.output)
            self._un_delete |= step.key == un.STEP_KEY and code == 20
            if not any(s.password and s.state != un.DONE for s in self._un_steps):
                self._un_password = None  # no step needs it any more
            self._uninstall_next()
            return
        text = None
        if step.key == un.STEP_DRIVER:
            text = un.restore_failed_text(step.driver, code, step.output, self.runner.left)
        self._uninstall_step_failed(step, cancelled, text)

    def _uninstall_step_failed(self, step: un.Step, cancelled: bool = False,
                               text: str | None = None) -> None:
        log.warning("uninstall step %s stopped (%s)", step.key,
                    "cancelled" if cancelled else f"exit {step.code}")
        step.state = un.FAILED
        for later in self._un_steps[self._un_index + 1:]:
            later.state = un.NOT_RUN
        self.uninstall_page.set_steps(self._un_steps)
        self.uninstall_page.show_failed(cancelled, text)

    def user_file_targets(self) -> tuple[list[Path], list[Path]]:
        """(files to remove, folders to remove if then empty)."""
        from nv_guardian.diagnostics import current_log_path, default_log_path, file_dialog_state
        from nv_guardian.settings import autostart_path

        settings_file = self._settings_file or settings_path()
        log_file = current_log_path() or (None if self.backend.fake else default_log_path())
        cache = None if self.backend.fake else un.cache_home() / APP_ID
        targets = un.user_file_targets(settings_file, self._autostart_file or autostart_path(),
                                       log_file, cache)
        own_sounds = self._sounds_folder()
        targets += sorted(f for f in own_sounds.glob("*") if f.is_file())
        if not self.backend.fake:
            targets.append(file_dialog_state())
        folders = [] if self.backend.fake else [own_sounds, settings_file.parent] + (
            [log_file.parent] if log_file is not None else [])
        return targets, folders

    def _remove_user_files(self, step: un.Step) -> None:
        from nv_guardian.diagnostics import stop_file_logging

        targets, folders = self.user_file_targets()
        log.info("uninstall: removing the user's own files")
        self.uninstalled = True  # from now on nothing writes settings again
        stop_file_logging()
        removed, errors = un.remove_user_files(targets, folders)
        for path in removed:
            line = f"removed: {path}"
            step.output.append(line)
            self.uninstall_page.append_output(line)
        for err in errors:
            log.warning("uninstall: %s", err)
            self.uninstall_page.append_output(f"couldn't remove {err}")
        self._un_removed += [f"removed: {p}" for p in removed]
        step.state = un.DONE

    def _uninstall_done(self) -> None:
        steps = self._un_steps
        log.info("uninstall finished")
        self.uninstall_page.show_done(steps, self._un_removed, enroll_queued=self._un_enroll,
                                      delete_queued=self._un_delete)
        self._un_password = None
        # nv-guardian-cli and its files are gone: stop asking it for status.
        self._timer.stop()
        self._ready_timer.stop()
        self._debounce.stop()
        self._unwatch()
        self.notifications.close()

    def restart_after_uninstall(self) -> bool:
        cmd = self.backend.restart_command()
        self._on_action_started("restart")
        self.runner.run("restart", cmd, None)
        return True

    def diagnostics_text(self) -> str:
        return build_diagnostics(
            backend=self.backend.describe(),
            raw=self.snapshot.raw if self.snapshot else None,
            update_output=self._outputs.get(self._last_update, ()),
            update_log=Path(self.backend.available_path).with_name("update.log"),
            log_path=current_log_path(),
            setup_complete=self.settings.setup_complete)

    def copy_diagnostics(self) -> str:
        from PySide6.QtGui import QGuiApplication

        text = self.diagnostics_text()
        QGuiApplication.clipboard().setText(text)
        log.info("diagnostics copied to the clipboard (%d lines)", text.count("\n"))
        self.settings_page.set_diagnostics_status("Copied to the clipboard.")
        return text

    def action_output(self, action: str) -> list[str]:
        return list(self._outputs.get(action, ()))

    # ---- helper actions -----------------------------------------------------------

    def run_action(self, action: str, stdin: bytes | None = None) -> bool:
        """Run a helper action for the setup assistant, which shows its output
        and result itself. ``stdin`` (one-time passwords) is never logged."""
        self._external_action = True  # before starting: a missing helper finishes at once
        if not self._run(action, stdin):
            self._external_action = False
            return False
        return True

    def _run(self, action: str, stdin: bytes | None = None) -> bool:
        if self.busy():
            self.message.emit(APP_NAME, "Another driver operation is still running.")
            return False
        try:
            cmd = self.backend.action_command(action)
        except ValueError:
            log.error("refusing unknown helper action %r", action)
            return False
        if action in UPDATE_ACTIONS:  # on the disk first, in case this app doesn't see the end
            self.settings.update_started = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self._save()
        self._on_action_started(action)
        self.runner.run(action, cmd, stdin)
        self.update_tray()
        return True

    def check_now(self) -> bool:
        if not self._run(CHECK_ACTION):
            return False
        self._manual_check = "running"
        return True

    def first_check(self) -> None:
        """Right after Setup, without a password or a popup: so there's a result to show."""
        self._quiet_check = self._run(CHECK_ACTION)

    def start_update(self, without_copy: bool = False) -> bool:
        """``without_copy``: only after the user confirmed going on without a way back."""
        if self.busy():
            return False
        self.notifications.close()
        self.notifications.close_action()
        self.update_window.begin_update()
        self.runner.extra_steps = self.update_window.extra_steps
        self._last_update = "update-without-copy" if without_copy else "update"
        return self._run(self._last_update)

    def _repair(self) -> None:
        """Put an interrupted update right: the same as an update, but the backend
        first undoes what's left of the old one."""
        if not self.busy():
            self._fill_update_page(present=True)
            self.start_update()

    def _unheard_run(self) -> bool:
        """Does the status report an update that was started here, but whose end we didn't see?"""
        st, began = self.snapshot.status, self.settings.update_started
        if st is None or not began or not st.last_run_started or self.busy():
            return False
        try:
            return datetime.fromisoformat(st.last_run_started) >= datetime.fromisoformat(began)
        except (ValueError, TypeError):
            return False

    def _run_heard(self) -> None:
        if self.settings.update_started is not None:
            self.settings.update_started = None
            self._save()

    def _show_run(self) -> bool:
        """Say how such an update ended, or that it's still running."""
        st = self.snapshot.status
        title, text = run_note(st)
        if not text:
            return False
        running, key = st.last_run == RUN_RUNNING, self._update_key()
        self.home.show_recovery(text, None if running else True)
        if running:
            self._running_timer.start()
        if key is not None:
            self._prompted.add(key)  # not a second popup
        if st.last_run != self._run_told:
            self._run_told = st.last_run
            if key is not None and not running and st.last_run != "installed":
                self.notifications.notify_action(title, text, "View update", self.open_update_window)
            else:
                self.message.emit(title, text)
        return True

    def _recovery_seen(self) -> None:
        st = self.snapshot.status
        if self._unheard_run():
            self._run_heard()
            self._show_recovery()
            return
        self.settings.recovery_seen = st.recovery_at if st is not None else None
        self._save()
        self._show_recovery()

    def _show_recovery(self) -> None:
        st = self.snapshot.status
        text = recovery_text(st)
        restored = st is not None and st.recovery == "restored"
        seen = not text or (restored and st.recovery_at == self.settings.recovery_seen)
        if self._unheard_run():
            if (seen or st.last_run == RUN_RUNNING) and self._show_run():
                return
            self._run_heard()  # the recovery says it
        if seen:
            self.home.show_recovery("", True)
            return
        self.home.show_recovery(text, restored)
        if st.recovery_at != self._recovery_told:
            self._recovery_told = st.recovery_at
            if not (needs_repair(st) and self._repair_told):  # the update's own result said it
                self._notify_recovery(st, restored)

    def _repair_from_notification(self) -> None:
        if needs_repair(self.snapshot.status if self.snapshot else None):  # it may be an old one
            self._repair()
        else:
            self.open_update_window()

    def _notify_recovery(self, st, restored: bool) -> None:
        """"Repair now" starts the repair, which asks for the password first. A click on
        the notification itself only opens the Driver update page."""
        (title, text), key = recovery_note(st), self._update_key()
        if not restored:
            self.notifications.notify_action(title, text, "Repair now", self._repair_from_notification,
                                             urgent=True, on_click=self.open_update_window)
        elif key is not None:
            self._prompted.add(key)  # this one offers the update already
            self.notifications.notify_action(title, text, "View update", self.open_update_window)
        else:
            self.message.emit(title, text)

    def reboot(self) -> bool:
        return self._run("reboot")

    def _on_action_started(self, action: str) -> None:
        self._current_action = action
        self._outputs[action] = deque(maxlen=OUTPUT_KEEP_LINES)

    def _on_output(self, line: str) -> None:
        # Every helper line goes to the log file (passwords go to stdin, never here).
        log.info("helper: %s", line)
        if self._current_action in self._outputs:
            self._outputs[self._current_action].append(line)
        if self._external_action:
            return  # shown in the setup assistant's details
        if self._uninstall_step_running(self._current_action):
            self.uninstall_page.append_output(line)
        elif self.update_window.running:
            self.update_window.append_output(line)
        elif self._current_action == "restore":
            self.settings_page.restore_output_line(line)

    def _on_progress(self, p) -> None:
        if self.update_window.running:
            self.update_window.on_progress(p)
        elif self._uninstall_step_running(self._current_action):
            self.uninstall_page.on_progress(p)
        elif self._current_action == "restore":
            self.settings_page.restore_progress(p)

    def _on_screen(self, page) -> bool:
        """The window is open on this page, so its result can be seen there."""
        return page is not None and page.is_visible() and not self.main.isMinimized()

    def _notify_result(self, what: str, code: int) -> None:
        """``what``: "install" (during setup) or "update". nv-guardian-cli itself
        sends no notification when it's run from here."""
        if code in SUCCESS_EXITS:
            done = "installed" if what == "install" else "updated"
            self.message.emit(f"NVIDIA driver {done}",
                              "Restart to use the new driver." if code == 20 else "Done.")
        else:
            self.message.emit(f"NVIDIA driver {what} didn't finish",
                              update_failed_text(code, self.runner.left)
                              or f"Open {APP_NAME} for details.")

    def _on_action_finished(self, action: str, code: int) -> None:
        cancelled = code in PKEXEC_CANCELLED_EXITS
        updating = action in UPDATE_ACTIONS
        if updating and not self._stopped:
            self._run_heard()
        if updating:
            self._repair_told = (code == EXIT_LEFTOVERS
                                 or needs_repair(self.snapshot.status if self.snapshot else None))
        if updating and code == EXIT_UNAVAILABLE:
            self._wait_for_driver(True)
        elif updating and code in SUCCESS_EXITS:
            self._wait_for_driver(False)
        if self._external_action:
            self._external_action = False
            log.info("setup action %s exited %s", action, code)
            if action == "update" and not cancelled and not self._on_screen(self.assistant):
                self._notify_result("install", code)
            elif (action == "fedora-updates" and not cancelled
                  and not self._on_screen(self.assistant)):
                self.message.emit(APP_NAME, UPDATES_DONE if code == EXIT_REBOOT_REQUIRED
                                  else UPDATES_STOPPED)
        elif action == "restart":
            if not cancelled and code != 0:
                log.warning("restart exited %s", code)
                self.uninstall_page.restart_failed()
            self._current_action = ""
            return
        elif self._uninstall_step_running(action):
            self._current_action = ""
            step = self._un_steps[self._un_index]
            try:
                self._uninstall_step_finished(code, cancelled)
            except Exception as exc:  # never leave the page on "Uninstalling…"
                log.exception("uninstall step %s", step.key)
                self.uninstall_page.append_output(f"{type(exc).__name__}: {exc}")
                self._uninstall_step_failed(self._un_steps[self._un_index])
            self.update_tray()
            if not self.uninstalled:
                self.refresh()
            return
        elif action == "flatpak-sync":
            from nv_guardian.ui.pages import CANCELLED, FLATPAK_DONE, FLATPAK_FAILED
            self.compat.set_flatpak_status(FLATPAK_DONE if code == 0 else CANCELLED if cancelled
                                           else FLATPAK_FAILED)
        elif action in ("adopt", "adopt-no-timer") and self._flatpak_takeover:
            from nv_guardian.ui.pages import CANCELLED
            self._flatpak_takeover = False
            self.settings_page.set_old_flatpak_status(
                TAKE_OVER_DONE if code == 0 else CANCELLED if cancelled else TAKE_OVER_FAILED)
        elif updating:
            self.update_window.finish(code, self.runner.left)
            if not cancelled and not self._on_screen(self.update_window):
                if code == EXIT_NO_COPY:
                    self.notifications.notify_action(
                        "NVIDIA driver update is waiting for your choice", NO_COPY_SHORT, "Show",
                        self.update_window.present)
                else:
                    self._notify_result("update", code)
        elif action == CHECK_ACTION and self._quiet_check:
            self._quiet_check = False
            log.info("first update check exited %s", code)
        elif action == CHECK_ACTION:
            self._manual_check = "done"
            if cancelled:
                self._manual_check = ""
                self.message.emit(APP_NAME, "Update check cancelled.")
            elif code == EXIT_BUSY:
                self._manual_check = ""
                self.message.emit(APP_NAME, CHECK_BUSY_TEXT)
            elif code == EXIT_UNVERIFIED:
                # The tray and the Driver update page say so; no popup.
                self._manual_check = ""
            elif code not in CHECK_OK_EXITS:
                self._manual_check = ""
                log.warning("check-update exited %s", code)
                self.message.emit(APP_NAME, CHECK_FAILED)
        elif action == "reboot" and not cancelled and code != 0:
            log.warning("reboot exited %s", code)
            self.message.emit(APP_NAME, "Couldn't restart the computer. Please restart it yourself.")
        elif action in SETTINGS_ACTIONS:
            self._settings_action_finished(action, code, cancelled)
        self._current_action = ""
        self.update_tray()
        self.refresh()

    def _settings_action_finished(self, action: str, code: int, cancelled: bool) -> None:
        ok = code == 0
        if not ok:
            log.warning("%s exited %s", action, code)
        page = self.settings_page
        if action in ("timer-on", "timer-off"):
            # The checkbox follows the system once the status reloads.
            from nv_guardian.ui.pages import CANCELLED
            page.set_timer_result("" if ok else CANCELLED if cancelled else TIMER_FAILED)
        elif action == "remove-old-tool":
            from nv_guardian.ui.pages import CANCELLED, OLD_TOOL_DONE
            page.set_old_tool_status(OLD_TOOL_DONE if ok else CANCELLED if cancelled
                                     else OLD_TOOL_FAILED)
        elif action == "remove-old-flatpak-sync":
            from nv_guardian.ui.pages import CANCELLED, OLD_FLATPAK_DONE
            page.set_old_flatpak_status(OLD_FLATPAK_DONE if ok else CANCELLED if cancelled
                                        else OLD_FLATPAK_FAILED)
        elif action == "restore":
            out = self.action_output("restore")
            page.restore_finished(
                "ok" if ok else "cancelled" if cancelled else "failed",
                key_queued=any(un.AKMODS_KEY_QUEUED in line for line in out),
                text=un.restore_failed_text(un.DRIVER_RPMFUSION, code, out, self.runner.left))
