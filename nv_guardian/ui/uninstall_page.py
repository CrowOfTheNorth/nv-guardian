# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The "Uninstall NV Guardian" page (from the app menu entry, or Settings).

Four parts, one at a time:

1. Choose: which driver to go back to, whether to remove the Universal Blue
   key (off by default), whether to put the old tools' settings back, and
   the one-time password when the blue screen will need one.
2. Summary: everything that will happen. Nothing has changed yet.
3. Running: the steps with their state; a failed step stops the rest.
4. Done: a checklist built from what really happened (the backend's own
   "removed:"/"changed:" lines), the blue-screen steps if a key was queued,
   and "Restart to finish".

The controller runs the steps (``nv_guardian.uninstall``) and calls
``set_steps`` / ``append_output`` / ``show_failed`` / ``show_done``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.backend import Progress
from nv_guardian.ui.log_view import LogView
from nv_guardian.ui.main_window import bold_font, card, page_title
from nv_guardian.ui.preview_card import PreviewCard
from nv_guardian.ui.resources import status_colour
from nv_guardian.uninstall import (
    DONE,
    DRIVER_NOUVEAU,
    DRIVER_RPMFUSION,
    FAILED,
    NO_RPMFUSION_TEXT,
    RPMFUSION_OFF_TEXT,
    NOT_RUN,
    PENDING,
    RUNNING,
    Choices,
    Facts,
    Preview,
    Step,
    summary_lines,
)

TITLE = "Uninstall NV Guardian"
INTRO = ("NV Guardian first puts a driver back, so your screen keeps working, and then "
         "removes itself. You'll see a summary before anything changes.")
DRIVER_QUESTION = "Which driver should your computer use afterwards?"
RPMFUSION_LABEL = "The RPM Fusion NVIDIA driver"
RECOMMENDED = " (recommended)"
RPMFUSION_TEXT = ("The usual NVIDIA driver for Fedora, with full graphics speed. Anti-cheat games "
                  "such as Fortnite won't run with it.")
NOUVEAU_LABEL = "The open-source nouveau driver"
NOUVEAU_TEXT = ("Comes with Fedora and needs no extra software. Much slower for games, and "
                "anti-cheat games won't run. Choose it if you're removing the NVIDIA card or "
                "don't want any NVIDIA software.")
KEY_LABEL = "Also remove the Universal Blue security key"
KEY_TEXT = ("Keeping it is harmless: it only lets your computer trust drivers signed by "
            "Universal Blue. Removing it needs a blue screen when your computer restarts.")
PUT_BACK_LABEL = "Put back the settings of the tools NV Guardian took over from"
PUT_BACK_TEXT = ("NV Guardian kept a copy of {tools} settings when it took over. Only put them "
                 "back if you're going to use that tool again; otherwise they're deleted.")
PASSWORD_KEY_TEXT = ("To remove the security key, a blue screen will appear when your computer "
                     "restarts and ask for a one-time password. Choose one now.")
# RPM Fusion's driver is signed on this computer, so Secure Boot refuses it
# until its key is trusted on the blue screen.
PASSWORD_RPMFUSION_TEXT = ("The RPM Fusion driver needs its own security key. A blue screen may "
                           "appear when your computer restarts and ask for a one-time password. "
                           "Choose one now.")
SUMMARY_TITLE = "Here's what will happen"
SUMMARY_NOTE = ("Nothing has changed yet. You may be asked for your administrator password "
                "more than once.")
RUNNING_TEXT = "Uninstalling… Please don't turn off your computer."
FAILED_TEXT = ("This step didn't finish, so the remaining steps didn't run. The details "
               "below show what happened. You can try again.")
CANCELLED_TEXT = ("The password prompt was cancelled, so this step and the ones after it "
                  "didn't run. You can try again.")
LOOKING_TEXT = "Checking your computer…"
DONE_TITLE = "NV Guardian is uninstalled"
DONE_TEXT = "Restart your computer to finish."
BLUE_ENROLL = ("When your computer restarts, a blue screen appears before Fedora so it can "
               "trust RPM Fusion's driver. Follow these steps there:")
BLUE_DELETE = ("When your computer restarts, a blue screen appears before Fedora to remove "
               "the Universal Blue key. Follow these steps there:")

