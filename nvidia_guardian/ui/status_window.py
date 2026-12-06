"""Main window opened from the tray ("Open NVIDIA Guardian").

Replaces the archived debug panel (``VisualTestWindow``). Shows only detected
facts. Detection runs on a worker thread so the window never freezes.
Phase 2 adds driver source, signer, kernel and update status from
``signed-nvidia status --json``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import QLabel, QMainWindow, QPushButton, QVBoxLayout, QWidget

from nvidia_guardian.constants import APP_NAME
from nvidia_guardian.driver_info import detect
from nvidia_guardian.models import DriverVersionInfo

log = logging.getLogger(__name__)


class _DetectSignals(QObject):
    done = Signal(object)


class _DetectJob(QRunnable):
    def __init__(self, detect_fn: Callable[[], DriverVersionInfo], signals: _DetectSignals) -> None:
        super().__init__()
        self._detect_fn = detect_fn
        self._signals = signals

    def run(self) -> None:
        try:
            info = self._detect_fn()
        except Exception:  # noqa: BLE001 - report, never crash the worker
            log.exception("driver detection failed")
            info = None
        self._signals.done.emit(info)


class StatusWindow(QMainWindow):
    detected = Signal(object)  # DriverVersionInfo | None

    def __init__(self, detect_fn: Callable[[], DriverVersionInfo] = detect) -> None:
        super().__init__()
        self._detect_fn = detect_fn
        self.last_info: DriverVersionInfo | None = None
        self.setWindowTitle(APP_NAME)
        self.resize(520, 220)

        root = QWidget()
        layout = QVBoxLayout(root)
        title = QLabel(APP_NAME)
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.gpu_label = QLabel("GPU: detecting…")
        self.driver_label = QLabel("Loaded driver: detecting…")
        self.updates_label = QLabel("Update checks: not connected yet.")
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        for widget in (title, self.gpu_label, self.driver_label, self.updates_label):
            layout.addWidget(widget)
        layout.addStretch()
        layout.addWidget(self.refresh_button)
        self.setCentralWidget(root)

        self._signals = _DetectSignals(self)
        self._signals.done.connect(self._on_detected)

    def refresh(self) -> None:
        self.refresh_button.setEnabled(False)
        QThreadPool.globalInstance().start(_DetectJob(self._detect_fn, self._signals))

    def _on_detected(self, info: DriverVersionInfo | None) -> None:
        self.refresh_button.setEnabled(True)
        self.last_info = info
        if info is None:
            self.gpu_label.setText("GPU: detection failed (see log)")
            self.driver_label.setText("Loaded driver: unknown")
        else:
            self.gpu_label.setText(f"GPU: {info.gpu_model}")
            self.driver_label.setText(f"Loaded driver: {info.installed_version}")
        self.detected.emit(info)
