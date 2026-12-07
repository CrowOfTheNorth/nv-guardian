# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Step list + progress bar, driven only by the helper's ``@@PROGRESS`` lines.

Shared by the update window and the setup assistant's "Install the driver"
step. A step turns green when the next one starts or when the caller marks
the run finished with success; nothing here invents progress.
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout, QWidget

from nv_guardian.backend import Progress, StepCounter
from nv_guardian.ui.resources import status_colour

STEP_PENDING = "pending"
STEP_IN_PROGRESS = "in_progress"
STEP_COMPLETED = "completed"
STEP_FAILED = "failed"
STEP_SKIPPED = "skipped"
STEP_PAUSED = "paused"    # waiting for the user's answer
STEP_STOPPED = "stopped"  # nothing failed, but something else has to be done first
# Dot colour per step (theme-aware, see resources.status_colour); pending, paused
# and skipped steps use the theme's dimmed text colour.
DOT_STATUS = {
    STEP_IN_PROGRESS: "warn",
    STEP_COMPLETED: "pass",
    STEP_FAILED: "fail",
    STEP_STOPPED: "warn",
}


def dot_colour(status: str) -> str:
    if status in DOT_STATUS:
        return status_colour(DOT_STATUS[status])
    from PySide6.QtGui import QGuiApplication, QPalette

    return QGuiApplication.palette().color(QPalette.ColorRole.PlaceholderText).name()


STEP_NOTE = {STEP_SKIPPED: " (skipped)", STEP_PAUSED: " (paused)"}
WAITING_TEXT = "Waiting for your choice"


class ProgressPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._steps: dict[str, str] = {}
        self._why: dict[str, str] = {}  # why a step was skipped
        self._counter = StepCounter()
        self._at = (1, 1)  # the running step, and how many there are
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        self.step_label = QLabel()
        self.step_label.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        steps_widget = QWidget()
        self._steps_box = QVBoxLayout(steps_widget)
        self._steps_box.setContentsMargins(0, 0, 0, 0)
        self._steps_box.setSpacing(2)
        for w in (self.step_label, self.bar, steps_widget):
            layout.addWidget(w)

    def statuses(self) -> dict[str, str]:
        return dict(self._steps)

    @property
    def expected(self) -> int:
        return self._counter.expected

    def value(self) -> int:
        return self.bar.value()

    def reset(self, text: str = "Starting…", expected: int = 0) -> None:
        """``expected``: unnumbered steps that will follow the first one (a repair)."""
        self._steps, self._why = {}, {}
        self._counter = StepCounter(expected)
        self._at = (1, 1)
        self.bar.setFormat("%p%")
        self._refresh()
        self.bar.setValue(0)
        self.step_label.setText(text)

    def on_progress(self, p: Progress) -> None:
        step, total = self._counter.number(p)
        if p.skipped:
            self._why[p.message] = p.why
            if p.message in self._steps:  # it began, or looked done, but it didn't work out
                self._steps[p.message] = STEP_SKIPPED
                self._refresh()
                return
        for name, status in self._steps.items():
            if status == STEP_IN_PROGRESS:
                self._steps[name] = STEP_FAILED if p.undo else STEP_COMPLETED
        self._steps[p.message] = STEP_SKIPPED if p.skipped else STEP_IN_PROGRESS
        self._refresh()
        if p.skipped:
            return  # the next step follows right away
        if p.undo:
            self.step_label.setText(p.message)
            return
        self._at = (step, total)
        self.bar.setValue(max(0, min(100, (step - 1) * 100 // total)))
        self.step_label.setText(f"Step {step} of {total}: {p.message}")

    def on_package(self, n: int, of: int) -> None:
        """Move on within the running step. Never back, and 100% only when it's finished."""
        step, total = self._at
        if 0 < n <= of:
            value = ((step - 1) * of + n) * 100 // (total * of)
            self.bar.setValue(max(self.bar.value(), min(99, value)))

    def wait_for_choice(self) -> None:
        """Nothing failed and nothing runs: the user has to decide first."""
        for name, s in self._steps.items():
            if s == STEP_IN_PROGRESS:
                self._steps[name] = STEP_PAUSED
        self._refresh()
        self.bar.setFormat("Paused")
        self.step_label.setText(WAITING_TEXT)

    def finish(self, success: bool, undone: bool = False, stopped: bool = False) -> None:
        """Mark the running step; only call with the helper's real result.
        ``undone``: the install failed, but putting everything back worked.
        ``stopped``: nothing failed; the user has to do something else first."""
        for name, s in self._steps.items():
            if s == STEP_IN_PROGRESS:
                self._steps[name] = (STEP_COMPLETED if success or undone
                                     else STEP_STOPPED if stopped else STEP_FAILED)
        self._refresh()
        if success:
            self.bar.setValue(100)
            self.step_label.setText("Finished.")
        else:
            self.step_label.setText("Stopped.")

    def _refresh(self) -> None:
        while self._steps_box.count():
            item = self._steps_box.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        for name, status in self._steps.items():
            note = STEP_NOTE.get(status, "")
            if status == STEP_SKIPPED and self._why.get(name):
                note = f" (skipped, {self._why[name]})"
            mark = "○" if status == STEP_SKIPPED else "●"
            row = QLabel(f'<span style="color:{dot_colour(status)}">{mark}</span>&nbsp; {name}{note}')
            self._steps_box.addWidget(row)
