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
  with success.
- The end state comes only from the helper's exit code: 0 → done, 20 →
  installed, reboot needed (Reboot now / Later), 126/127 → password prompt
  cancelled, anything else → didn't finish. "Success" is never shown otherwise.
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
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.backend import Progress
from nvidia_guardian.constants import (
    CHECKING_TEXT,
    EXIT_NO_COPY,
    EXIT_REBOOT_REQUIRED,
    EXIT_UNDONE,
    EXIT_UPDATES_FIRST,
    HELD_WARNING_DAYS,
    NO_COPY_ANYWAY,
    NO_COPY_NOT_NOW,
    NO_COPY_QUESTION,
    NOTHING_CHANGED_TEXT,
    OPEN_DISCOVER,
    PKEXEC_CANCELLED_EXITS,
    RELEASES_API,
    SNOOZE_CHOICES_DAYS,
    SUCCESS_EXITS,
    retry_label,
    update_failed_text,
)
from nvidia_guardian.models import AvailableInfo, StatusInfo
from nvidia_guardian.snapshot import (
    HELD_SECURITY_TEXT,
    driver_changes,
    includes_system_update,
)
from nvidia_guardian.ui.main_window import PAGE_UPDATE, bold_font, title_font
from nvidia_guardian.ui.notifications import snooze_label
from nvidia_guardian.ui.progress import (  # noqa: F401  (re-exported for callers)
    STEP_COMPLETED,
    STEP_FAILED,
    STEP_IN_PROGRESS,
    STEP_PENDING,
    ProgressPanel,
)
from nvidia_guardian.versions import is_known_version

log = logging.getLogger(__name__)


END_DONE = "done"
END_REBOOT = "reboot"
END_CANCELLED = "cancelled"
END_FAILED = "failed"

NO_UPDATE_TITLE = "No driver update available"
UNVERIFIED_TITLE = "New drivers can't be verified"
NOTES_LINK_TEXT = "View NVIDIA's release notes"
NOTES_UNAVAILABLE = "Release notes unavailable."
GITHUB_RELEASE_PAGE = "https://github.com/NVIDIA/open-gpu-kernel-modules/releases/tag/{version}"

