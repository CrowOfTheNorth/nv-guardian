"""Settings dialog and the read-only anti-cheat readiness view.

The readiness view shows ``signed-nvidia check --json`` in plain words; the
guided fixes are in the setup assistant ("Open setup assistant").
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.constants import APP_NAME, SNOOZE_CHOICES_DAYS
from nvidia_guardian.models import CheckResult
from nvidia_guardian.settings import Settings
from nvidia_guardian.snapshot import CHECK_NAMES, CHECK_PROBLEMS, NO_CHECK
from nvidia_guardian.ui.notifications import snooze_label

_MARK = {"pass": "✔", "warn": "⚠", "fail": "✘"}


class ReadinessDialog(QDialog):
    """Plain-language pass/fail list. The backend's own messages and the
    commands that fix each item are only under "Show details"."""

    setup_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Game compatibility check — {APP_NAME}")
        self.resize(720, 520)
        layout = QVBoxLayout(self)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setStyleSheet("font-weight: bold;")
        self.list = QListWidget()
        self.list.setWordWrap(True)
        note = QLabel("The setup assistant walks you through fixing anything marked ✘.")
        note.setWordWrap(True)
        self.setup_button = QPushButton("Open setup assistant")
        self.setup_button.clicked.connect(self.setup_requested.emit)
        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details = QTextEdit()
        self.details.setReadOnly(True)
        self.details_button.toggled.connect(self._set_details_visible)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        close.addButton(self.setup_button, QDialogButtonBox.ButtonRole.ActionRole)
        for w in (self.summary, self.list, note, self.details_button, self.details, close):
            layout.addWidget(w)
        self._set_details_visible(False)

    def _set_details_visible(self, visible: bool) -> None:
        self.details.setVisible(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def show_check(self, check: CheckResult | None) -> None:
        self.list.clear()
        self.details.clear()
        if check is None:
            self.summary.setText(NO_CHECK)
            return
        overall = {"pass": "Ready for anti-cheat games.",
                   "warn": "Ready for anti-cheat games, with warnings.",
                   "fail": "Not ready yet: fix the items marked ✘."}.get(check.overall or "", NO_CHECK)
        self.summary.setText(overall)
        for item in check.items:
            name = CHECK_NAMES.get(item.id, item.id)
            if item.status == "fail":
                name = CHECK_PROBLEMS.get(item.id, name)
            self.list.addItem(QListWidgetItem(f"{_MARK[item.status]}  {name}"))
            self.details.append(f"[{item.status}] {item.id}: {item.message}")
            if item.fix_hint:
                self.details.append(f"    fix: {item.fix_hint}")

    def lines(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, autostart: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Settings — {APP_NAME}")
        self._settings = settings
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.notifications = QCheckBox("Show a popup when a driver update is available")
        self.notifications.setChecked(settings.notifications_enabled)
        self.snooze = QComboBox()
        for days in SNOOZE_CHOICES_DAYS:
            self.snooze.addItem(snooze_label(days), days)
        self.snooze.setCurrentIndex(max(0, self.snooze.findData(settings.default_snooze_days)))
        self.autostart = QCheckBox(f"Start {APP_NAME} when I sign in")
        self.autostart.setChecked(autostart)
        form.addRow(self.notifications)
        form.addRow("“Remind me later” default:", self.snooze)
        form.addRow(self.autostart)
        layout.addLayout(form)

        row = QHBoxLayout()
        skipped = (f"Skipped: NVIDIA {settings.skipped_driver} (kernel {settings.skipped_kernel})"
                   if settings.skipped_driver else "No skipped version.")
        self.skipped_label = QLabel(skipped)
        self.clear_skip = QPushButton("Forget skipped version")
        self.clear_skip.setEnabled(settings.skipped_driver is not None)
        self.clear_skip.clicked.connect(self._on_clear_skip)
        row.addWidget(self.skipped_label)
        row.addStretch()
        row.addWidget(self.clear_skip)
        layout.addLayout(row)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        layout.addWidget(box)
        self._clear_skip_requested = False

    def _on_clear_skip(self) -> None:
        self._clear_skip_requested = True
        self.skipped_label.setText("Skipped version will be forgotten.")
        self.clear_skip.setEnabled(False)

    def apply_to(self, settings: Settings) -> bool:
        """Copy the choices into ``settings``; returns the autostart choice."""
        settings.notifications_enabled = self.notifications.isChecked()
        settings.default_snooze_days = int(self.snooze.currentData())
        if self._clear_skip_requested:
            settings.clear_skip()
        return self.autostart.isChecked()
