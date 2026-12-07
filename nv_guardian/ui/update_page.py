# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Driver update page of the main window (from ``QtUpdateWindow`` in the
archived ``dev/visual_test.py``).

A "620.85.02 → 625.12.04" header with the exact driver and kernel builds
right under it (always visible; CrowOfTheNorth wants them here, unlike the popup and
tray, which use plain words), a short "What happens" paragraph, a
release-notes link and the choices: Skip this version · Remind me in … ·
Update now (the popup's "Details" lands here). The helper's log is under
"Show details". With no update, the page says so and offers a check.

Everything shown comes from real data:
- Versions come from ``available.json`` / ``status --json``.
- Steps and the progress bar come only from the helper's ``@@PROGRESS``
  lines; a step turns green when the next one starts or the helper exits
  with success. "Step N of M" counts the rows of that list.
- After an install, "What was installed" comes from a fresh ``status --json``.
- The end state comes only from the helper's exit code: 0 → done, 20 →
  installed, restart needed (Restart now / Later), 51 → a question, 126/127 → password prompt
  cancelled, anything else → didn't finish. "Success" is never shown otherwise.
- A repair (an update was cut off and couldn't be undone completely) is the same
  update with its own titles and one button: the backend first undoes the rest.
- Release notes: the window links to NVIDIA's release page for the driver
  (asked from GitHub in the background). "Release notes unavailable." only
  when there is no link at all.
"""

from __future__ import annotations

import json
import logging

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QFont, QPalette
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.backend import Progress
from nv_guardian.constants import (
    BASIC_DRIVER_MARK,
    CHECKING_TEXT,
    EXIT_NO_COPY,
    EXIT_REBOOT_REQUIRED,
    EXIT_UNDONE,
    EXIT_UPDATES_FIRST,
    HELD_WARNING_DAYS,
    NO_COPY_ANYWAY,
    NO_COPY_REPAIR_ANYWAY,
    NO_COPY_NOT_NOW,
    NO_COPY_QUESTION,
    NO_COPY_REPAIR_QUESTION,
    NO_COPY_REPAIR_STOPPED,
    NOTHING_CHANGED_TEXT,
    OPEN_DISCOVER,
    PKEXEC_CANCELLED_EXITS,
    RELEASES_API,
    SNOOZE_CHOICES_DAYS,
    SUCCESS_EXITS,
    retry_label,
    update_failed_text,
)
from nv_guardian.models import AvailableInfo, StatusInfo
from nv_guardian.snapshot import (
    HELD_SECURITY_TEXT,
    driver_changes,
    includes_system_update,
    on_basic_driver,
    NEEDS_REPAIR,
    recovery_text,
    repair_label,
)
from nv_guardian.ui.log_view import LogView
from nv_guardian.ui.main_window import PAGE_UPDATE, bold_font, title_font
from nv_guardian.ui.notifications import snooze_label
from nv_guardian.ui.progress import (  # noqa: F401  (re-exported for callers)
    STEP_COMPLETED,
    STEP_FAILED,
    STEP_IN_PROGRESS,
    STEP_PAUSED,
    STEP_PENDING,
    ProgressPanel,
)
from nv_guardian.versions import is_known_version

log = logging.getLogger(__name__)


END_DONE = "done"
END_REBOOT = "reboot"
END_WAITING = "waiting"      # asked the user something; nothing changed so far
END_CANCELLED = "cancelled"
END_FAILED = "failed"

NO_UPDATE_TITLE = "No driver update available"
REPAIR_TITLE = NEEDS_REPAIR
REPAIR_RUNNING_TITLE = "Repairing the interrupted update"
INSTALLED_TITLE = "Update installed. Restart to finish."
REPAIR_DONE_TITLE = "The repair is finished"
REPAIR_NOTE = "This also finishes the update that was interrupted."
BASIC_RUNNING_TITLE = "Putting the NVIDIA driver back"
BASIC_NOTE = "This puts the NVIDIA driver back."
WHAT_HAPPENS_TITLE, WHAT_INSTALLED_TITLE = "What happens", "What was installed"
UNVERIFIED_TITLE = "New drivers can't be verified"
NOTES_LINK_TEXT = "View NVIDIA's release notes"
NOTES_UNAVAILABLE = "Release notes unavailable."
GITHUB_RELEASE_PAGE = "https://github.com/NVIDIA/open-gpu-kernel-modules/releases/tag/{version}"

WHAT_HAPPENS_DRIVER = (
    "NV Guardian downloads NVIDIA {driver}, signed by Universal Blue{extra}, and sets your "
    "computer to use it the next time it starts. You'll be asked for your password once, "
    "and a restart is needed afterwards."
)
WHAT_HAPPENS_SYSTEM = (
    "NV Guardian installs a Linux system update together with a matching copy of your "
    "NVIDIA {driver} driver, signed by Universal Blue, and sets your computer to use it "
    "the next time it starts. You'll be asked for your password once, and a restart is "
    "needed afterwards."
)
END_TEXT = {
    END_DONE: "Done. The update finished and no restart is needed.",
    END_REBOOT: "The new driver is installed. Restart to start using it; games may fail "
                "to start until you do.",
    END_CANCELLED: "The password prompt was cancelled, so nothing was changed.",
    END_FAILED: "The update didn't finish. See the details below.",
}


FLATPAK_RUNTIME_MISSING = (
    "⚠ Flatpak games (Steam, Heroic…) may not work until Flathub publishes the matching "
    "graphics runtime. You can wait, or update anyway.")


def parse_release_notes(data: bytes | None) -> str | None:
    """GitHub release JSON → link to NVIDIA's release notes, or None.

    NVIDIA's release body is just a link to its driver details page; use it
    when it is an nvidia.com https URL, else the GitHub release page.
    """
    if not data:
        return None
    try:
        d = json.loads(data)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    body = d.get("body") if isinstance(d.get("body"), str) else ""
    body = body.strip()
    if body.startswith("https://www.nvidia.com/") and " " not in body and "\n" not in body:
        return body
    url = d.get("html_url")
    if isinstance(url, str) and url.startswith("https://github.com/"):
        return url
    return None


def fallback_notes_link(version: str | None) -> str | None:
    """NVIDIA publishes every open-driver release under this GitHub tag."""
    return GITHUB_RELEASE_PAGE.format(version=version) if is_known_version(version) else None


def release_notes_link(version: str, data: bytes | None, http_status: int | None) -> str | None:
    """Link to show after asking GitHub. A 404 means there truly is no release page."""
    link = parse_release_notes(data)
    if link:
        return link
    if http_status == 404:
        return None
    return fallback_notes_link(version)  # offline or rate-limited: the tag page still exists


class ReleaseNotesFetcher(QObject):
    """Asks GitHub for the release-notes link without blocking."""

    finished = Signal(str, object)  # version, link | None

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._nam: QNetworkAccessManager | None = None
        self._last_reply: QNetworkReply | None = None

    def fetch(self, version: str) -> None:
        if self._nam is None:
            self._nam = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(RELEASES_API.format(version=version)))
        request.setRawHeader(b"Accept", b"application/vnd.github+json")
        request.setRawHeader(b"User-Agent", b"nv-guardian")
        request.setTransferTimeout(15_000)
        reply = self._nam.get(request)
        reply.finished.connect(lambda: self._done(version, reply))

    def _done(self, version: str, reply: QNetworkReply) -> None:
        ok = reply.error() == QNetworkReply.NetworkError.NoError
        data = reply.readAll().data() if ok else None
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if not ok:
            log.info("release notes for %s: %s", version, reply.errorString())
        # Not deleteLater: PySide can crash on it (see processes.ActionRunner._done).
        if self._last_reply is not None and self._last_reply is not reply:
            self._last_reply.setParent(None)
        self._last_reply = reply
        self.finished.emit(version, release_notes_link(version, data, status if isinstance(status, int) else None))


class UpdatePage(QObject):
    """The Driver update page. ``host`` is the main window (None in some tests:
    the page widget is then shown on its own)."""

    update_requested = Signal()
    update_without_copy_requested = Signal()
    reboot_requested = Signal()
    snooze_requested = Signal(int)   # days
    skip_requested = Signal()
    check_requested = Signal()
    discover_requested = Signal()
    home_requested = Signal()

    def __init__(self, host=None, fetcher: ReleaseNotesFetcher | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._host = host
        self._fetcher = fetcher if fetcher is not None else ReleaseNotesFetcher(self)
        self._fetcher.finished.connect(self._on_notes)
        self._version = ""
        self.running = False
        self.end_state: str | None = None
        self.has_update = False
        self.repair = False
        self._basic = False  # the repair puts the NVIDIA driver back
        self.checking = False
        self._current = ("unknown", "unknown")  # driver and kernel before the update
        self._gpu = self._builds = ""
        self._check_details = ""
        self._build()
        if host is not None:
            host.add_page(PAGE_UPDATE, self.widget)

    # ---- public API -------------------------------------------------------

    def is_visible(self) -> bool:
        if self._host is not None:
            return self._host.is_showing(PAGE_UPDATE)
        return self.widget.isVisible()

    def present(self) -> None:
        if self._host is not None:
            self._host.show_page(PAGE_UPDATE)
        else:
            self.widget.show()

    def open(self, available: AvailableInfo | None, status: StatusInfo | None, gpu: str = "",
             default_snooze_days: int = 1, present: bool = True, repair: bool = False) -> None:
        """``repair``: an interrupted update has to be put right; ``available`` may
        then be None (no details are shown)."""
        if not self.running:
            self.repair = repair
            self._basic = on_basic_driver(status)
            self._fill(available, status, gpu, default_snooze_days)
        if not present:
            return
        self.present()
        log.info("update page opened: %s", self.header_label.text())

    def show_no_update(self, note: str = "", present: bool = True, unverified: bool = False,
                       details: str = "") -> None:
        """No update to offer: say so, with the last check and a check button.
        ``unverified``: there may be one, but it couldn't be confirmed as genuine.
        ``details`` goes under "Show details", which stays folded."""
        if self.running:
            if present:
                self.present()
            return
        self.has_update = self.repair = False
        self.end_state = None
        self.versions_label.setVisible(False)
        self.header_label.setText(UNVERIFIED_TITLE if unverified else NO_UPDATE_TITLE)
        if details != self._check_details:  # leave an update's own output alone
            self._check_details = details
            self.output_view.show_from_top(details)
        self.builds_label.setVisible(False)
        self.subtitle_label.setText(note)
        self.subtitle_label.setVisible(bool(note))
        self._update_box.setVisible(False)
        self._progress_box.setVisible(False)
        self.result_label.setVisible(False)
        self._set_buttons(check=True)
        if present:
            self.present()

    def set_checking(self, checking: bool) -> None:
        """A check is running: say so, and don't offer anything until it's done."""
        if checking == self.checking:
            return
        self.checking = checking
        self._show_checking()
        if not self.running:
            for b in self._check_locked:
                b.setEnabled(not checking)

    def _show_checking(self) -> None:
        self._checking_box.setVisible(self.checking)
        # "No driver update available" isn't known until the check is done.
        self.header_label.setVisible(not self.checking or self.has_update or self.repair)

    def notes_text(self) -> str:
        return self.notes_label.text()

    def step_statuses(self) -> dict[str, str]:
        return self._progress_box.statuses()

    def progress_value(self) -> int:
        return self._progress_box.value()

    def output_text(self) -> str:
        return self.output_view.toPlainText()

    def begin_update(self) -> None:
        """The helper is starting; show the progress area."""
        self.running = True
        self.end_state = None
        if self.repair:
            self.header_label.setText(BASIC_RUNNING_TITLE if self._basic else REPAIR_RUNNING_TITLE)
        # The undo adds a row, unless the run that asked the question already did it.
        undone = any(s.startswith("Undoing an earlier") for s in self._progress_box.statuses())
        self._progress_box.reset(expected=1 if self.repair and not undone else 0)
        self._check_details = ""
        self.output_view.clear()
        self.output_view.follow()
        self._progress_box.setVisible(True)
        self.result_label.setVisible(False)
        self._set_buttons(update=True)
        self.update_button.setEnabled(False)

    @property
    def extra_steps(self) -> int:
        """Steps the backend doesn't count (see ``StepCounter``)."""
        return self._progress_box.expected

    def on_progress(self, p: Progress) -> None:
        self._progress_box.on_progress(p)

    def append_output(self, line: str) -> None:
        if line:
            self.output_view.append_line(line)

    def finish(self, code: int, left: list[str] = ()) -> None:
        """Show the end state for the helper's real exit code. ``left``: what a
        failed install couldn't put back."""
        self.running = False
        if code in SUCCESS_EXITS:
            self.end_state = END_REBOOT if code == EXIT_REBOOT_REQUIRED else END_DONE
            self._progress_box.finish(True)
            self._update_box.setVisible(False)  # it says what will happen; see show_installed
            self.subtitle_label.setVisible(False)
        elif code == EXIT_NO_COPY:
            self.end_state = END_WAITING
            self._progress_box.wait_for_choice()
        elif code in PKEXEC_CANCELLED_EXITS:
            self.end_state = END_CANCELLED
            self._progress_box.setVisible(False)
        else:
            self.end_state = END_FAILED
            self._progress_box.finish(False, undone=code == EXIT_UNDONE,
                                      stopped=code == EXIT_UPDATES_FIRST)
            self.set_details_visible(code not in NOTHING_CHANGED_TEXT and BASIC_DRIVER_MARK not in left)
        if self.end_state == END_DONE:  # nothing new was installed
            self.versions_label.setVisible(False)
        if self.end_state == END_REBOOT:
            if not self.repair:  # the title was the versions; they move below it
                self.versions_label.setText(self.header_label.text())
                self.versions_label.setVisible(bool(self.versions_label.text()))
            self.header_label.setText(INSTALLED_TITLE)
        elif self.repair and self.end_state != END_WAITING:
            self.header_label.setText(REPAIR_DONE_TITLE if self.end_state == END_DONE else REPAIR_TITLE)
        question = NO_COPY_REPAIR_QUESTION if self.repair else NO_COPY_QUESTION
        self.result_label.setText(question if self.end_state == END_WAITING
                                  else update_failed_text(code, list(left)) or END_TEXT[self.end_state])
        self.append_output(f"(finished with exit code {code})")  # details only
        self.result_label.setVisible(True)
        if self.end_state == END_REBOOT:
            self._set_buttons(reboot=True)
        elif self.end_state == END_DONE:
            self._set_buttons()
        elif self.end_state == END_WAITING:
            self.anyway_button.setText(NO_COPY_REPAIR_ANYWAY if self.repair else NO_COPY_ANYWAY)
            self._set_buttons(no_copy=True)
            self.not_now_button.setFocus()
        else:
            # Retry is allowed after a cancel or failure, never after success.
            basic = BASIC_DRIVER_MARK in left
            self._set_buttons(update=True, choices=not self.repair and not basic, reboot=basic,
                              discover=code == EXIT_UPDATES_FIRST)
            self.update_button.setText(retry_label(code) if self.end_state == END_FAILED else self._start_text)
        log.info("update finished: exit %s -> %s", code, self.end_state)

    def show_installed(self, st: StatusInfo | None) -> None:
        """After a successful install: what's on the computer now, from a fresh status."""
        if self.end_state != END_REBOOT or st is None or not st.installed_driver or not st.installed_kernel:
            return
        driver, kernel = self._current
        self._show_builds(
            f"Until you restart:  NVIDIA {driver}  ·  Linux {kernel}\n"
            f"After the restart:  NVIDIA {st.installed_driver}  ·  Linux {st.installed_kernel}")
        self.builds_label.setVisible(True)
        extra = ", together with a Linux system update" if st.installed_kernel != kernel else ""
        self.what_title.setText(WHAT_INSTALLED_TITLE)
        self.what_label.setText(f"NVIDIA {st.installed_driver}, signed by Universal Blue{extra}.")
        self.held_label.setVisible(False)
        self.flatpak_label.setVisible(False)
        self.notes_label.setVisible(st.installed_driver == self._version)
        self._update_box.setVisible(True)

    def _show_builds(self, text: str) -> None:
        self._builds = text
        self.builds_label.setText(text + (f"\nGraphics card:  {self._gpu}" if self._gpu else ""))

    def set_gpu(self, gpu: str) -> None:
        """Found out in the background, maybe after the page was filled."""
        self._gpu = gpu
        self._show_builds(self._builds)

    def set_details_visible(self, visible: bool) -> None:
        self._details_box.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def details_visible(self) -> bool:
        return not self._details_box.isHidden()

    def snooze_days(self) -> int:
        return int(self.snooze_combo.currentData())

    # ---- internals ----------------------------------------------------------

    def _set_buttons(self, *, update: bool = False, choices: bool = False, reboot: bool = False,
                     check: bool = False, discover: bool = False, no_copy: bool = False) -> None:
        self.anyway_button.setVisible(no_copy)
        self.not_now_button.setVisible(no_copy)
        self.not_now_button.setDefault(no_copy)
        self.update_button.setDefault(not no_copy)
        self.reboot_button.setDefault(reboot and not update)
        self.discover_button.setVisible(discover)
        self.update_button.setVisible(update)
        self.update_button.setEnabled(update)
        for w in (self.skip_button, self.snooze_combo, self.snooze_button):
            w.setVisible(choices)
            w.setEnabled(choices)
        self.reboot_button.setVisible(reboot)
        self.later_button.setVisible(reboot)
        self.check_button.setVisible(check)
        if self.checking:  # the page was refilled during a check
            self._show_checking()
            for b in self._check_locked:
                b.setEnabled(False)

    def _fill(self, av: AvailableInfo | None, st: StatusInfo | None, gpu: str, snooze_days: int) -> None:
        self.has_update = av is not None
        self._start_text = repair_label(av) if self.repair else "Update now"
        self._gpu = gpu
        self.versions_label.setVisible(False)
        if av is not None:
            self._fill_versions(av, st)
        else:
            self._current = ((st.loaded_driver if st else None) or "unknown",
                             (st.running_kernel if st else None) or "unknown")
            self.builds_label.setVisible(False)
            self.subtitle_label.setVisible(False)
            self._update_box.setVisible(False)
        if self.repair:
            if av is not None:
                self.versions_label.setText(self.header_label.text())
                self.versions_label.setVisible(True)
            self.header_label.setText(REPAIR_TITLE)
            self.subtitle_label.setText((BASIC_NOTE if self._basic else REPAIR_NOTE) if av is not None
                                        else recovery_text(st))
            self.subtitle_label.setVisible(True)
        self.end_state = None
        self._progress_box.reset()
        self._progress_box.setVisible(False)
        self.result_label.setVisible(False)
        self.update_button.setText(self._start_text)
        self._set_buttons(update=True, choices=not self.repair)
        index = self.snooze_combo.findData(snooze_days)
        self.snooze_combo.setCurrentIndex(max(0, index))
        self._check_details = ""
        self.output_view.clear()
        self.output_view.follow()
        self.set_details_visible(False)

    def _fill_versions(self, av: AvailableInfo, st: StatusInfo | None) -> None:
        cur_driver = (st.loaded_driver if st else None) or av.current_driver or "unknown"
        cur_kernel = (st.running_kernel if st else None) or av.current_kernel or "unknown"
        self._current = (cur_driver, cur_kernel)
        new_driver = av.available_driver or "unknown"
        new_kernel = av.available_kernel or "unknown"
        self._show_builds(
            f"Current:  NVIDIA {cur_driver}  ·  Linux {cur_kernel}\n"
            f"Available:  NVIDIA {new_driver}  ·  Linux {new_kernel}")
        self.builds_label.setVisible(True)
        if driver_changes(av):
            self.header_label.setText(f"{cur_driver} → {new_driver}")
            self.subtitle_label.setText("")
            extra = ", together with a Linux system update" if includes_system_update(av) else ""
            self.what_label.setText(WHAT_HAPPENS_DRIVER.format(driver=new_driver, extra=extra))
        else:
            self.header_label.setText(f"NVIDIA {new_driver}")
            self.subtitle_label.setText("A Linux system update for your driver.")
            self.what_label.setText(WHAT_HAPPENS_SYSTEM.format(driver=new_driver))
        self.subtitle_label.setVisible(bool(self.subtitle_label.text()))
        held = av.held_days is not None and av.held_days >= HELD_WARNING_DAYS
        self.held_label.setText(HELD_SECURITY_TEXT if held else "")
        self.held_label.setVisible(held)
        # Flathub hasn't published the matching runtime yet: warn, never block.
        no_runtime = av.flatpak_runtime_available is False
        self.flatpak_label.setText(FLATPAK_RUNTIME_MISSING if no_runtime else "")
        self.flatpak_label.setVisible(no_runtime)
        self.what_title.setText(WHAT_HAPPENS_TITLE)
        self.notes_label.setVisible(True)
        self._update_box.setVisible(True)
        if av.available_driver and av.available_driver != self._version:
            self._version = av.available_driver
            # Usable right away; replaced by NVIDIA's own page when GitHub answers.
            self._set_notes_link(fallback_notes_link(av.available_driver))
            self._fetcher.fetch(av.available_driver)

    def _set_notes_link(self, link: str | None) -> None:
        if link is None:
            self.notes_label.setText(NOTES_UNAVAILABLE)
        else:
            self.notes_label.setText(f'<a href="{link}">{NOTES_LINK_TEXT}</a>')

    def _on_notes(self, version: str, link) -> None:
        if version != self._version:
            return
        self._set_notes_link(link)

    def _build(self) -> None:
        self.widget = QWidget()
        layout = QVBoxLayout(self.widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        kind_label = QLabel("NVIDIA driver update")
        kind_label.setForegroundRole(QPalette.ColorRole.PlaceholderText)  # dimmed
        self.header_label = QLabel()
        self.header_label.setFont(title_font(self.header_label, 1.8))
        self.header_label.setWordWrap(True)
        # Only for a repair, whose title isn't the version.
        self.versions_label = QLabel()
        self.versions_label.setFont(title_font(self.versions_label, 1.2))
        self.versions_label.setVisible(False)
        self.builds_label = QLabel()
        self.builds_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        small = QFont(self.builds_label.font())
        small.setPointSizeF(small.pointSizeF() * 0.9)
        self.builds_label.setFont(small)
        self.builds_label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.subtitle_label = QLabel()
        self.subtitle_label.setWordWrap(True)

        self._checking_box = QWidget()
        cl = QVBoxLayout(self._checking_box)
        cl.setContentsMargins(0, 0, 0, 0)
        self.checking_label = QLabel(CHECKING_TEXT)
        self.checking_label.setFont(bold_font(self.checking_label))
        self.checking_bar = QProgressBar()
        self.checking_bar.setRange(0, 0)  # moving: how long it takes isn't known
        self.checking_bar.setTextVisible(False)
        cl.addWidget(self.checking_label)
        cl.addWidget(self.checking_bar)
        self._checking_box.setVisible(False)

        # What the update does (hidden when there's nothing to install).
        self._update_box = QWidget()
        ul = QVBoxLayout(self._update_box)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(10)
        self.held_label = QLabel()
        self.held_label.setWordWrap(True)
        self.held_label.setFont(bold_font(self.held_label))
        self.flatpak_label = QLabel()
        self.flatpak_label.setWordWrap(True)
        self.flatpak_label.setVisible(False)
        self.what_title = QLabel(WHAT_HAPPENS_TITLE)
        self.what_title.setFont(bold_font(self.what_title))
        self.what_label = QLabel()
        self.what_label.setWordWrap(True)
        self.notes_label = QLabel(NOTES_UNAVAILABLE)
        self.notes_label.setOpenExternalLinks(True)
        for w in (self.held_label, self.flatpak_label, self.what_title, self.what_label,
                  self.notes_label):
            ul.addWidget(w)

        self._progress_box = ProgressPanel()
        self._progress_box.setVisible(False)
        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.result_label.setFont(bold_font(self.result_label))
        self.result_label.setVisible(False)

        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.toggled.connect(self.set_details_visible)
        self._details_box = QWidget()
        dl = QVBoxLayout(self._details_box)
        dl.setContentsMargins(0, 0, 0, 0)
        self.output_view = LogView()
        self.output_view.setFixedHeight(200)
        dl.addWidget(self.output_view)

        buttons = QHBoxLayout()
        buttons.addWidget(self.details_button)
        buttons.addStretch()
        self.skip_button = QPushButton("Skip this version")
        self.snooze_combo = QComboBox()
        for days in SNOOZE_CHOICES_DAYS:
            self.snooze_combo.addItem(snooze_label(days), days)
        self.snooze_button = QPushButton("Remind me later")
        self.check_button = QPushButton("Check for updates")
        self.discover_button = QPushButton(OPEN_DISCOVER)
        self.later_button = QPushButton("Later")
        self.reboot_button = QPushButton("Restart now")
        self._start_text = "Update now"
        self.update_button = QPushButton(self._start_text)
        self.update_button.setDefault(True)
        self.anyway_button = QPushButton(NO_COPY_ANYWAY)
        self.anyway_button.setAutoDefault(False)
        self.not_now_button = QPushButton(NO_COPY_NOT_NOW)
        for b in (self.skip_button, self.snooze_combo, self.snooze_button, self.check_button,
                  self.discover_button, self.later_button, self.reboot_button,
                  self.update_button, self.anyway_button, self.not_now_button):
            buttons.addWidget(b)
        self._check_locked = (self.skip_button, self.snooze_combo, self.snooze_button,
                              self.check_button, self.reboot_button, self.update_button,
                              self.anyway_button)
        self.skip_button.clicked.connect(self.skip_requested.emit)
        self.snooze_button.clicked.connect(lambda: self.snooze_requested.emit(self.snooze_days()))
        self.check_button.clicked.connect(self.check_requested.emit)
        self.discover_button.clicked.connect(self.discover_requested.emit)
        self.later_button.clicked.connect(self.home_requested.emit)
        self.reboot_button.clicked.connect(self.reboot_requested.emit)
        self.update_button.clicked.connect(self._on_update_clicked)
        self.anyway_button.clicked.connect(self._on_anyway_clicked)
        self.not_now_button.clicked.connect(self._on_not_now_clicked)

        for w in (kind_label, self.header_label, self._checking_box, self.versions_label,
                  self.builds_label, self.subtitle_label,
                  self._update_box, self._progress_box, self.result_label):
            layout.addWidget(w)
        layout.addLayout(buttons)
        layout.addWidget(self._details_box)
        self.set_details_visible(False)
        self.show_no_update_state()

    def show_no_update_state(self) -> None:
        self.header_label.setText(NO_UPDATE_TITLE)
        self.builds_label.setVisible(False)
        self.subtitle_label.setVisible(False)
        self._update_box.setVisible(False)
        self._set_buttons(check=True)

    def _on_anyway_clicked(self) -> None:
        if self.running:
            return
        self.anyway_button.setEnabled(False)
        log.warning("the user chose to update without a way back")
        self.update_without_copy_requested.emit()
        self.anyway_button.setEnabled(True)

    def _on_not_now_clicked(self) -> None:
        self.end_state = None
        if self.repair:
            self.header_label.setText(REPAIR_TITLE)
        self._progress_box.setVisible(False)
        self.result_label.setText(NO_COPY_REPAIR_STOPPED if self.repair else NOTHING_CHANGED_TEXT[EXIT_NO_COPY])
        self._set_buttons(update=True, choices=not self.repair)
        self.home_requested.emit()

    def _on_update_clicked(self) -> None:
        if self.running:
            return
        self.update_button.setEnabled(False)
        self.update_requested.emit()