WHAT_HAPPENS_DRIVER = (
    "NV Guardian downloads NVIDIA {driver}, signed by Universal Blue{extra}, and sets your "
    "computer to use it the next time it starts. You'll be asked for your password once, "
    "and a reboot is needed afterwards."
)
WHAT_HAPPENS_SYSTEM = (
    "NV Guardian installs a Linux system update together with a matching copy of your "
    "NVIDIA {driver} driver, signed by Universal Blue, and sets your computer to use it "
    "the next time it starts. You'll be asked for your password once, and a reboot is "
    "needed afterwards."
)
END_TEXT = {
    END_DONE: "Done. The update finished and no reboot is needed.",
    END_REBOOT: "The new driver is installed. Reboot to start using it; games may fail "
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
        self.checking = False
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

    def open(self, available: AvailableInfo, status: StatusInfo | None, gpu: str = "",
             default_snooze_days: int = 1, present: bool = True) -> None:
        if not self.running:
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
        self.has_update = False
        self.end_state = None
        self.header_label.setText(UNVERIFIED_TITLE if unverified else NO_UPDATE_TITLE)
        if details != self._check_details:  # leave an update's own output alone
            self._check_details = details
            self.output_view.setPlainText(details)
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
        self.header_label.setVisible(not self.checking or self.has_update)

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
        self._progress_box.reset()
        self._check_details = ""
        self.output_view.clear()
        self._progress_box.setVisible(True)
        self.result_label.setVisible(False)
        self._set_buttons(update=True)
        self.update_button.setEnabled(False)

    def on_progress(self, p: Progress) -> None:
        self._progress_box.on_progress(p)

    def append_output(self, line: str) -> None:
        if line:
            self.output_view.appendPlainText(line)

    def finish(self, code: int, left: list[str] = ()) -> None:
        """Show the end state for the helper's real exit code. ``left``: what a
        failed install couldn't put back."""
        self.running = False
        if code in SUCCESS_EXITS:
            self.end_state = END_REBOOT if code == EXIT_REBOOT_REQUIRED else END_DONE
            self._progress_box.finish(True)
        elif code in PKEXEC_CANCELLED_EXITS:
            self.end_state = END_CANCELLED
            self._progress_box.setVisible(False)
        else:
            self.end_state = END_FAILED
            self._progress_box.finish(False, undone=code == EXIT_UNDONE,
                                      stopped=code in (EXIT_UPDATES_FIRST, EXIT_NO_COPY))
            self.set_details_visible(code not in NOTHING_CHANGED_TEXT)
        self.result_label.setText(update_failed_text(code, list(left)) or END_TEXT[self.end_state])
        self.append_output(f"(finished with exit code {code})")  # details only
        self.result_label.setVisible(True)
        if self.end_state == END_REBOOT:
            self._set_buttons(reboot=True)
        elif self.end_state == END_DONE:
            self._set_buttons()
        elif code == EXIT_NO_COPY:
            self.result_label.setText(NO_COPY_QUESTION)
            self._set_buttons(no_copy=True)
            self.not_now_button.setFocus()
        else:
            # Retry is allowed after a cancel or failure, never after success.
            self._set_buttons(update=True, choices=True, discover=code == EXIT_UPDATES_FIRST)
            self.update_button.setText(retry_label(code) if self.end_state == END_FAILED else "Update now")
        log.info("update finished: exit %s -> %s", code, self.end_state)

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

    def _fill(self, av: AvailableInfo, st: StatusInfo | None, gpu: str, snooze_days: int) -> None:
        self.has_update = True
        cur_driver = (st.loaded_driver if st else None) or av.current_driver or "unknown"
        cur_kernel = (st.running_kernel if st else None) or av.current_kernel or "unknown"
        new_driver = av.available_driver or "unknown"
        new_kernel = av.available_kernel or "unknown"
        self.builds_label.setText(
            f"Current:  NVIDIA {cur_driver}  ·  Linux {cur_kernel}\n"
            f"Available:  NVIDIA {new_driver}  ·  Linux {new_kernel}"
            + (f"\nGraphics card:  {gpu}" if gpu else ""))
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
        self._update_box.setVisible(True)
        self.end_state = None
        self._progress_box.reset()
        self._progress_box.setVisible(False)
        self.result_label.setVisible(False)
        self.update_button.setText("Update now")
        self._set_buttons(update=True, choices=True)
        index = self.snooze_combo.findData(snooze_days)
        self.snooze_combo.setCurrentIndex(max(0, index))
        self._check_details = ""
        self.output_view.clear()
        self.set_details_visible(False)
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
        kind_label.setEnabled(False)  # theme's secondary text colour
        self.header_label = QLabel()
        self.header_label.setFont(title_font(self.header_label, 1.8))
        self.header_label.setWordWrap(True)
        self.builds_label = QLabel()
        self.builds_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        small = QFont(self.builds_label.font())
        small.setPointSizeF(small.pointSizeF() * 0.9)
        self.builds_label.setFont(small)
        secondary = self.builds_label.palette()
        secondary.setColor(QPalette.ColorRole.WindowText,
                           secondary.color(QPalette.ColorRole.PlaceholderText))
        self.builds_label.setPalette(secondary)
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
        what_title = QLabel("What happens")
        what_title.setFont(bold_font(what_title))
        self.what_label = QLabel()
        self.what_label.setWordWrap(True)
        self.notes_label = QLabel(NOTES_UNAVAILABLE)
        self.notes_label.setOpenExternalLinks(True)
        for w in (self.held_label, self.flatpak_label, what_title, self.what_label,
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
        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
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
        self.reboot_button = QPushButton("Reboot now")
        self.update_button = QPushButton("Update now")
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

        for w in (kind_label, self.header_label, self._checking_box, self.builds_label, self.subtitle_label,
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
        self.result_label.setText(NOTHING_CHANGED_TEXT[EXIT_NO_COPY])
        self._set_buttons(update=True, choices=True)
        self.home_requested.emit()

    def _on_update_clicked(self) -> None:
        if self.running:
            return
        self.update_button.setEnabled(False)
        self.update_requested.emit()
