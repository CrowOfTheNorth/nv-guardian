# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Home page of the main window: a one-line summary, driver status, update
card, last check.

Replaces the archived debug panel (``VisualTestWindow``). Shows only real
facts: GPU detection (worker thread) plus the latest backend ``Snapshot``
(``nv-guardian-cli status/check --json`` and ``available.json``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.constants import HELD_WARNING_DAYS
from nv_guardian.driver_info import detect
from nv_guardian.models import DriverVersionInfo, StatusInfo
from nv_guardian.snapshot import (
    CANT_VERIFY,
    CHECK_FAILED,
    NO_STATUS,
    Snapshot,
    TrayState,
    HELD_SECURITY_TEXT,
    SYSTEM_UPDATE_TEXT,
    TRAY_OK,
    TRAY_UPDATE,
    TRAY_WARNING,
    driver_changes,
    home_fix_label,
    home_status_line,
    is_test_computer,
    needs_repair,
    repair_label,
    signed_driver_installed,
    friendly_time,
    includes_system_update,
    update_headline,
)
from nv_guardian.ui.main_window import bold_font, card, page_title, title_font
from nv_guardian.ui.resources import status_colour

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


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _v(value, missing: str = "unknown") -> str:
    if value is None:
        return missing
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


BASIC_DRIVER_NAME = "nouveau (Fedora's basic driver)"
_MARK_STATUS = {"✔": "pass", "⚠": "warn", "✘": "fail"}


class HomePage(QWidget):
    detected = Signal(object)  # DriverVersionInfo | None
    check_requested = Signal()  # "Check for updates": ask the backend for a new check
    readiness_requested = Signal()
    update_requested = Signal()
    recovery_seen = Signal()
    repair_requested = Signal()
    setup_requested = Signal()

    def __init__(self, detect_fn: Callable[[], DriverVersionInfo] = detect,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._detect_fn = detect_fn
        self.last_info: DriverVersionInfo | None = None
        self._detected = False
        self._status: StatusInfo | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(page_title("Home"))

        # The one-line summary: games ready? driver up to date?
        self.summary_label = QLabel("Reading status…")
        self.summary_label.setWordWrap(True)
        self.summary_label.setFont(title_font(self.summary_label, 1.15))
        self.summary_label.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.summary_label)
        self._summary = ("", "Reading status…")

        # An update was cut off and recovered at the next start, or ended without this app.
        self.recovery_card, rl = card()
        self.recovery_label = QLabel()
        self.recovery_label.setWordWrap(True)
        self.recovery_button = QPushButton("OK")
        self.recovery_button.clicked.connect(self.recovery_seen.emit)
        self.repair_button = QPushButton(repair_label(None))
        self.repair_button.setDefault(True)
        self.repair_button.clicked.connect(self.repair_requested.emit)
        rl.addWidget(self.recovery_label)
        rl.addWidget(self.recovery_button, alignment=Qt.AlignmentFlag.AlignLeft)
        rl.addWidget(self.repair_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.recovery_card.setVisible(False)
        layout.addWidget(self.recovery_card)

        # Driver status.
        status_card, sl = card()
        self.state_label = QLabel("")
        self.state_label.setWordWrap(True)
        self.state_label.setFont(bold_font(self.state_label))
        self.fix_button = QPushButton()
        self.fix_button.clicked.connect(self.setup_requested.emit)
        self.fix_button.setVisible(False)
        self.gpu_label = QLabel("Graphics card: detecting…")
        self.driver_label = QLabel("Loaded driver: detecting…")
        self.details_label = QLabel("")
        self.details_label.setWordWrap(True)
        self.details_label.setTextInteractionFlags(
            self.details_label.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse)
        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.toggled.connect(self.set_details_visible)
        sl.addWidget(self.state_label)
        sl.addWidget(self.fix_button, alignment=Qt.AlignmentFlag.AlignLeft)
        for w in (self.gpu_label, self.driver_label):
            sl.addWidget(w)
        sl.addWidget(self.details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        sl.addWidget(self.details_label)
        layout.addWidget(status_card)

        # Update available (only when there is one).
        self.update_card, ul = card()
        self.update_title = QLabel()
        self.update_title.setWordWrap(True)
        self.update_title.setFont(bold_font(self.update_title))
        self.update_text = QLabel()
        self.update_text.setWordWrap(True)
        self.view_update_button = QPushButton("View update")
        self.view_update_button.setDefault(True)
        self.view_update_button.clicked.connect(self.update_requested.emit)
        ul.addWidget(self.update_title)
        ul.addWidget(self.update_text)
        ul.addWidget(self.view_update_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.update_card.setVisible(False)
        layout.addWidget(self.update_card)

        # Last check + actions.
        check_card, cl = card()
        self.updates_label = QLabel("Update check: waiting for data…")
        self.updates_label.setWordWrap(True)
        buttons = QHBoxLayout()
        self.check_button = QPushButton("Check for updates")
        self.readiness_button = QPushButton("Game compatibility check")
        for b in (self.check_button, self.readiness_button):
            buttons.addWidget(b)
        buttons.addStretch()
        self.check_button.clicked.connect(self.check_for_updates)
        self.readiness_button.clicked.connect(self.readiness_requested.emit)
        cl.addWidget(self.updates_label)
        cl.addLayout(buttons)
        layout.addWidget(check_card)
        self.set_details_visible(False)

        self._signals = _DetectSignals(self)
        self._signals.done.connect(self._on_detected)

    def refresh(self) -> None:
        """Detect the graphics card and loaded driver again (in a worker thread)."""
        QThreadPool.globalInstance().start(_DetectJob(self._detect_fn, self._signals))

    def detect_once(self) -> None:
        if not self._detected:
            self.refresh()

    def check_for_updates(self) -> None:
        """The one button: a real update check (the status reloads after it), plus
        a fresh look at the graphics card and loaded driver."""
        self.refresh()
        self.check_requested.emit()

    def summary_text(self) -> str:
        mark, text = self._summary
        return f"{mark} {text}".strip()

    def show_recovery(self, text: str, restored: bool | None) -> None:
        """``text``: "" hides it. A repair is offered only if there's one to do.
        ``restored``: None for an update that's still running (no button)."""
        self.recovery_label.setText(text)
        self.recovery_button.setVisible(restored is True)
        self.repair_button.setVisible(restored is False)
        self.recovery_card.setVisible(bool(text))

    def set_details_visible(self, visible: bool) -> None:
        self.details_label.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def set_busy(self, busy: bool) -> None:
        self.check_button.setEnabled(not busy)
        self.repair_button.setEnabled(not busy)
        self.fix_button.setEnabled(not busy)

    def show_snapshot(self, snap: Snapshot, state: TrayState, skipped: bool = False) -> None:
        mark, text = home_status_line(snap, skipped=skipped)
        self._summary = (mark, text)
        colour = status_colour(_MARK_STATUS[mark])
        self.summary_label.setText(f'<span style="color:{colour}">{mark}</span>&nbsp;{_html(text)}')
        # The summary covers "all fine", the update card an update, and the recovery card a repair;
        # anything else (problems, restart, failed check) is spelled out here.
        self.state_label.setText("\n".join([state.title, *state.details]))
        self.state_label.setVisible(state.kind not in (TRAY_OK, TRAY_UPDATE) and not needs_repair(snap.status))
        fix = home_fix_label(snap) if state.kind == TRAY_WARNING and not needs_repair(snap.status) else ""
        self.fix_button.setText(fix)
        self.fix_button.setVisible(bool(fix))
        st = self._status = snap.status
        self._show_card_and_driver()
        if st is None:
            self.details_label.setText(NO_STATUS)
        else:
            signer = st.installed_signer if is_test_computer(st) else st.module_signer
            daily = "on" if st.check_timer == "enabled" else "off"
            self.details_label.setText(
                f"Linux kernel: {_v(st.running_kernel)}\n"
                f"Driver signed by: {_signer(signer)}\n"
                f"Secure Boot: {_v(st.secure_boot)} · Universal Blue security key installed: "
                f"{_v(st.ublue_key_enrolled)} · Daily update check: {daily}"
            )
        av = snap.available
        self.repair_button.setText(repair_label(av))
        # A repair ends with this same update: one card, one button.
        has_update = av is not None and av.has_update and not needs_repair(st)
        self.update_card.setVisible(has_update)
        if has_update:
            self.update_title.setText(update_headline(av))
            extra = [SYSTEM_UPDATE_TEXT] if driver_changes(av) and includes_system_update(av) else []
            if av.held_days is not None and av.held_days >= HELD_WARNING_DAYS:
                extra.append(HELD_SECURITY_TEXT)
            self.update_text.setText(" ".join(extra))
            self.update_text.setVisible(bool(extra))
        if av is None:
            self.updates_label.setText("NV Guardian hasn't checked for driver updates yet.")
        else:
            line = f"Last update check: {friendly_time(av.checked_at)}"
            if av.error or av.unverified:
                line += f"\n{CANT_VERIFY if av.unverified else CHECK_FAILED}"
                if av.last_success_at:
                    line += f" (last successful check: {friendly_time(av.last_success_at)})"
            if av.update_available is False:
                line += "\nNo newer driver than the installed one."
            self.updates_label.setText(line)

    def _on_detected(self, info: DriverVersionInfo | None) -> None:
        self.last_info = info
        self._detected = True
        self._show_card_and_driver()
        self.detected.emit(info)

    def _show_card_and_driver(self) -> None:
        info, st = self.last_info, self._status
        if is_test_computer(st):
            self.gpu_label.setText("Graphics card: no NVIDIA card (test computer)")
            self.driver_label.setText(
                f"Installed driver: {_v(st.installed_driver)} (not running)"
                if signed_driver_installed(st) else "Loaded driver: none")
        elif not self._detected:
            self.gpu_label.setText("Graphics card: detecting…")
            self.driver_label.setText("Loaded driver: detecting…")
        elif info is None:
            self.gpu_label.setText("Graphics card: couldn't be detected")
            self.driver_label.setText("Loaded driver: unknown")
        else:
            self.gpu_label.setText(f"Graphics card: {info.gpu_model}")
            self.driver_label.setText("Loaded driver: " + (
                BASIC_DRIVER_NAME if info.basic_driver else info.installed_version))
