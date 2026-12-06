"""Update window (moved from ``QtUpdateWindow`` in the archived ``dev/visual_test.py``).

Kept: header with current/available versions, notes page → Next → progress
page, coloured step list, output pane, centred progress bar.

Removed (not part of the Universal Blue plan, or fake):
- Blocking release-notes scraping of download.nvidia.com / nvidia.com on the
  GUI thread (Phase 2 fetches notes asynchronously).
- The ``.run`` download + SHA256 subprocess and the timer-driven fake steps,
  including "Removing akmod-nvidia packages".
- "All update steps completed successfully" without anything having run.

Steps, progress and output are now set from outside (Phase 2 feeds them from
the helper's ``@@PROGRESS`` lines). Until then, the Update button is disabled.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.constants import UPDATE_WINDOW_SIZE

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

DRIVERS_PAGE_URL = "https://www.nvidia.com/en-us/drivers/unix/"
UPDATE_NOT_AVAILABLE_TEXT = "Installing updates from NVIDIA Guardian is not available yet."


class UpdateWindow(QObject):
    update_requested = Signal(str)  # latest version

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._parent = parent
        self.window: QMainWindow | None = None
        self._steps: dict[str, str] = {}
        self._latest_version = ""
        self.update_enabled = False

        self.header_details: QLabel | None = None
        self.header_versions: QLabel | None = None
        self.notes_view: QTextEdit | None = None
        self.update_button: QPushButton | None = None
        self.update_note: QLabel | None = None
        self._next_button: QPushButton | None = None
        self._notes_container: QWidget | None = None
        self._progress_page: QWidget | None = None
        self._step_list: QListWidget | None = None
        self._output_view: QTextEdit | None = None
        self._progress_bar: QProgressBar | None = None

    # ---- public API -------------------------------------------------------

    def open(self, gpu_model: str, installed_version: str, latest_version: str) -> None:
        if self.window is None:
            self._build()
        assert self.window is not None
        self._latest_version = latest_version
        self.header_details.setText(f"A new driver is available for your {gpu_model}.")
        self.header_versions.setText(f"Current: {installed_version}\nAvailable: {latest_version}")
        self._show_notes_page()
        self.window.resize(*UPDATE_WINDOW_SIZE)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        log.info("update window opened (%dx%d): %s -> %s", *UPDATE_WINDOW_SIZE,
                 installed_version, latest_version)

    def set_update_enabled(self, enabled: bool) -> None:
        self.update_enabled = enabled
        if self.update_button is not None:
            self.update_button.setEnabled(enabled)
        if self.update_note is not None:
            self.update_note.setVisible(not enabled)

    def set_steps(self, names: list[str]) -> None:
        self._steps = {name: STEP_PENDING for name in names}
        self._refresh_steps()

    def set_step_status(self, name: str, status: str) -> None:
        if name not in self._steps or status not in _DOT_STYLE:
            raise ValueError(f"unknown step or status: {name!r} {status!r}")
        self._steps[name] = status
        self._refresh_steps()

    def step_statuses(self) -> dict[str, str]:
        return dict(self._steps)

    def set_progress(self, step: int, total: int) -> None:
        if self._progress_bar is None or total <= 0:
            return
        self._progress_bar.setValue(max(0, min(100, int(step * 100 / total))))

    def progress_value(self) -> int:
        return self._progress_bar.value() if self._progress_bar is not None else 0

    def append_output(self, line: str) -> None:
        if line and self._output_view is not None:
            self._output_view.append(line)

    # ---- construction -------------------------------------------------------

    def _build(self) -> None:
        self.window = QMainWindow(self._parent)
        self.window.setWindowTitle("NVIDIA driver update")
        root = QWidget()
        layout = QVBoxLayout(root)

        title = QLabel("NVIDIA driver update")
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.header_details = QLabel()
        self.header_versions = QLabel()

        # Page 1: release notes.
        self._notes_container = QWidget()
        notes_layout = QVBoxLayout(self._notes_container)
        notes_layout.setContentsMargins(0, 0, 0, 0)
        notes_layout.addWidget(QLabel("Release notes:"))
        link = QLabel(f'<a href="{DRIVERS_PAGE_URL}">Official NVIDIA driver page →</a>')
        link.setOpenExternalLinks(True)
        notes_layout.addWidget(link)
        self.notes_view = QTextEdit()
        self.notes_view.setReadOnly(True)
        self.notes_view.setMinimumHeight(280)
        self.notes_view.setPlainText("Release notes unavailable.")
        notes_layout.addWidget(self.notes_view)

        # Page 2: progress.
        self._progress_page = QWidget()
        progress_layout = QVBoxLayout(self._progress_page)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        steps_title = QLabel("Update progress:")
        steps_title.setStyleSheet("font-weight: bold;")
        progress_layout.addWidget(steps_title)
        self._step_list = QListWidget()
        self._step_list.setStyleSheet("background-color: transparent; border: none;")
        progress_layout.addWidget(self._step_list)

        output_title = QLabel("Command output:")
        output_title.setStyleSheet("font-weight: bold;")
        progress_layout.addWidget(output_title)
        self._output_view = QTextEdit()
        self._output_view.setReadOnly(True)
        self._output_view.setMinimumHeight(110)
        self._output_view.setStyleSheet(
            "background-color: #111; color: #d7ffd7; border: 1px solid #444;"
        )
        progress_layout.addWidget(self._output_view)

        bar_row = QHBoxLayout()
        bar_row.addStretch()
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setFormat("%p%")
        self._progress_bar.setFixedWidth(500)
        bar_row.addWidget(self._progress_bar)
        bar_row.addStretch()
        progress_layout.addLayout(bar_row)
        self._progress_page.setVisible(False)

        # Buttons.
        buttons = QHBoxLayout()
        self.update_note = QLabel(UPDATE_NOT_AVAILABLE_TEXT)
        buttons.addWidget(self.update_note)
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        self._next_button = QPushButton("Next")
        self.update_button = QPushButton("Update")
        self.update_button.setVisible(False)
        for button in (cancel, self._next_button, self.update_button):
            buttons.addWidget(button)

        cancel.clicked.connect(self.window.close)
        self._next_button.clicked.connect(self._show_progress_page)
        self.update_button.clicked.connect(self._on_update_clicked)

        for widget in (title, self.header_details, self.header_versions,
                       self._notes_container, self._progress_page):
            layout.addWidget(widget)
        layout.addStretch()
        layout.addLayout(buttons)
        self.window.setCentralWidget(root)
        self.set_update_enabled(self.update_enabled)
        self._refresh_steps()

    def _show_notes_page(self) -> None:
        self._notes_container.setVisible(True)
        self._progress_page.setVisible(False)
        self._next_button.setVisible(True)
        self.update_button.setVisible(False)

    def _show_progress_page(self) -> None:
        self._notes_container.setVisible(False)
        self._progress_page.setVisible(True)
        self._next_button.setVisible(False)
        self.update_button.setVisible(True)

    def _on_update_clicked(self) -> None:
        if not self.update_enabled:
            return
        self.update_button.setEnabled(False)
        self.update_requested.emit(self._latest_version)

    def _refresh_steps(self) -> None:
        if self._step_list is None:
            return
        self._step_list.clear()
        for name, status in self._steps.items():
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(40, 2, 0, 2)
            dot = QLabel("●")
            dot.setFixedWidth(20)
            dot.setStyleSheet(_DOT_STYLE[status])
            row_layout.addWidget(dot)
            row_layout.addWidget(QLabel(name))  # theme text colour, not hard-coded white
            row_layout.addStretch()
            item = QListWidgetItem()
            item.setSizeHint(row.sizeHint())
            self._step_list.addItem(item)
            self._step_list.setItemWidget(item, row)
