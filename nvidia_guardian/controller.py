"""Glue between the backend and the UI.

Flow:
    available.json changes (QFileSystemWatcher) / timer / after an action
      → SnapshotLoader (status --json, check --json, available.json)
      → tray state + main window pages + maybe the update popup
    popup / tray menu / sidebar / in-page buttons
      → the one main window, at the right page (``navigate``)
      → ActionRunner (pkexec helper <action>) → refresh
    Setup page (opened on startup until setup is confirmed)
      → run_action() on the same runner; the assistant shows the results

One helper action runs at a time. The popup is shown once per update per
session unless the user snoozes it (then it returns after the snooze) or
runs "Check for updates now" (shows it again, still honouring skip/snooze).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from nvidia_guardian.constants import (
    APP_NAME,
    EXIT_UPDATE_AVAILABLE,
    PKEXEC_CANCELLED_EXITS,
    REFRESH_INTERVAL_MS,
    SUCCESS_EXITS,
    TOPIC_SNAPSHOT_CHANGED,
)
from nvidia_guardian.events import LocalEventBus, event_bus
from nvidia_guardian.settings import (
    Settings,
    autostart_enabled,
    load_settings,
    save_settings,
    set_autostart,
)
from nvidia_guardian.snapshot import (
    CHECK_FAILED,
    Snapshot,
    TrayState,
    derive_tray_state,
    friendly_time,
    popup_text,
    update_headline,
)
from nvidia_guardian.state import StateStore
from nvidia_guardian.ui.notifications import (
    ACTION_LATER,
    ACTION_SKIP,
    ACTION_UPDATE,
    ACTION_DETAILS,
    UpdatePromptResult,
)
from nvidia_guardian.ui.main_window import (
    PAGE_COMPAT,
    PAGE_HOME,
    PAGE_SETTINGS,
    PAGE_SETUP,
    PAGE_UPDATE,
)
from nvidia_guardian.ui.processes import ActionRunner, SnapshotLoader

log = logging.getLogger(__name__)

CHECK_OK_EXITS = frozenset({0, EXIT_UPDATE_AVAILABLE})


class AppController(QObject):
    message = Signal(str, str)  # title, body: short feedback, shown by the tray
    snapshot_changed = Signal(object)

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
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.backend = backend
        self.tray = tray
        self.notifications = notifications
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
        self._watcher: QFileSystemWatcher | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(500)
        self._debounce.timeout.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_INTERVAL_MS)
        self._timer.timeout.connect(self.refresh)
        self._started = False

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
        self.update_window.update_requested.connect(self.start_update)
        self.update_window.reboot_requested.connect(self.reboot)
        self.update_window.snooze_requested.connect(self.snooze_update)
        self.update_window.skip_requested.connect(self.skip_update)
        self.update_window.check_requested.connect(self.check_now)
        self.update_window.home_requested.connect(self.open_home)
        self.home.check_requested.connect(self.check_now)
        self.home.refresh_requested.connect(self.refresh)
        self.home.readiness_requested.connect(self.open_readiness)
        self.home.update_requested.connect(self.open_update_window)
        self.home.detected.connect(self._on_detected)
        self.compat.setup_requested.connect(self.open_setup)
        self.compat.recheck_requested.connect(self.refresh)
        self.settings_page.saved.connect(self.apply_settings_page)
        self.main.restore_geometry_hex(self.settings.window_geometry)
        self.setup_assistant()
        self._watch()
        self._timer.start()
        self.refresh()

    def stop(self) -> None:
        if self._started and self.main.isVisible():
            self._save_geometry()
        self._timer.stop()
        self._debounce.stop()
        self.notifications.close()
        self._unwatch()

    def busy(self) -> bool:
        return self.runner.is_running()

    def can_quit(self) -> bool:
        if self.busy():
            self.message.emit(APP_NAME, "Please wait: a driver operation is still running.")
            return False
        return True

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
        self.update_tray()
        self._bus.publish(TOPIC_SNAPSHOT_CHANGED, snap)
        self.snapshot_changed.emit(snap)
        self.compat.show_check(snap.check)
        self._refresh_update_page()
        manual = self._manual_check == "done"
        if manual:
            self._manual_check = ""
        self.maybe_prompt(manual=manual)

    def _update_key(self):
        av = self.snapshot.available if self.snapshot else None
        return av.update_key if av is not None else None

    def current_tray_state(self) -> TrayState:
        snap = self.snapshot or Snapshot()
        return derive_tray_state(snap, busy=self.busy(),
                                 skipped=self.settings.is_skipped(self._update_key()))

    def update_tray(self) -> None:
        state = self.current_tray_state()
        self.tray.set_state(state, update_ready=self._update_key() is not None)
        self.state.set(state, self.snapshot)
        self.main.set_nav_enabled(not self.busy())
        self.home.set_busy(self.busy())
        if self.snapshot is not None:
            self.home.show_snapshot(self.snapshot, state)

    def maybe_prompt(self, manual: bool = False) -> bool:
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
        if (key in self._prompted or not self.settings.should_prompt(key)
                or self.busy() or self.update_window.is_visible()):
            return False
        self._prompted.add(key)
        self._prompt_key = key
        self.notifications.show_update_available(
            popup_text(self.snapshot.available), self.settings.default_snooze_days,
            self.on_prompt_result)
        return True

    def _last_check_note(self) -> str:
        av = self.snapshot.available if self.snapshot else None
        if av is None:
            return ""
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
        }[page]()

    def open_home(self) -> None:
        self.main.show_page(PAGE_HOME)

    def open_update_window(self) -> bool:
        """Driver update page. True if it offers an update (or one is running)."""
        if self.update_window.running:
            self.update_window.present()
            return True
        av = self.snapshot.available if self.snapshot else None
        if av is None or not av.has_update:
            self.update_window.show_no_update(self._last_check_note())
            return False
        self.notifications.close()
        self.update_window.open(av, self.snapshot.status, self.gpu,
                                self.settings.default_snooze_days)
        return True

    def _refresh_update_page(self) -> None:
        """Keep an open Driver update page current, without bringing it forward."""
        page = self.update_window
        if not page.is_visible() or page.running or page.end_state is not None:
            return
        av = self.snapshot.available if self.snapshot else None
        if av is not None and av.has_update:
            page.open(av, self.snapshot.status, self.gpu, self.settings.default_snooze_days,
                      present=False)
        else:
            page.show_no_update(self._last_check_note(), present=False)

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
        self.compat.show_check(self.snapshot.check if self.snapshot else None)
        self.main.show_page(PAGE_COMPAT)
        self.refresh()

    def _on_detected(self, info) -> None:
        if info is not None:
            self.gpu = info.gpu_model

    def _save_geometry(self) -> None:
        self.settings.window_geometry = self.main.geometry_hex()
        self._save()

    def setup_assistant(self):
        if self.assistant is None:
            if self._assistant_factory is None:
                from nvidia_guardian.ui.processes import SetupLoader
                from nvidia_guardian.ui.setup_assistant import SetupAssistant

                self._assistant_factory = lambda c: SetupAssistant(
                    c, SetupLoader(c.backend, c), host=c.main, parent=c)
            self.assistant = self._assistant_factory(self)
            self.assistant.completed.connect(self._on_setup_completed)
        return self.assistant

    def open_setup(self) -> None:
        self.setup_assistant().open()

    def check_setup_on_startup(self) -> None:
        self.setup_assistant().check_on_startup()

    def _on_setup_completed(self) -> None:
        self.message.emit(APP_NAME, f"{APP_NAME} is in your system tray and will let you "
                          "know when a new driver is available.")
        self.refresh()

    def save(self) -> None:
        self._save()

    def autostart_on(self) -> bool:
        return autostart_enabled(self._autostart_file)

    def set_autostart(self, enabled: bool) -> None:
        try:
            set_autostart(enabled, self._autostart_file)
        except OSError as exc:
            log.error("could not change autostart: %s", exc)

    def open_settings(self) -> None:
        self.settings_page.load(self.settings, self.autostart_on())
        self.main.show_page(PAGE_SETTINGS)

    def apply_settings_page(self) -> None:
        autostart = self.settings_page.apply_to(self.settings)
        ok = True
        try:
            save_settings(self.settings, self._settings_file)
            set_autostart(autostart, self._autostart_file)
        except OSError as exc:
            log.error("could not save settings: %s", exc)
            ok = False
        self.settings_page.load(self.settings, self.autostart_on())
        self.settings_page.show_saved(ok)
        self.update_tray()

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
        self.runner.run(action, cmd, stdin)
        self.update_tray()
        return True

    def check_now(self) -> bool:
        if not self._run("check-update"):
            return False
        self._manual_check = "running"
        return True

    def start_update(self) -> bool:
        if self.busy():
            return False
        self.notifications.close()
        self.update_window.begin_update()
        return self._run("update")

    def reboot(self) -> bool:
        return self._run("reboot")

    def _on_output(self, line: str) -> None:
        if self._external_action:
            return  # shown in the setup assistant's details
        if self.update_window.running:
            self.update_window.append_output(line)
        else:
            log.info("helper: %s", line)

    def _on_progress(self, p) -> None:
        if self.update_window.running:
            self.update_window.on_progress(p)

    def _on_action_finished(self, action: str, code: int) -> None:
        cancelled = code in PKEXEC_CANCELLED_EXITS
        if self._external_action:
            self._external_action = False
            log.info("setup action %s exited %s", action, code)
        elif action == "update":
            self.update_window.finish(code)
            if not self.update_window.is_visible():
                if code in SUCCESS_EXITS:
                    self.message.emit("NVIDIA driver updated",
                                      "Reboot to use the new driver." if code == 20 else "Done.")
                elif not cancelled:
                    self.message.emit("NVIDIA driver update didn't finish",
                                      "Open the update window for details.")
        elif action == "check-update":
            self._manual_check = "done"
            if cancelled:
                self._manual_check = ""
                self.message.emit(APP_NAME, "Update check cancelled.")
            elif code not in CHECK_OK_EXITS:
                self._manual_check = ""
                log.warning("check-update exited %s", code)
                self.message.emit(APP_NAME, CHECK_FAILED)
        elif action == "reboot" and not cancelled and code != 0:
            log.warning("reboot exited %s", code)
            self.message.emit(APP_NAME, "Couldn't restart the computer. Please restart it yourself.")
        self.update_tray()
        self.refresh()
