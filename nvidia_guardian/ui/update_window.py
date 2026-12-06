"""Update window (moved from ``QtUpdateWindow`` in the archived ``dev/visual_test.py``).

Kept from the archive: header with versions, release-notes area, coloured
step list, output pane, centred progress bar, 900×640.

Everything shown comes from real data:
- Versions come from ``available.json`` / ``status --json``.
- Steps and the progress bar come only from the helper's ``@@PROGRESS``
  lines; a step turns green when the next one starts or the helper exits
  with success.
- The end state comes only from the helper's exit code: 0 → done, 20 →
  installed, reboot needed (Reboot now / Later), 126/127 → authorization
  cancelled, anything else → failed. "Success" is never shown otherwise.
- Release notes are fetched asynchronously (QNetworkAccessManager); on any
  failure the window says "Release notes unavailable."
"""

from __future__ import annotations

import json
import logging

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QTextEdit,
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
    UPDATE_WINDOW_SIZE,
)
from nvidia_guardian.models import AvailableInfo, StatusInfo
from nvidia_guardian.snapshot import HELD_SECURITY_TEXT

log = logging.getLogger(__name__)

STEP_PENDING = "pending"
STEP_IN_PROGRESS = "in_progress"
STEP_COMPLETED = "completed"
STEP_FAILED = "failed"

_DOT_STYLE = {
    STEP_PENDING: "color: gray; font-size: 14px;",
    STEP_IN_PROGRESS: "color: #e0b000; font-size: 14px; font-weight: bold;",
    STEP_COMPLETED: "color: green; font-size: 14px; font-weight: bold;",
    STEP_FAILED: "color: red; font-size: 14px; font-weight: bold;",
}

END_DONE = "done"
END_REBOOT = "reboot"
END_CANCELLED = "cancelled"
END_FAILED = "failed"

NOTES_UNAVAILABLE = "Release notes unavailable."
NOTES_LOADING = "Loading release notes…"
WHAT_HAPPENS = (
    "What will happen: Guardian downloads NVIDIA {driver}, signed by Universal Blue, "
    "installs it together with Linux kernel {kernel}, and sets that kernel to start "
    "next time. A reboot will be needed afterwards. You'll be asked for your password once."
)
END_TEXT = {
    END_DONE: "Done. The update finished and no reboot is needed.",
    END_REBOOT: "The new driver is installed. Reboot to start using it; games may fail "
                "to start until you do.",
    END_CANCELLED: "The password prompt was cancelled, so nothing was changed.",
    END_FAILED: "The update didn't finish. See the details below.",
}


