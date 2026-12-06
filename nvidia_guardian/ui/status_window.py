"""Main window opened from the tray ("Open NV Guardian").

Replaces the archived debug panel (``VisualTestWindow``). Shows only real
facts: GPU detection (worker thread) plus the latest backend ``Snapshot``
(``signed-nvidia status/check --json`` and ``available.json``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.constants import APP_NAME
from nvidia_guardian.driver_info import detect
from nvidia_guardian.models import DriverVersionInfo
from nvidia_guardian.snapshot import (
    CHECK_FAILED,
    NO_STATUS,
    Snapshot,
    TrayState,
    friendly_time,
    update_summary,
)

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


def _signer(signer: str | None) -> str:
    if not signer:
        return "unknown"
    return "Universal Blue" if "ublue" in signer.lower() else signer


def _v(value, missing: str = "unknown") -> str:
    if value is None:
        return missing
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


class StatusWindow(QMainWindow):
    detected = Signal(object)  # DriverVersionInfo | None
    check_requested = Signal()
    refresh_requested = Signal()
    readiness_requested = Signal()

    def __init__(self, detect_fn: Callable[[], DriverVersionInfo] = detect, label: str = "") -> None:
        super().__init__()
        self._detect_fn = detect_fn
        self.last_info: DriverVersionInfo | None = None
        self.setWindowTitle(f"{APP_NAME} [{label}]" if label else APP_NAME)
        self.resize(560, 300)

        root = QWidget()
        layout = QVBoxLayout(root)
        title = QLabel(APP_NAME + (f"  [{label}]" if label else ""))
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        self.state_label = QLabel("Reading status…")
        self.state_label.setWordWrap(True)
        self.state_label.setStyleSheet("font-weight: bold;")
        self.gpu_label = QLabel("GPU: detecting…")
        self.driver_label = QLabel("Loaded driver: detecting…")
        self.details_label = QLabel("")
        self.details_label.setWordWrap(True)
        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.toggled.connect(self.set_details_visible)
        self.updates_label = QLabel("Update check: waiting for data…")
        self.updates_label.setWordWrap(True)

        buttons = QHBoxLayout()
        self.refresh_button = QPushButton("Refresh")
        self.check_button = QPushButton("Check for updates now")
        self.readiness_button = QPushButton("Game compatibility check…")
        for b in (self.refresh_button, self.check_button, self.readiness_button):
            buttons.addWidget(b)
        buttons.addStretch()
        self.refresh_button.clicked.connect(self.refresh)
        self.check_button.clicked.connect(self.check_requested.emit)
        self.readiness_button.clicked.connect(self.readiness_requested.emit)

        for w in (title, self.state_label, self.gpu_label, self.driver_label, self.updates_label):
            layout.addWidget(w)
        layout.addStretch()
        layout.addLayout(buttons)
        layout.addWidget(self.details_button)
        layout.addWidget(self.details_label)
        self.setCentralWidget(root)
        self.set_details_visible(False)

        self._signals = _DetectSignals(self)
        self._signals.done.connect(self._on_detected)

    def refresh(self) -> None:
        self.refresh_button.setEnabled(False)
        QThreadPool.globalInstance().start(_DetectJob(self._detect_fn, self._signals))
        self.refresh_requested.emit()

    def set_details_visible(self, visible: bool) -> None:
        self.details_label.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def set_busy(self, busy: bool) -> None:
        self.check_button.setEnabled(not busy)

    def show_snapshot(self, snap: Snapshot, state: TrayState) -> None:
        self.state_label.setText("\n".join([state.title, *state.details]))
        st = snap.status
        if st is None:
            self.details_label.setText(NO_STATUS)
        else:
            daily = "on" if st.check_timer == "enabled" else "off"
            self.details_label.setText(
                f"Linux kernel: {_v(st.running_kernel)}\n"
                f"Driver signed by: {_signer(st.module_signer)}\n"
                f"Secure Boot: {_v(st.secure_boot)} · Universal Blue security key installed: "
                f"{_v(st.ublue_key_enrolled)} · Daily update check: {daily}"
            )
        av = snap.available
        if av is None:
            self.updates_label.setText("Guardian hasn't checked for driver updates yet.")
        else:
            line = f"Last update check: {friendly_time(av.checked_at)}"
            if av.error:
                line += f"\n{CHECK_FAILED}"
                if av.last_success_at:
                    line += f" (last successful check: {friendly_time(av.last_success_at)})"
            if av.has_update:
                line += f"\n{update_summary(av)}"
            elif av.update_available is False:
                line += "\nNo newer driver than the installed one."
            self.updates_label.setText(line)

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
