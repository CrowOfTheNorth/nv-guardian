"""Update window (moved from ``QtUpdateWindow`` in the archived ``dev/visual_test.py``).

Looks like an ordinary dialog, sized to its content: a "620.85.02 → 625.12.04"
header with the exact driver and kernel builds right under it (always
visible; CrowOfTheNorth wants them here, unlike the popup and tray, which use plain
words), a short "What happens" paragraph, a release-notes link and the
buttons. The helper's log is under "Show details".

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
    QDialog,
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
    APP_NAME,
    EXIT_REBOOT_REQUIRED,
    HELD_WARNING_DAYS,
    PKEXEC_CANCELLED_EXITS,
    RELEASES_API,
    SUCCESS_EXITS,
)
from nvidia_guardian.models import AvailableInfo, StatusInfo
from nvidia_guardian.snapshot import (
    HELD_SECURITY_TEXT,
    driver_changes,
    includes_system_update,
)
from nvidia_guardian.versions import is_known_version

log = logging.getLogger(__name__)

STEP_PENDING = "pending"
STEP_IN_PROGRESS = "in_progress"
STEP_COMPLETED = "completed"
STEP_FAILED = "failed"
_DOT_COLOUR = {
    STEP_PENDING: "gray",
    STEP_IN_PROGRESS: "#e0a000",
    STEP_COMPLETED: "#2e9d44",
    STEP_FAILED: "#d62d20",
}

END_DONE = "done"
END_REBOOT = "reboot"
END_CANCELLED = "cancelled"
END_FAILED = "failed"

NOTES_LINK_TEXT = "View NVIDIA's release notes"
NOTES_UNAVAILABLE = "Release notes unavailable."
GITHUB_RELEASE_PAGE = "https://github.com/NVIDIA/open-gpu-kernel-modules/releases/tag/{version}"

WHAT_HAPPENS_DRIVER = (
    "Guardian downloads NVIDIA {driver}, signed by Universal Blue{extra}, and sets your "
    "computer to use it the next time it starts. You'll be asked for your password once, "
    "and a reboot is needed afterwards."
)
WHAT_HAPPENS_SYSTEM = (
    "Guardian installs a Linux system update together with a matching copy of your "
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
        request.setRawHeader(b"User-Agent", b"nvidia-guardian")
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


class UpdateWindow(QObject):
    update_requested = Signal()
    reboot_requested = Signal()

    def __init__(self, parent: QWidget | None = None, fetcher: ReleaseNotesFetcher | None = None,
                 label: str = "") -> None:
        super().__init__(parent)
        self._parent = parent
        self._label = label
        self.window: QDialog | None = None
        self._fetcher = fetcher if fetcher is not None else ReleaseNotesFetcher(self)
        self._fetcher.finished.connect(self._on_notes)
        self._steps: dict[str, str] = {}
        self._version = ""
        self.running = False
        self.end_state: str | None = None

        self.header_label: QLabel | None = None
        self.builds_label: QLabel | None = None
        self.subtitle_label: QLabel | None = None
        self.what_label: QLabel | None = None
        self.held_label: QLabel | None = None
        self.notes_label: QLabel | None = None
        self.step_label: QLabel | None = None
        self.result_label: QLabel | None = None
        self.update_button: QPushButton | None = None
        self.close_button: QPushButton | None = None
        self.reboot_button: QPushButton | None = None
        self.later_button: QPushButton | None = None
        self.details_button: QToolButton | None = None
        self._progress_box: QWidget | None = None
        self._steps_box: QVBoxLayout | None = None
        self._details_box: QWidget | None = None
        self.output_view: QPlainTextEdit | None = None
        self._progress_bar: QProgressBar | None = None

    # ---- public API -------------------------------------------------------

    def is_visible(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, available: AvailableInfo, status: StatusInfo | None, gpu: str = "") -> None:
        if self.window is None:
            self._build()
        if not self.running:
            self._fill(available, status, gpu)
        self.window.show()
        self._fit()
        self.window.raise_()
        self.window.activateWindow()
        log.info("update window opened: %s", self.header_label.text())

    def notes_text(self) -> str:
        return self.notes_label.text() if self.notes_label is not None else ""

    def step_statuses(self) -> dict[str, str]:
        return dict(self._steps)

    def progress_value(self) -> int:
        return self._progress_bar.value() if self._progress_bar is not None else 0

    def output_text(self) -> str:
        return self.output_view.toPlainText() if self.output_view is not None else ""

    def begin_update(self) -> None:
        """The helper is starting; show the progress area."""
        if self.window is None:
            self._build()
        self.running = True
        self.end_state = None
        self._steps = {}
        self._refresh_steps()
        self._progress_bar.setValue(0)
        self.step_label.setText("Starting…")
        self.output_view.clear()
        self._progress_box.setVisible(True)
        self.result_label.setVisible(False)
        self.update_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.reboot_button.setVisible(False)
        self.later_button.setVisible(False)
        self._fit()

    def on_progress(self, p: Progress) -> None:
        for name, status in self._steps.items():
            if status == STEP_IN_PROGRESS:
                self._steps[name] = STEP_COMPLETED
        self._steps[p.message] = STEP_IN_PROGRESS
        self._refresh_steps()
        if self._progress_bar is not None:
            self._progress_bar.setValue(p.percent_before)
            self.step_label.setText(f"Step {p.step} of {p.total}: {p.message}")
        self._fit()

    def append_output(self, line: str) -> None:
        if line and self.output_view is not None:
            self.output_view.appendPlainText(line)

    def finish(self, code: int) -> None:
        """Show the end state for the helper's real exit code."""
        self.running = False
        if code in SUCCESS_EXITS:
            self.end_state = END_REBOOT if code == EXIT_REBOOT_REQUIRED else END_DONE
            self._set_running_steps(STEP_COMPLETED)
            self._progress_bar.setValue(100)
            self.step_label.setText("All steps finished.")
        elif code in PKEXEC_CANCELLED_EXITS:
            self.end_state = END_CANCELLED
            self._progress_box.setVisible(False)
        else:
            self.end_state = END_FAILED
            self._set_running_steps(STEP_FAILED)
            self.step_label.setText("Stopped.")
            self.set_details_visible(True)
        self.result_label.setText(END_TEXT[self.end_state])
        self.append_output(f"(finished with exit code {code})")  # details only
        self.result_label.setVisible(True)
        self.close_button.setEnabled(True)
        rebooting = self.end_state == END_REBOOT
        self.reboot_button.setVisible(rebooting)
        self.later_button.setVisible(rebooting)
        self.close_button.setVisible(not rebooting)
        # Retry is allowed after a cancel or failure, never after success.
        self.update_button.setEnabled(self.end_state in (END_CANCELLED, END_FAILED))
        self.update_button.setVisible(not rebooting and self.end_state != END_DONE)
        self.update_button.setText("Try again" if self.end_state == END_FAILED else "Update now")
        self._fit()
        log.info("update finished: exit %s -> %s", code, self.end_state)

    def set_details_visible(self, visible: bool) -> None:
        if self._details_box is None:
            return
        self._details_box.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")
        self._fit()

    def details_visible(self) -> bool:
        return self._details_box is not None and not self._details_box.isHidden()

    # ---- internals ----------------------------------------------------------

    def _fit(self) -> None:
        if self.window is not None:
            self.window.adjustSize()

    def _fill(self, av: AvailableInfo, st: StatusInfo | None, gpu: str) -> None:
        cur_driver = (st.loaded_driver if st else None) or av.current_driver or "unknown"
        cur_kernel = (st.running_kernel if st else None) or av.current_kernel or "unknown"
        new_driver = av.available_driver or "unknown"
        new_kernel = av.available_kernel or "unknown"
        self.builds_label.setText(
            f"Current:  NVIDIA {cur_driver}  ·  Linux {cur_kernel}\n"
            f"Available:  NVIDIA {new_driver}  ·  Linux {new_kernel}"
            + (f"\nGraphics card:  {gpu}" if gpu else ""))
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
        self.end_state = None
        self._steps = {}
        self._refresh_steps()
        self._progress_box.setVisible(False)
        self.result_label.setVisible(False)
        self.update_button.setText("Update now")
        self.update_button.setVisible(True)
        self.update_button.setEnabled(True)
        self.close_button.setVisible(True)
        self.close_button.setEnabled(True)
        self.reboot_button.setVisible(False)
        self.later_button.setVisible(False)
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
        if self.notes_label is None or version != self._version:
            return
        self._set_notes_link(link)

    def _set_running_steps(self, status: str) -> None:
        for name, s in self._steps.items():
            if s == STEP_IN_PROGRESS:
                self._steps[name] = status
        self._refresh_steps()

    def _build(self) -> None:
        self.window = QDialog(self._parent)
        self.window.setModal(False)
        kind = "NVIDIA driver update" + (f" [{self._label}]" if self._label else "")
        self.window.setWindowTitle(f"{kind} — {APP_NAME}")
        self.window.setMinimumWidth(480)
        layout = QVBoxLayout(self.window)
        layout.setSpacing(10)

        kind_label = QLabel(kind)
        kind_label.setEnabled(False)  # theme's secondary text colour
        self.header_label = QLabel()
        font = QFont(self.header_label.font())
        font.setPointSizeF(font.pointSizeF() * 1.8)
        font.setBold(True)
        self.header_label.setFont(font)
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
        self.held_label = QLabel()
        self.held_label.setWordWrap(True)
        bold = QFont(self.held_label.font())
        bold.setBold(True)
        self.held_label.setFont(bold)
        what_title = QLabel("What happens")
        what_title.setFont(bold)
        self.what_label = QLabel()
        self.what_label.setWordWrap(True)
        self.notes_label = QLabel(NOTES_UNAVAILABLE)
        self.notes_label.setOpenExternalLinks(True)

        # Progress (hidden until the update runs).
        self._progress_box = QWidget()
        pl = QVBoxLayout(self._progress_box)
        pl.setContentsMargins(0, 4, 0, 0)
        self.step_label = QLabel()
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        steps_widget = QWidget()
        self._steps_box = QVBoxLayout(steps_widget)
        self._steps_box.setContentsMargins(0, 0, 0, 0)
        self._steps_box.setSpacing(2)
        for w in (self.step_label, self._progress_bar, steps_widget):
            pl.addWidget(w)
        self._progress_box.setVisible(False)

        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.result_label.setFont(bold)
        self.result_label.setVisible(False)

        # Details: full versions and the log.
        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.toggled.connect(self.set_details_visible)
        self._details_box = QWidget()
        dl = QVBoxLayout(self._details_box)
        dl.setContentsMargins(0, 0, 0, 0)
        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setMinimumHeight(140)
        dl.addWidget(self.output_view)

        buttons = QHBoxLayout()
        buttons.addWidget(self.details_button)
        buttons.addStretch()
        self.close_button = QPushButton("Close")
        self.later_button = QPushButton("Later")
        self.reboot_button = QPushButton("Reboot now")
        self.update_button = QPushButton("Update now")
        self.update_button.setDefault(True)
        for b in (self.close_button, self.later_button, self.reboot_button, self.update_button):
            buttons.addWidget(b)
        self.close_button.clicked.connect(self.window.close)
        self.later_button.clicked.connect(self.window.close)
        self.reboot_button.clicked.connect(self.reboot_requested.emit)
        self.update_button.clicked.connect(self._on_update_clicked)

        for w in (kind_label, self.header_label, self.builds_label, self.subtitle_label, self.held_label,
                  what_title, self.what_label, self.notes_label, self._progress_box,
                  self.result_label):
            layout.addWidget(w)
        layout.addLayout(buttons)
        layout.addWidget(self._details_box)
        self.set_details_visible(False)

    def _on_update_clicked(self) -> None:
        if self.running:
            return
        self.update_button.setEnabled(False)
        self.update_requested.emit()

    def _refresh_steps(self) -> None:
        if self._steps_box is None:
            return
        while self._steps_box.count():
            item = self._steps_box.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        for name, status in self._steps.items():
            row = QLabel(f'<span style="color:{_DOT_COLOUR[status]}">●</span>&nbsp; {name}')
            self._steps_box.addWidget(row)