_MARKS = {PENDING: "○", RUNNING: "…", DONE: "✔", FAILED: "✘", NOT_RUN: "–"}
_COLOURS = {DONE: "pass", FAILED: "fail"}


def _note(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label


def _bold(text: str) -> QLabel:
    label = _note(text)
    label.setFont(bold_font(label))
    return label


class UninstallPage(QWidget):
    preview_requested = Signal(str)            # the driver to go back to
    start_requested = Signal(object, object)   # Choices, password line (bytes) or None
    retry_requested = Signal()
    change_requested = Signal()                # back to the choices after a failure
    restart_requested = Signal()
    quit_requested = Signal()
    home_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(page_title(TITLE))
        self._packages: list[str] = []
        self._backups: list[str] = []
        self._password: bytes | None = None
        self._facts: Facts | None = None  # not known yet
        self._driver_picked = False

        self.choose = self._build_choose()
        self.summary = self._build_summary()
        self.running = self._build_running()
        self.done = self._build_done()
        for part in (self.choose, self.summary, self.running, self.done):
            layout.addWidget(part)
        self.reset()

    # ---- building -------------------------------------------------------------------

    def _build_choose(self) -> QWidget:
        from nv_guardian.ui.setup_assistant import PASSWORD_MAX, PASSWORD_WARNING

        part = QWidget()
        pl = QVBoxLayout(part)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)
        pl.addWidget(_note(INTRO))

        box, bl = card()
        bl.addWidget(_bold(DRIVER_QUESTION))
        self.rpmfusion = QRadioButton(RPMFUSION_LABEL)
        self.nouveau = QRadioButton(NOUVEAU_LABEL)
        self._driver_group = QButtonGroup(self)
        for button, text in ((self.rpmfusion, RPMFUSION_TEXT), (self.nouveau, NOUVEAU_TEXT)):
            self._driver_group.addButton(button)
            bl.addWidget(button)
            note = _note(text)
            note.setContentsMargins(24, 0, 0, 4)
            bl.addWidget(note)
            if button is self.rpmfusion:
                self.rpmfusion_off = _note(RPMFUSION_OFF_TEXT)
                self.rpmfusion_off.setOpenExternalLinks(True)
                self.rpmfusion_off.setContentsMargins(24, 0, 0, 4)
                bl.addWidget(self.rpmfusion_off)
            button.toggled.connect(self._update_choose)
            button.clicked.connect(self._on_driver_picked)
        pl.addWidget(box)

        box, bl = card()
        self.remove_key = QCheckBox(KEY_LABEL)
        self.remove_key.toggled.connect(self._update_choose)
        bl.addWidget(self.remove_key)
        bl.addWidget(_note(KEY_TEXT))
        self.put_back_box = QWidget()
        pb = QVBoxLayout(self.put_back_box)
        pb.setContentsMargins(0, 6, 0, 0)
        self.put_back = QCheckBox(PUT_BACK_LABEL)
        self.put_back_note = _note()
        pb.addWidget(self.put_back)
        pb.addWidget(self.put_back_note)
        bl.addWidget(self.put_back_box)
        pl.addWidget(box)

        self.password_box, wl = card()
        self.password_note = _note()
        wl.addWidget(self.password_note)
        self.password_fields = (QLineEdit(), QLineEdit())
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        for label, f in zip(("One-time password:", "Type it again:"), self.password_fields):
            f.setEchoMode(QLineEdit.EchoMode.Password)
            f.setMaxLength(PASSWORD_MAX + 1)
            form.addRow(label, f)
        wl.addLayout(form)
        wl.addWidget(_note(PASSWORD_WARNING))
        pl.addWidget(self.password_box)

        self.choose_status = _bold("")
        self.choose_status.setVisible(False)
        pl.addWidget(self.choose_status)
        row = QHBoxLayout()
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(lambda: self.home_requested.emit())
        self.continue_button = QPushButton("Continue")
        self.continue_button.setDefault(True)
        self.continue_button.clicked.connect(self._on_continue)
        row.addWidget(self.cancel_button)
        row.addStretch()
        row.addWidget(self.continue_button)
        pl.addLayout(row)
        return part

    def _build_summary(self) -> QWidget:
        part = QWidget()
        pl = QVBoxLayout(part)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)
        pl.addWidget(_bold(SUMMARY_TITLE))
        box, self._summary_layout = card()
        pl.addWidget(box)
        box, bl = card()
        self.preview_card = PreviewCard("Back")
        bl.addWidget(self.preview_card)
        pl.addWidget(box)
        pl.addWidget(_note(SUMMARY_NOTE))
        row = QHBoxLayout()
        self.back_button = QPushButton("Back")
        self.back_button.clicked.connect(lambda: self._show_part(self.choose))
        self.uninstall_button = QPushButton("Uninstall")
        self.uninstall_button.clicked.connect(self._on_uninstall)
        row.addWidget(self.back_button)
        row.addStretch()
        row.addWidget(self.uninstall_button)
        pl.addLayout(row)
        return part

    def _build_running(self) -> QWidget:
        part = QWidget()
        pl = QVBoxLayout(part)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)
        self.run_status = _bold(RUNNING_TEXT)
        self.run_status.setOpenExternalLinks(True)
        pl.addWidget(self.run_status)
        box, self._steps_layout = card()
        pl.addWidget(box)
        row = QHBoxLayout()
        self.run_home_button = QPushButton("Back to Home")
        self.run_home_button.clicked.connect(lambda: self.home_requested.emit())
        self.retry_button = QPushButton("Try again")
        self.retry_button.clicked.connect(self._on_retry)
        self.change_button = QPushButton("Change my choice")
        self.change_button.clicked.connect(lambda: self.change_requested.emit())
        row.addWidget(self.run_home_button)
        row.addStretch()
        row.addWidget(self.change_button)
        row.addWidget(self.retry_button)
        pl.addLayout(row)
        self.output = LogView()
        self.output.setFixedHeight(200)
        self.details_button = QPushButton("Show details")
        self.details_button.setCheckable(True)
        self.details_button.toggled.connect(self.set_details_visible)
        pl.addWidget(self.details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        pl.addWidget(self.output)
        self.set_details_visible(False)
        return part

    def _build_done(self) -> QWidget:
        part = QWidget()
        pl = QVBoxLayout(part)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)
        self.done_title = _bold(DONE_TITLE)
        pl.addWidget(self.done_title)
        box, self._check_layout = card()
        pl.addWidget(box)
        self.blue_steps = _note()
        self.blue_steps.setVisible(False)
        pl.addWidget(self.blue_steps)
        pl.addWidget(_note(DONE_TEXT))
        row = QHBoxLayout()
        self.quit_button = QPushButton("Close NV Guardian")
        self.quit_button.clicked.connect(lambda: self.quit_requested.emit())
        self.restart_button = QPushButton("Restart to finish")
        self.restart_button.setDefault(True)
        self.restart_button.clicked.connect(lambda: self.restart_requested.emit())
        row.addWidget(self.quit_button)
        row.addStretch()
        row.addWidget(self.restart_button)
        pl.addLayout(row)
        self.removed_list = QPlainTextEdit()
        self.removed_list.setReadOnly(True)
        self.removed_list.setFixedHeight(200)
        self.removed_button = QPushButton("Show everything that was removed")
        self.removed_button.setCheckable(True)
        self.removed_button.toggled.connect(self.removed_list.setVisible)
        self.removed_list.setVisible(False)
        pl.addWidget(self.removed_button, alignment=Qt.AlignmentFlag.AlignLeft)
        pl.addWidget(self.removed_list)
        self.restart_status = _note()
        self.restart_status.setVisible(False)
        pl.addWidget(self.restart_status)
        return part

    # ---- state ----------------------------------------------------------------------

    def set_facts(self, facts: Facts | None) -> None:
        """What's on this computer (None: not known yet, so nothing can be picked).
        Selects the recommended driver, if there is one, unless the user picked."""
        self._facts = facts
        recommended = facts.recommended() if facts is not None else None
        off = facts is not None and facts.rpmfusion is False
        self.rpmfusion.setEnabled(facts is not None and not off)
        self.nouveau.setEnabled(facts is not None)
        self.rpmfusion_off.setVisible(off)
        self.rpmfusion.setText(RPMFUSION_LABEL + (RECOMMENDED if recommended == DRIVER_RPMFUSION else ""))
        self.nouveau.setText(NOUVEAU_LABEL + (RECOMMENDED if recommended == DRIVER_NOUVEAU else ""))
        if off and self.rpmfusion.isChecked():
            self._driver_picked = False
        if not self._driver_picked:
            self._driver_group.setExclusive(False)  # or the last one can't be unchecked
            self.rpmfusion.setChecked(recommended == DRIVER_RPMFUSION)
            self.nouveau.setChecked(recommended == DRIVER_NOUVEAU)
            self._driver_group.setExclusive(True)
        # Nothing to remove when the key isn't enrolled.
        self.remove_key.setEnabled(facts is None or facts.key_enrolled is not False)
        if facts is None or self.choose_status.text() == LOOKING_TEXT:
            self.choose_status.setText(LOOKING_TEXT)
            self.choose_status.setVisible(facts is None)
        self._update_choose()

    def set_backups(self, backups: list[str]) -> None:
        self._backups = list(backups)
        tools = " and ".join(_tool_name(b) for b in self._backups)
        self.put_back_note.setText(PUT_BACK_TEXT.format(tools=f"{tools}'s" if tools else "their"))
        self.put_back_box.setVisible(bool(self._backups))

    def _on_driver_picked(self, *_args) -> None:
        self._driver_picked = True

    def reset(self, packages: list[str] | None = None, old_tool_backups: list[str] | None = None,
              facts: Facts | None = None) -> None:
        """Back to the first part, with nothing chosen. ``set_facts`` follows."""
        self._packages = list(packages or [])
        self._backups = list(old_tool_backups or [])
        self._password = None
        self._driver_picked = False
        self.remove_key.setChecked(False)
        self.set_facts(facts)
        self.put_back.setChecked(False)
        self.set_backups(self._backups)
        for f in self.password_fields:
            f.clear()
        self.output.clear()
        self.output.follow()
        self.set_details_visible(False)
        self.removed_list.clear()
        self.restart_status.setVisible(False)
        self.restart_button.setEnabled(True)
        self._update_choose()
        self._show_part(self.choose)

    def choices(self) -> Choices:
        return Choices(
            driver=DRIVER_NOUVEAU if self.nouveau.isChecked() else DRIVER_RPMFUSION,
            remove_key=self.remove_key.isChecked() and self.remove_key.isEnabled(),
            put_back_old_tools=self.put_back.isChecked() and bool(self._backups))

    def current_part(self) -> str:
        for name, part in (("choose", self.choose), ("summary", self.summary),
                           ("running", self.running), ("done", self.done)):
            if not part.isHidden():
                return name
        return ""

    def _show_part(self, part: QWidget) -> None:
        for p in (self.choose, self.summary, self.running, self.done):
            p.setVisible(p is part)

    def _update_choose(self, *_args) -> None:
        choices = self.choices()
        self.password_note.setText(PASSWORD_RPMFUSION_TEXT if choices.driver == DRIVER_RPMFUSION
                                   else PASSWORD_KEY_TEXT)
        picked = self._driver_group.checkedButton() is not None
        self.password_box.setVisible(picked and choices.needs_password)
        self.continue_button.setEnabled(picked and self._facts is not None)

    def _on_continue(self) -> None:
        from nv_guardian.ui.setup_assistant import password_problem

        choices = self.choices()
        self._password = None
        if choices.needs_password:
            first, second = (f.text() for f in self.password_fields)
            problem = password_problem(first, second)
            if problem:
                self.choose_status.setText(problem)
                self.choose_status.setVisible(True)
                return
            self._password = (first + "\n").encode("ascii")
        self.choose_status.setVisible(False)
        while self._summary_layout.count():
            item = self._summary_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(None)
        for n, line in enumerate(summary_lines(choices, self._packages, self._backups,
                                              self._facts), 1):
            self._summary_layout.addWidget(_note(f"{n}. {line}"))
        # No uninstall before the user has seen what else would go.
        self.preview_card.start()
        self.uninstall_button.setEnabled(False)
        self._show_part(self.summary)
        self.preview_requested.emit(choices.driver)

    def set_preview(self, preview: Preview) -> None:
        if self.current_part() != "summary" or self.preview_card.ready():
            return
        self.preview_card.set_preview(preview)
        self.uninstall_button.setEnabled(True)

    def summary_texts(self) -> list[str]:
        return [self._summary_layout.itemAt(i).widget().text()
                for i in range(self._summary_layout.count())]

    def _on_uninstall(self) -> None:
        for f in self.password_fields:
            f.clear()
        self.output.clear()
        self.output.follow()
        self._show_running()
        self._show_part(self.running)
        password, self._password = self._password, None
        self.start_requested.emit(self.choices(), password)

    def _show_running(self) -> None:
        self.run_status.setText(RUNNING_TEXT)
        for b in (self.retry_button, self.change_button, self.run_home_button):
            b.setVisible(False)

    def _on_retry(self) -> None:
        self._show_running()
        self.retry_requested.emit()

    # ---- called by the controller ----------------------------------------------------------

    def set_steps(self, steps: list[Step]) -> None:
        _show_steps(self._steps_layout, steps)

    def step_texts(self) -> list[str]:
        return [self._steps_layout.itemAt(i).widget().text()
                for i in range(self._steps_layout.count())]

    def append_output(self, line: str) -> None:
        self.output.append_line(line)

    def set_details_visible(self, visible: bool) -> None:
        self.output.setVisible(visible)
        self.details_button.setText("Hide details" if visible else "Show details")
        if self.details_button.isChecked() != visible:
            self.details_button.setChecked(visible)

    def on_progress(self, p: Progress) -> None:
        if not p.skipped:
            self.run_status.setText(f"{RUNNING_TEXT}\n{p.message}…")

    def show_failed(self, cancelled: bool, text: str | None = None) -> None:
        """``text``: why, in plain words, if that's known."""
        self.run_status.setText(CANCELLED_TEXT if cancelled else text or FAILED_TEXT)
        for b in (self.retry_button, self.change_button, self.run_home_button):
            b.setVisible(True)
        if not cancelled and text != NO_RPMFUSION_TEXT:
            self.set_details_visible(True)

    def show_done(self, steps: list[Step], removed: list[str], *, enroll_queued: bool,
                  delete_queued: bool) -> None:
        from nv_guardian.ui.setup_assistant import GUIDE_STEPS

        _show_steps(self._check_layout, steps)
        blue = []
        for queued, intro, kind in ((enroll_queued, BLUE_ENROLL, "enroll"),
                                    (delete_queued, BLUE_DELETE, "delete")):
            if queued:
                if blue:
                    blue.append("")
                blue.append(intro)
                blue += [f"{n}. {s}" for n, s in enumerate(GUIDE_STEPS[kind], 1)]
        self.blue_steps.setText("\n".join(blue))
        self.blue_steps.setVisible(bool(blue))
        self.removed_list.setPlainText("\n".join(removed))
        self.removed_button.setVisible(bool(removed))
        self._show_part(self.done)

    def checklist_texts(self) -> list[str]:
        return [self._check_layout.itemAt(i).widget().text()
                for i in range(self._check_layout.count())]

    def restart_failed(self) -> None:
        self.restart_status.setText("Couldn't restart the computer. Please restart it yourself.")
        self.restart_status.setVisible(True)


def _tool_name(backup: str) -> str:
    return "nvidia-flatpak-sync" if backup.startswith("nvidia-flatpak-sync") else "fortnite-on-linux"


def _show_steps(layout: QVBoxLayout, steps: list[Step]) -> None:
    """One label per step, kept and updated in place as the steps run."""
    while layout.count() > len(steps):
        layout.takeAt(layout.count() - 1).widget().deleteLater()
    while layout.count() < len(steps):
        label = QLabel()
        # Not auto-detected: a line without tags would show "&nbsp;" literally.
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        layout.addWidget(label)
    for i, step in enumerate(steps):
        layout.itemAt(i).widget().setText(_step_html(step))


def _step_html(step: Step) -> str:
    mark = _MARKS.get(step.state, "?")
    colour = _COLOURS.get(step.state)
    shown = f'<span style="color:{status_colour(colour)}">{mark}</span>' if colour else mark
    return f"{shown}&nbsp;&nbsp;{step.title}"