def parse_release_notes(data: bytes | None) -> tuple[str, str] | None:
    """GitHub release JSON → (link, link text). None if unusable.

    NVIDIA's release body is just a link to its driver details page; use that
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
        return body, "NVIDIA release notes for this driver"
    url = d.get("html_url")
    if isinstance(url, str) and url.startswith("https://github.com/"):
        return url, "Release page on GitHub"
    return None


class ReleaseNotesFetcher(QObject):
    """Fetches the notes link for a driver version without blocking."""

    finished = Signal(str, object)  # version, (link, text) | None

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
        if not ok:
            log.info("release notes for %s unavailable: %s", version, reply.errorString())
        # Not deleteLater: PySide can crash on it (see processes.ActionRunner._done).
        if self._last_reply is not None and self._last_reply is not reply:
            self._last_reply.setParent(None)
        self._last_reply = reply
        self.finished.emit(version, parse_release_notes(data))


class UpdateWindow(QObject):
    update_requested = Signal()
    reboot_requested = Signal()

    def __init__(self, parent: QWidget | None = None, fetcher: ReleaseNotesFetcher | None = None,
                 label: str = "") -> None:
        super().__init__(parent)
        self._parent = parent
        self._label = label
        self.window: QMainWindow | None = None
        self._fetcher = fetcher if fetcher is not None else ReleaseNotesFetcher(self)
        self._fetcher.finished.connect(self._on_notes)
        self._steps: dict[str, str] = {}
        self._version = ""
        self.running = False
        self.end_state: str | None = None

        self.header_versions: QLabel | None = None
        self.what_label: QLabel | None = None
        self.held_label: QLabel | None = None
        self.notes_label: QLabel | None = None
        self.result_label: QLabel | None = None
        self.update_button: QPushButton | None = None
        self.close_button: QPushButton | None = None
        self.reboot_button: QPushButton | None = None
        self.later_button: QPushButton | None = None
        self.details_button: QToolButton | None = None
        self._progress_page: QWidget | None = None
        self._step_list: QListWidget | None = None
        self.output_view: QTextEdit | None = None
        self._progress_bar: QProgressBar | None = None

    # ---- public API -------------------------------------------------------

    def is_visible(self) -> bool:
        return self.window is not None and self.window.isVisible()

    def open(self, available: AvailableInfo, status: StatusInfo | None, gpu: str = "") -> None:
        if self.window is None:
            self._build()
        if not self.running:
            self._fill(available, status, gpu)
        self.window.resize(*UPDATE_WINDOW_SIZE)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        log.info("update window opened: %s", self.header_versions.text().replace("\n", "; "))

    def notes_text(self) -> str:
        return self.notes_label.text() if self.notes_label is not None else ""

    def step_statuses(self) -> dict[str, str]:
        return dict(self._steps)

    def progress_value(self) -> int:
        return self._progress_bar.value() if self._progress_bar is not None else 0

    def output_text(self) -> str:
        return self.output_view.toPlainText() if self.output_view is not None else ""

    def begin_update(self) -> None:
        """The helper is starting; switch to the progress view."""
        if self.window is None:
            self._build()
        self.running = True
        self.end_state = None
        self._steps = {}
        self._refresh_steps()
        self._progress_bar.setValue(0)
        self.output_view.clear()
        self._progress_page.setVisible(True)
        self.result_label.setVisible(False)
        self.update_button.setEnabled(False)
        self.close_button.setEnabled(False)
        self.reboot_button.setVisible(False)
        self.later_button.setVisible(False)

    def on_progress(self, p: Progress) -> None:
        for name, status in self._steps.items():
            if status == STEP_IN_PROGRESS:
                self._steps[name] = STEP_COMPLETED
        self._steps[p.message] = STEP_IN_PROGRESS
        self._refresh_steps()
        if self._progress_bar is not None:
            self._progress_bar.setValue(p.percent_before)

    def append_output(self, line: str) -> None:
        if line and self.output_view is not None:
            self.output_view.append(line)

    def finish(self, code: int) -> None:
        """Show the end state for the helper's real exit code."""
        self.running = False
        if code in SUCCESS_EXITS:
            self.end_state = END_REBOOT if code == EXIT_REBOOT_REQUIRED else END_DONE
            self._set_running_steps(STEP_COMPLETED)
            self._progress_bar.setValue(100)
        elif code in PKEXEC_CANCELLED_EXITS:
            self.end_state = END_CANCELLED
        else:
            self.end_state = END_FAILED
            self._set_running_steps(STEP_FAILED)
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
        log.info("update finished: exit %s -> %s", code, self.end_state)

    def set_details_visible(self, visible: bool) -> None:
        if self.output_view is None:
            return
        self.output_view.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def details_visible(self) -> bool:
        return self.output_view is not None and not self.output_view.isHidden()

    # ---- internals ----------------------------------------------------------

    def _fill(self, av: AvailableInfo, st: StatusInfo | None, gpu: str) -> None:
        cur_driver = (st.loaded_driver if st else None) or av.current_driver or "unknown"
        cur_kernel = (st.running_kernel if st else None) or av.current_kernel or "unknown"
        self.header_versions.setText(
            f"Current:   NVIDIA {cur_driver}, kernel {cur_kernel}\n"
            f"Available: NVIDIA {av.available_driver}, kernel {av.available_kernel}"
            + (f"\nGPU: {gpu}" if gpu else ""))
        self.what_label.setText(WHAT_HAPPENS.format(kernel=av.available_kernel,
                                                    driver=av.available_driver))
        held = av.held_days is not None and av.held_days >= HELD_WARNING_DAYS
        self.held_label.setText(HELD_SECURITY_TEXT if held else "")
        self.held_label.setVisible(held)
        self.end_state = None
        self._steps = {}
        self._refresh_steps()
        self._progress_page.setVisible(False)
        self.result_label.setVisible(False)
        self.update_button.setVisible(True)
        self.update_button.setEnabled(True)
        self.close_button.setVisible(True)
        self.close_button.setEnabled(True)
        self.reboot_button.setVisible(False)
        self.later_button.setVisible(False)
        if av.available_driver and av.available_driver != self._version:
            self._version = av.available_driver
            self.notes_label.setText(NOTES_LOADING)
            self._fetcher.fetch(av.available_driver)

    def _on_notes(self, version: str, result) -> None:
        if self.notes_label is None or version != self._version:
            return
        if result is None:
            self.notes_label.setText(NOTES_UNAVAILABLE)
        else:
            link, text = result
            self.notes_label.setText(f'<a href="{link}">{text}</a>')

    def _set_running_steps(self, status: str) -> None:
        for name, s in self._steps.items():
            if s == STEP_IN_PROGRESS:
                self._steps[name] = status
        self._refresh_steps()

    def _build(self) -> None:
        self.window = QMainWindow(self._parent)
        title_text = "NVIDIA driver update" + (f" [{self._label}]" if self._label else "")
        self.window.setWindowTitle(f"{title_text} — {APP_NAME}")
        root = QWidget()
        layout = QVBoxLayout(root)

        title = QLabel(title_text)
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.header_versions = QLabel()
        self.header_versions.setStyleSheet("font-family: monospace;")
        self.what_label = QLabel()
        self.what_label.setWordWrap(True)
        self.held_label = QLabel()
        self.held_label.setWordWrap(True)
        self.held_label.setStyleSheet("font-weight: bold;")
        self.notes_label = QLabel(NOTES_UNAVAILABLE)
        self.notes_label.setOpenExternalLinks(True)

        # Progress view.
        self._progress_page = QWidget()
        pl = QVBoxLayout(self._progress_page)
        pl.setContentsMargins(0, 0, 0, 0)
        steps_title = QLabel("Update progress:")
        steps_title.setStyleSheet("font-weight: bold;")
        pl.addWidget(steps_title)
        self._step_list = QListWidget()
        self._step_list.setStyleSheet("background-color: transparent; border: none;")
        pl.addWidget(self._step_list)
        bar_row = QHBoxLayout()
        bar_row.addStretch()
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFormat("%p%")
        self._progress_bar.setFixedWidth(500)
        bar_row.addWidget(self._progress_bar)
        bar_row.addStretch()
        pl.addLayout(bar_row)
        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.toggled.connect(self.set_details_visible)
        pl.addWidget(self.details_button)
        self.output_view = QTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setMinimumHeight(140)
        self.output_view.setStyleSheet(
            "background-color: #111; color: #d7ffd7; border: 1px solid #444; font-family: monospace;")
        pl.addWidget(self.output_view)
        self._progress_page.setVisible(False)

        self.result_label = QLabel()
        self.result_label.setWordWrap(True)
        self.result_label.setStyleSheet("font-weight: bold;")
        self.result_label.setVisible(False)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.close_button = QPushButton("Close")
        self.later_button = QPushButton("Later")
        self.reboot_button = QPushButton("Reboot now")
        self.update_button = QPushButton("Update now")
        for b in (self.close_button, self.later_button, self.reboot_button, self.update_button):
            buttons.addWidget(b)
        self.close_button.clicked.connect(self.window.close)
        self.later_button.clicked.connect(self.window.close)
        self.reboot_button.clicked.connect(self.reboot_requested.emit)
        self.update_button.clicked.connect(self._on_update_clicked)

        for w in (title, self.header_versions, self.what_label, self.held_label,
                  self.notes_label, self._progress_page, self.result_label):
            layout.addWidget(w)
        layout.addStretch()
        layout.addLayout(buttons)
        self.window.setCentralWidget(root)
        self.set_details_visible(False)

    def _on_update_clicked(self) -> None:
        if self.running:
            return
        self.update_button.setEnabled(False)
        self.update_requested.emit()

    def _refresh_steps(self) -> None:
        if self._step_list is None:
            return
        self._step_list.clear()
        for name, status in self._steps.items():
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(40, 2, 0, 2)
            dot = QLabel("●")
            dot.setFixedWidth(20)
            dot.setStyleSheet(_DOT_STYLE[status])
            rl.addWidget(dot)
            rl.addWidget(QLabel(name))
            rl.addStretch()
            item = QListWidgetItem()
            item.setSizeHint(row.sizeHint())
            self._step_list.addItem(item)
            self._step_list.setItemWidget(item, row)
