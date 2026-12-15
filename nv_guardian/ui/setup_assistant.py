# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The setup assistant (Phase 3): the main window's Setup page, which always
shows the first step this computer still needs, worked out from real state.

Not a ``QWizard``: steps here aren't a fixed sequence
the user clicks through. After every action (and on every open) the
assistant reloads ``status/check/kargs --json`` and the GPU probe, and
``setup_stage.derive_stage`` picks the page. So it resumes by itself after a
reboot, never repeats a finished step, and "Back" never leads to a page that
no longer applies. Showing one step at a time inside the page fits that
better than ``QWizard``'s linear history. Each step replaces the previous
one inside the Setup page; "Show these steps on my phone" swaps the
pictures for the phone view in place.

Helper actions go through the controller (one action at a time, same
runner as updates). Passwords go to the helper's stdin only: never logged,
never stored, and the fields are cleared as soon as they're sent.
Everything the assistant says about results comes from the helper's real
exit code and the reloaded state; the helper's own output is only in the
collapsible details.
"""

from __future__ import annotations

import html
import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.constants import (
    APP_NAME,
    BLUE_SCREEN_WAIT,
    BLUE_SCREEN_WAIT_MAX,
    EXIT_OK,
    EXIT_REBOOT_REQUIRED,
    EXIT_UNAVAILABLE,
    EXIT_UNDONE,
    EXIT_UPDATES_FIRST,
    NOTHING_CHANGED_TEXT,
    PKEXEC_CANCELLED_EXITS,
    SUCCESS_EXITS,
    key_in_use_text,
    retry_label,
    update_failed_text,
)
from nv_guardian.icons import asset_path
from nv_guardian.setup_stage import (
    DRIVER_NOUVEAU,
    DRIVER_NVIDIA,
    DRIVER_RPMFUSION,
    STAGE_DONE,
    STAGE_DRIVER_PROBLEM,
    STAGE_ENROLL,
    STAGE_ENROLL_REBOOT,
    STAGE_ERROR,
    STAGE_FINISH,
    STAGE_FIRMWARE,
    STAGE_INSTALL,
    STAGE_INSTALL_REBOOT,
    STAGE_KARGS,
    STAGE_KARGS_REBOOT,
    STAGE_OTHER,
    STAGE_REMOVE_KEY,
    STAGE_REMOVE_REBOOT,
    STAGE_UNSUPPORTED,
    STAGE_UPDATES_REBOOT,
    SetupFacts,
    StageResult,
    current_driver,
    derive_stage,
)
from nv_guardian.snapshot import signed_driver_installed
from nv_guardian.ui.log_view import LogView
from nv_guardian.ui.main_window import PAGE_HOME, PAGE_SETUP, title_font
from nv_guardian.ui.progress import ProgressPanel
from nv_guardian.ui.qr import qr_pixmap
from nv_guardian.ui.resources import status_colour, tooltip

log = logging.getLogger(__name__)

PAGE_LOADING = "loading"
PAGE_CHECKED = "checked"
PAGE_INTRO = "intro"
PAGE_UPDATES = "fedora-updates"   # after an install that stopped for missing updates

PASSWORD_MIN, PASSWORD_MAX = 8, 256
# What exit code 20 ("restart to finish") means after each action.
RESTART_STAGE_AFTER = {"kargs": STAGE_KARGS_REBOOT, "setup": STAGE_ENROLL_REBOOT,
                       "update": STAGE_INSTALL_REBOOT, "mok-cleanup": STAGE_REMOVE_REBOOT,
                       "fedora-updates": STAGE_UPDATES_REBOOT}

# ---- texts -------------------------------------------------------------------

CHECKED_TITLE = "System check"
CHECKED_OK = "Everything looks good"
CHECKED_TEXT = "Your computer has what the signed NVIDIA driver and anti-cheat games need."
# Listed only if that check really passed.
CHECKED_LINES = {
    "secure_boot": "Secure Boot is turned on",
    "tpm": "TPM security chip found",
    "iommu": "Memory protection (IOMMU) is turned on",
}
# An Intel IOMMU that Fedora hasn't turned on yet; the startup settings do that.
CHECKED_IOMMU_LATER = "Memory protection (IOMMU) found. Setup turns it on with the startup settings"

INTRO_TITLE = "What will happen"
# The driver being replaced, as it's called in INTRO_TEXT and INSTALL_TEXT.
DRIVER_NAMES = {
    DRIVER_RPMFUSION: "the RPM Fusion driver",
    DRIVER_NVIDIA: "your current NVIDIA driver",
    DRIVER_NOUVEAU: "the open-source nouveau driver",
}
INTRO_TEXT = (
    "NV Guardian will replace {driver} with the NVIDIA driver signed by "
    "Universal Blue, so anti-cheat games like Fortnite accept it. It takes 2–3 restarts "
    "and about 15 minutes. NV Guardian opens again by itself after each restart and "
    "shows you the next step.\n\n"
    "If this computer is missing Fedora updates, those come first, before the driver. That "
    "takes longer and needs one more restart.\n\n"
    "You can go back at any time: open “Uninstall NV Guardian” from your app menu and "
    "choose which driver to use instead."
)

KARGS_TITLE = "Change startup settings"
KARGS_TEXT = (
    "Easy Anti-Cheat needs a few settings added to how Linux starts. NV Guardian adds "
    "them for you; they take effect after the next restart."
)
KARGS_MISSED = ("Your computer restarted, but the startup settings still aren't active. "
                "Let's add them again.")
KARGS_REBOOT_TITLE = "Restart to finish the startup settings"
KARGS_REBOOT_TEXT = "The startup settings are saved. They take effect after a restart."

ENROLL_TITLE = "Create a one-time password"
ENROLL_TEXT = (
    "Next, NV Guardian adds Universal Blue's security key to your computer, so it trusts "
    "the signed driver. To make sure it's really you, your computer asks for a one-time "
    "password on a blue screen when it restarts. You only need it once, so pick something "
    "simple, like 12345678."
)
ENROLL_MISSED = (
    "The security key wasn't added. That's OK: your computer probably started Fedora "
    "before a key was pressed on the blue screen. Nothing broke. Create a one-time "
    "password again to retry."
)
ENROLL_LOST = (
    "The signed NVIDIA driver is installed, but it can't start without its security key, and "
    "the key isn't on your computer. Either the blue screen was missed, or a firmware "
    "(BIOS/UEFI) update or reset removed it. Create a one-time password to add it again."
)
REMOVE_TITLE = "Remove the old security key"
REMOVE_TEXT = (
    "Your computer still trusts the old security key that was used to sign the RPM Fusion "
    "driver. Easy Anti-Cheat refuses to run while it's there, so it needs to go. This works "
    "like adding a key: create a one-time password, restart, and confirm on the blue screen."
)
REMOVE_MISSED = (
    "The old security key is still there. Your computer probably started Fedora before "
    "a key was pressed on the blue screen. Nothing broke. Create a one-time password "
    "again to retry."
)
PASSWORD_WARNING = (
    "On the blue screen nothing appears while you type, and the keyboard may use the US "
    "layout, so stick to letters and numbers."
)

GUIDE_TITLE = {
    "enroll": "Restart and add the security key",
    "delete": "Restart and remove the old security key",
}
GUIDE_TEXT = (
    "When your computer restarts, a blue screen appears before Fedora. Follow these steps "
    "there. Have your one-time password ready."
)
GUIDE_MISSED_NOTE = (
    "If your computer starts Fedora straight away, you missed the blue screen. Nothing "
    "broke; NV Guardian will offer to try again."
)
# Quoted items are the exact words on the blue screen.
GUIDE_STEPS = {
    "enroll": [
        "Press any key as soon as the blue screen appears (you have about 10 seconds).",
        "Choose “Enroll MOK”.",
        "Choose “Continue”.",
        "Choose “Yes”.",
        "Type your one-time password and press Enter. Nothing appears while you type.",
        "Choose “Reboot”.",
    ],
    "delete": [
        "Press any key as soon as the blue screen appears (you have about 10 seconds).",
        "Choose “Delete MOK”.",
        "Choose “Continue”.",
        "Choose “Yes”.",
        "Type your one-time password and press Enter. Nothing appears while you type.",
        "Choose “Reboot”.",
    ],
}

INSTALL_TITLE = "Install the signed driver"
INSTALL_TEXT = (
    "NV Guardian now downloads the NVIDIA driver signed by Universal Blue and installs it "
    "in place of {driver}. This takes a few minutes. You'll be asked for your "
    "password, and a restart is needed afterwards."
)
UPDATES_TITLE = "Install Fedora updates first"
UPDATES_TEXT = ("This computer is missing Fedora updates that the driver needs. NV Guardian can "
                "install them now, or you can do it in Discover. Your graphics driver hasn't "
                "been changed.")
UPDATES_SPEED = 50  # Mbit/s, for the estimate; named on the page
UPDATES_AFTER = ("Keep the computer switched on until it's done. You'll be asked for your password, "
                 "and a restart is needed afterwards.")
UPDATES_BUTTON = "Install updates"
UPDATES_NONE = ("Fedora has no updates to install right now. Choose Check again to go on with the "
                "driver.")
UPDATES_FAILED = ("Not all updates could be installed. The details below show what happened. Try "
                  "again, or install them in Discover.")
UPDATES_REBOOT_TITLE = "Restart to finish the updates"
UPDATES_REBOOT_TEXT = ("The Fedora updates are installed. Restart your computer to start using them. "
                       "The driver comes next.")

INSTALL_REBOOT_TITLE = "Restart to start using the new driver"
INSTALL_REBOOT_TEXT = ("The signed driver is installed. Restart your computer to start "
                       "using it.")

DRIVER_PROBLEM_TITLE = "The NVIDIA driver didn't start"
DRIVER_PROBLEM_TEXT = ("The signed driver is installed and your computer has restarted, but the "
                       "driver isn't running. Restarting again probably won't help. Likely causes:")
DRIVER_PROBLEM_KERNEL = (
    "The signed driver only works with the Linux version it was installed with, and your "
    "computer started a different one. Restart and, if a start menu appears, choose the entry "
    "with {kernel}. If no menu appears, hold Shift or press Esc while the computer starts.")
DRIVER_PROBLEM_HELP = ("If that doesn't help, choose Copy diagnostics and paste the text where you "
                       "ask for help. To use a different driver, open “Uninstall NV Guardian” "
                       "from your app menu.")
DIAGNOSTICS_COPIED = "Copied to the clipboard."

FIRMWARE_TITLE = "Change a setting in your computer's firmware"
FIRMWARE_TEXT = (
    "These settings can only be changed in your computer's firmware (BIOS/UEFI) setup, "
    "which you open by pressing a key such as Del, F2 or F12 right after switching on. "
    "Change them, start Fedora again, then choose Check again."
)
UNSUPPORTED_TITLE = "NV Guardian can't set up this computer"
ERROR_TITLE = "NV Guardian couldn't check your computer"
OTHER_TITLE = "A few things still need attention"
OTHER_TEXT = ("Your driver is set up, but these checks still fail. "
              "Copy the details if you ask for help.")

FINISH_ALREADY_TITLE = "Your NVIDIA driver is already set up for anti-cheat games"
FINISH_ALREADY_TEXT = (
    "NV Guardian found the signed Universal Blue driver on this computer{version}. There's "
    "nothing to install. NV Guardian will sit in your system tray and let you know when a "
    "new driver is available."
)
FINISH_FORTNITE = (" It will also take over keeping the driver up to date from "
                   "fortnite-on-linux, so only one tool manages it.")
FINISH_SWITCHED_TITLE = "You're ready for anti-cheat games"
FINISH_SWITCHED_TEXT = (
    "Everything checks out: the signed NVIDIA driver{version} is running and your computer "
    "passes every check. You're ready for EAC games like Fortnite. NV Guardian will sit in "
    "your system tray and let you know when a new driver is available."
)
FINISH_TEST_TITLE = "Setup works on this test computer"
FINISH_TEST_TEXT = (
    "The signed NVIDIA driver is installed. It isn't running, because this computer has no "
    "NVIDIA graphics card; that's expected in test mode. None of the other checks failed."
)
DONE_TITLE = "Setup is complete"
DONE_TEXT = ("Your computer passes every check. NV Guardian is in your system tray and "
             "will let you know when a new driver is available.")

# After taking over from fortnite-on-linux and/or nvidia-flatpak-sync
# (optional; only on the user's click).
PAGE_OLD_TOOL = "old-tool"
OLD_TOOL_TITLE = "Remove the old {tools} tool?"
OLD_TOOL_TITLE_BOTH = "Remove the old tools?"
OLD_TOOL_TEXT = (
    "You're all set. NV Guardian has taken over from {tools}, and the settings it changed "
    "are already backed up. {what} still installed, switched off. You can remove "
    "them now, or keep them; you can also do this later in Settings.")
OLD_TOOL_WHAT = {
    "fortnite-on-linux": "Its program and background timer are",
    "nvidia-flatpak-sync": "Its program and service are",
}
OLD_TOOL_WHAT_BOTH = "Their programs, timer and services are"
OLD_TOOL_FILES = "“{button}” deletes these files of {tool}:"
OLD_TOOL_FILES_UNKNOWN = "The files of {tool} couldn't be listed."
OLD_TOOL_LOG = "--- before this ---"
OLD_TOOL_REMOVED = "{tools} removed."
OLD_TOOL_ACTIONS = {"fortnite-on-linux": "remove-old-tool",
                    "nvidia-flatpak-sync": "remove-old-flatpak-sync"}
FINISH_FLATPAK_SYNC = (" It will also keep the Flatpak graphics runtime in step with your "
                       "driver, so nvidia-flatpak-sync gets switched off.")

CHECKBOX_AUTOSTART = f"Start {APP_NAME} when I sign in"
CHECKBOX_TIMER = "Check for driver updates every day"

CANCELLED_TEXT = "The password prompt was cancelled, so nothing was changed."
FAILED_TEXT = "That didn't work. The details below show what happened."
REBOOT_NOTE = f"{APP_NAME} will open again after the restart to continue."

WAIT_LABEL = "MOK Manager timeout:"
WAIT_HELP = ("How long the blue screen waits for you to press a key after the restart. If you need "
             "more time to get to your keyboard, raise it. This only applies when you use Restart now.")
WAIT_FAILED = ("The timeout couldn't be changed, so your computer wasn't restarted. Try again, or "
               f"set it back to {BLUE_SCREEN_WAIT} seconds.")

PHONE_HEADER = {
    "enroll": "NV Guardian: blue screen steps (add the security key)",
    "delete": "NV Guardian: blue screen steps (remove the old key)",
}
PHONE_FOOTER = "Missed it? Fedora starts normally. Open NV Guardian to try again."


def guide_steps(kind: str, wait: int = BLUE_SCREEN_WAIT) -> list[str]:
    """``wait``: how many seconds the blue screen will wait for a key."""
    return [s.replace(f"{BLUE_SCREEN_WAIT} seconds", f"{wait} seconds") for s in GUIDE_STEPS[kind]]


def guide_picture(kind: str, n: int, wait: int = BLUE_SCREEN_WAIT) -> bytes:
    svg = Path(asset_path(f"mok/{kind}-{n}.svg")).read_text(encoding="utf-8")
    return svg.replace(f"{BLUE_SCREEN_WAIT} seconds", f"{wait} seconds").encode()


def updates_size_text(count: int, size: str) -> str:
    """``size``: what dnf would download, as it says it ("729 KiB")."""
    number, _, unit = size.partition(" ")
    power = {"B": 0, "KiB": 1, "MiB": 2, "GiB": 3}.get(unit)
    what = "1 update" if count == 1 else f"{count} updates"
    try:
        total = float(number) * 1024 ** power
    except (TypeError, ValueError):
        return f"{what} will be installed."
    if not total:
        return f"{what}, already downloaded. Installing usually takes a few minutes."
    shown = f"{number} {unit.replace('i', '')}"
    minutes = total * 8 / (UPDATES_SPEED * 1_000_000) / 60
    time = "less than a minute" if minutes < 1 else \
        "about 1 minute" if round(minutes) == 1 else f"about {round(minutes)} minutes"
    return (f"{what}, about {shown} to download. That takes {time} with a {UPDATES_SPEED} Mbit/s "
            "internet connection; installing takes a few minutes more.")


def phone_text(kind: str, wait: int = BLUE_SCREEN_WAIT) -> str:
    lines = [PHONE_HEADER[kind]]
    lines += [f"{n}. {step}" for n, step in enumerate(guide_steps(kind, wait), 1)]
    lines.append(PHONE_FOOTER)
    return "\n".join(lines)


def password_problem(first: str, second: str) -> str | None:
    """Plain reason the password can't be used, or None if it's fine."""
    if len(first) < PASSWORD_MIN:
        return f"Use at least {PASSWORD_MIN} characters."
    if len(first) > PASSWORD_MAX:
        return f"Use at most {PASSWORD_MAX} characters."
    if any(not 32 <= ord(c) <= 126 for c in first):
        return "Use only letters, numbers and symbols found on a US keyboard."
    if first != second:
        return "The two passwords don't match."
    return None


def old_tools_present(st) -> list[str]:
    """The old tools NV Guardian took over from that are still installed."""
    if st is None:
        return []
    return [name for name, present in (("fortnite-on-linux", st.fortnite_on_linux),
                                       ("nvidia-flatpak-sync", st.nvidia_flatpak_sync))
            if present]


class Page(QWidget):
    """One screen: title, text, extra widgets, and a row of buttons."""

    def __init__(self, name: str, title: str, text: str = "") -> None:
        super().__init__()
        self.name = name
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(10)
        self.title_label = QLabel(title)
        self.title_label.setWordWrap(True)
        self.title_label.setFont(title_font(self.title_label))
        self.layout_.addWidget(self.title_label)
        self.text_label = self.add_text(text) if text else None
        self.buttons: dict[str, QPushButton] = {}
        self._button_row = QHBoxLayout()
        self._button_row.addStretch()

    def add_text(self, text: str, bold: bool = False) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        if bold:
            f = QFont(label.font())
            f.setBold(True)
            label.setFont(f)
        self.layout_.addWidget(label)
        return label

    def add_widget(self, widget: QWidget) -> QWidget:
        self.layout_.addWidget(widget)
        return widget

    def add_button(self, key: str, text: str, slot: Callable, default: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.clicked.connect(lambda _=False: slot())
        if default:
            b.setDefault(True)
        self.buttons[key] = b
        self._button_row.addWidget(b)
        return b

    def finish_layout(self) -> None:
        self.layout_.addLayout(self._button_row)

    def set_enabled_buttons(self, enabled: bool) -> None:
        for b in self.buttons.values():
            b.setEnabled(enabled)


class SetupAssistant(QObject):
    """``controller`` provides: ``run_action(action, stdin)``, ``runner``
    (signals output/progress/finished), ``busy()``, ``settings``,
    ``save()``, ``set_autostart(bool)``, ``autostart_on()``, ``reboot()``."""

    completed = Signal()      # setup confirmed (final screen + helper succeeded)
    page_changed = Signal(str)

    def __init__(self, controller, loader, host=None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._loader = loader
        self._host = host
        self.page: Page | None = None
        self.facts: SetupFacts | None = None
        self.result: StageResult | None = None
        self._action: str | None = None
        # (stage, boot id) after exit code 20: nothing else counts until the restart.
        self._restart: tuple[str, str | None] | None = None
        self._first_check = False
        self._updates_none = False  # dnf found nothing to install
        self._startup = self._show_done = False
        self._checked_ok = False
        self._intro_ok = False
        self._guide_step = 0
        self._wait = BLUE_SCREEN_WAIT
        self._wait_sent = False  # a restart with another timeout was tried, but didn't happen
        self.wait_box: QSpinBox | None = None
        self.status_label: QLabel | None = None
        self.output_view: LogView | None = None
        self.details_button: QToolButton | None = None
        self.progress: ProgressPanel | None = None
        self.password_fields: tuple[QLineEdit, QLineEdit] | None = None
        self.autostart_box: QCheckBox | None = None
        self.timer_box: QCheckBox | None = None
        self.guide_image: QSvgWidget | None = None
        self.guide_caption: QLabel | None = None
        self.phone_panel: QWidget | None = None
        self._guide_box: QWidget | None = None
        self._build()
        if host is not None:
            host.add_page(PAGE_SETUP, self.widget)
        loader.loaded.connect(self._on_facts)
        runner = controller.runner
        runner.output.connect(self._on_output)
        runner.progress.connect(self._on_progress)
        runner.package.connect(self._on_package)
        runner.finished.connect(self._on_finished)

    # ---- public ---------------------------------------------------------------

    def is_visible(self) -> bool:
        if self._host is not None:
            return self._host.is_showing(PAGE_SETUP)
        return self.widget.isVisible()

    def present(self) -> None:
        if self._host is not None:
            self._host.show_page(PAGE_SETUP)
        else:
            self.widget.show()

    @property
    def page_name(self) -> str | None:
        return self.page.name if self.page is not None else None

    def open(self) -> None:
        """Show the assistant and work out the current step."""
        self._startup = False
        self.present()
        if self._action is None:
            self.recheck()

    def check_on_startup(self, show_done: bool = False) -> None:
        """Load the state quietly; open only if something still needs doing, or to
        say that setup is complete (``show_done``: after a restart setup asked for)."""
        self._startup, self._show_done = True, show_done
        self._loader.load()

    def recheck(self) -> None:
        self._show(self._loading_page())
        self._loader.load()

    def output_text(self) -> str:
        return self.output_view.toPlainText() if self.output_view is not None else ""

    def details_visible(self) -> bool:
        return self.output_view is not None and not self.output_view.isHidden()

    def set_details_visible(self, visible: bool) -> None:
        if self.output_view is None:
            return
        self.output_view.setVisible(visible)
        self.details_button.setChecked(visible)
        self.details_button.setText("Hide details" if visible else "Show details")

    def status_text(self) -> str:
        return self.status_label.text() if self.status_label is not None and \
            not self.status_label.isHidden() else ""

    # ---- state -> page ----------------------------------------------------------

    def _on_facts(self, facts: SetupFacts) -> None:
        if self._action is not None:
            return
        self.facts = facts
        s = self._controller.settings
        # Settings outlive the driver (uninstalled, or Fedora set up again by hand):
        # without the signed driver, an earlier "setup is complete" is over.
        over = self._starting_over()
        self.result = derive_stage(facts, setup_complete=s.setup_complete and not over,
                                   switched_here=s.switched_here and not over)
        if self._restart is not None:
            stage, boot = self._restart
            if facts.status is None or facts.status.boot_id == boot:
                self.result = StageResult(stage)
            else:
                self._restart = None
        log.info("setup stage: %s%s", self.result.stage, " (missed)" if self.result.missed else "")
        if self._startup:
            self._startup = False
            if self.result.stage == STAGE_DONE and not self._show_done:
                self._show(self._page_for(self.result))
                return
            self.present()
        if self.result.needs_intro and not self._intro_ok:
            self._show(self._intro_page() if self._checked_ok else self._checked_page())
        else:
            self._show(self._page_for(self.result))

    def _starting_over(self) -> bool:
        st = self.facts.status if self.facts is not None else None
        return (self._controller.settings.setup_complete and st is not None
                and not signed_driver_installed(st))

    def _page_for(self, r: StageResult) -> Page:
        builders = {
            STAGE_ERROR: self._error_page,
            STAGE_UNSUPPORTED: self._unsupported_page,
            STAGE_FIRMWARE: self._firmware_page,
            STAGE_KARGS: self._kargs_page,
            STAGE_KARGS_REBOOT: lambda r: self._reboot_page(STAGE_KARGS_REBOOT, KARGS_REBOOT_TITLE,
                                                            KARGS_REBOOT_TEXT),
            STAGE_ENROLL: lambda r: self._password_page(STAGE_ENROLL, "setup", ENROLL_TITLE,
                                                        ENROLL_TEXT,
                                                        ENROLL_LOST if r.key_lost else ENROLL_MISSED,
                                                        r.missed or r.key_lost),
            STAGE_ENROLL_REBOOT: lambda r: self._guide_page(STAGE_ENROLL_REBOOT, "enroll"),
            STAGE_UPDATES_REBOOT: lambda r: self._reboot_page(STAGE_UPDATES_REBOOT,
                                                              UPDATES_REBOOT_TITLE,
                                                              UPDATES_REBOOT_TEXT),
            STAGE_INSTALL: self._install_page,
            STAGE_INSTALL_REBOOT: lambda r: self._reboot_page(STAGE_INSTALL_REBOOT,
                                                              INSTALL_REBOOT_TITLE,
                                                              INSTALL_REBOOT_TEXT),
            STAGE_DRIVER_PROBLEM: self._driver_problem_page,
            STAGE_REMOVE_KEY: lambda r: self._password_page(STAGE_REMOVE_KEY, "mok-cleanup",
                                                            REMOVE_TITLE, REMOVE_TEXT,
                                                            REMOVE_MISSED, r.missed),
            STAGE_REMOVE_REBOOT: lambda r: self._guide_page(STAGE_REMOVE_REBOOT, "delete"),
            STAGE_OTHER: self._other_page,
            STAGE_FINISH: self._finish_page,
            STAGE_DONE: self._done_page,
        }
        return builders[r.stage](r)

    # ---- pages --------------------------------------------------------------------

    def _loading_page(self) -> Page:
        p = Page(PAGE_LOADING, "Checking your computer…")
        p.finish_layout()
        return p

    def _driver_name(self) -> str:
        return DRIVER_NAMES[current_driver(self.facts.status if self.facts else None)]

    def _checked_page(self) -> Page:
        """The system check passed: stay here until the user continues."""
        p = Page(PAGE_CHECKED, CHECKED_TITLE)
        green = status_colour("pass")
        p.add_text(f'<span style="color:{green}">✔ {CHECKED_OK}</span>', bold=True)
        p.add_text(CHECKED_TEXT)
        passed = {i.id for i in self.facts.check.items if i.status == "pass"}
        lines = [f"NVIDIA graphics card found: {html.escape(g.name)}"
                 for g in self.facts.system.nvidia_gpus if g.supported is not False]
        lines += [text for check, text in CHECKED_LINES.items() if check in passed]
        if any(i.id == "iommu" and i.status == "warn" for i in self.facts.check.items):
            lines.append(CHECKED_IOMMU_LATER)
        for line in lines:
            p.add_text(f'<span style="color:{green}">✔</span> {line}')
        p.add_button("later", "Not now", self._close)
        p.add_button("continue", "Continue", self._checked_continue, default=True)
        p.finish_layout()
        return p

    def _intro_page(self) -> Page:
        p = Page(PAGE_INTRO, INTRO_TITLE, INTRO_TEXT.format(driver=self._driver_name()))
        p.add_button("later", "Not now", self._close)
        p.add_button("continue", "Continue", self._intro_continue, default=True)
        p.finish_layout()
        return p

    def _problem_page(self, name: str, title: str, lines: list[str], text: str = "",
                      recheck: bool = True) -> Page:
        p = Page(name, title, text)
        for line in lines:
            p.add_text(f"•  {line}")
        p.add_button("close", "Back to Home", self._close)
        if recheck:
            p.add_button("recheck", "Check again", self.recheck, default=True)
        p.finish_layout()
        return p

    def _error_page(self, r: StageResult) -> Page:
        return self._problem_page(STAGE_ERROR, ERROR_TITLE, r.problems)

    def _unsupported_page(self, r: StageResult) -> Page:
        return self._problem_page(STAGE_UNSUPPORTED, UNSUPPORTED_TITLE, r.problems, recheck=False)

    def _other_page(self, r: StageResult) -> Page:
        return self._problem_page(STAGE_OTHER, OTHER_TITLE, r.problems, OTHER_TEXT)

    def _firmware_page(self, r: StageResult) -> Page:
        p = Page(STAGE_FIRMWARE, FIRMWARE_TITLE, FIRMWARE_TEXT)
        for problem, fix in zip(r.problems, r.fixes):
            p.add_text(problem, bold=True)
            p.add_text(fix)
        p.add_button("close", "Back to Home", self._close)
        p.add_button("recheck", "Check again", self.recheck, default=True)
        p.finish_layout()
        return p

    def _kargs_page(self, r: StageResult) -> Page:
        p = Page(STAGE_KARGS, KARGS_TITLE)
        if r.missed:
            p.add_text(KARGS_MISSED, bold=True)
        p.add_text(KARGS_TEXT)
        p.add_button("later", "Later", self._close)
        p.add_button("apply", "Apply", lambda: self._run("kargs"), default=True)
        p.finish_layout()
        if self.facts is not None and self.facts.kargs is not None:
            self._log("Startup settings needed: " + " ".join(self.facts.kargs.required))
        return p

    def _password_page(self, name: str, action: str, title: str, text: str, missed_text: str,
                       missed: bool) -> Page:
        p = Page(name, title)
        if missed:
            p.add_text(missed_text, bold=True)
        p.add_text(text)
        first, second = QLineEdit(), QLineEdit()
        for f in (first, second):
            f.setEchoMode(QLineEdit.EchoMode.Password)
            f.setMaxLength(PASSWORD_MAX + 1)
        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("One-time password:", first)
        form.addRow("Type it again:", second)
        p.add_widget(form_widget)
        p.add_text(PASSWORD_WARNING)
        self.password_fields = (first, second)
        p.add_button("later", "Later", self._close)
        p.add_button("continue", "Continue", lambda: self._send_password(action), default=True)
        p.finish_layout()
        return p

    def _guide_page(self, name: str, kind: str) -> Page:
        p = Page(name, GUIDE_TITLE[kind], GUIDE_TEXT)
        self._guide_kind = kind
        self._guide_step = 0
        self._guide_box = QWidget()
        gl = QVBoxLayout(self._guide_box)
        gl.setContentsMargins(0, 0, 0, 0)
        self.guide_image = QSvgWidget()
        self.guide_image.setFixedSize(480, 270)
        gl.addWidget(self.guide_image, alignment=Qt.AlignmentFlag.AlignLeft)
        self.guide_caption = QLabel()
        self.guide_caption.setWordWrap(True)
        f = QFont(self.guide_caption.font())
        f.setBold(True)
        self.guide_caption.setFont(f)
        gl.addWidget(self.guide_caption)
        nav_widget = QWidget()
        nav = QHBoxLayout(nav_widget)
        nav.setContentsMargins(0, 0, 0, 0)
        self.guide_prev, self.guide_next = QPushButton("‹ Previous step"), QPushButton("Next step ›")
        self.guide_prev.clicked.connect(lambda: self._guide_go(-1))
        self.guide_next.clicked.connect(lambda: self._guide_go(1))
        nav.addWidget(self.guide_prev)
        nav.addStretch()
        nav.addWidget(self.guide_next)
        gl.addWidget(nav_widget)
        p.add_widget(self._guide_box)
        self.phone_panel = None
        p.add_widget(self._wait_row())
        p.add_text(GUIDE_MISSED_NOTE)
        p.add_text(REBOOT_NOTE)
        p.add_button("phone", "Show these steps on my phone",
                     lambda: self.toggle_phone_steps(kind))
        p.add_button("later", "Later", self._close)
        p.add_button("reboot", "Restart now", self._reboot, default=True)
        p.finish_layout()
        self._guide_go(0)
        return p

    def _wait_row(self) -> QWidget:
        """How long the blue screen waits; optional, and only for the next start."""
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.wait_box = QSpinBox()
        self.wait_box.setRange(BLUE_SCREEN_WAIT, BLUE_SCREEN_WAIT_MAX)
        self.wait_box.setValue(self._wait)
        self.wait_box.setToolTip(tooltip(WAIT_HELP))
        self.wait_box.valueChanged.connect(self._wait_changed)
        label = QLabel(WAIT_LABEL)
        label.setBuddy(self.wait_box)
        info = self.wait_info = QToolButton()
        info.setText("ⓘ")
        info.setAutoRaise(True)
        info.setToolTip(tooltip(WAIT_HELP))
        info.setAccessibleName("What is this?")
        info.clicked.connect(lambda: QToolTip.showText(
            info.mapToGlobal(QPoint(0, info.height())), info.toolTip(), info))
        for w in (label, self.wait_box, QLabel("seconds"), info):
            rl.addWidget(w)
        rl.addStretch()
        return row

    def _wait_changed(self, seconds: int) -> None:
        self._wait = seconds
        self._guide_go(0)
        if self.phone_panel is not None and not self.phone_panel.isHidden():
            self.show_phone_steps(self._guide_kind)

    def _guide_go(self, delta: int) -> None:
        steps = guide_steps(self._guide_kind, self._wait)
        self._guide_step = max(0, min(len(steps) - 1, self._guide_step + delta))
        n = self._guide_step + 1
        self.guide_image.load(QByteArray(guide_picture(self._guide_kind, n, self._wait)))
        self.guide_caption.setText(f"Step {n} of {len(steps)}: {steps[self._guide_step]}")
        self.guide_prev.setEnabled(n > 1)
        self.guide_next.setEnabled(n < len(steps))

    def guide_position(self) -> tuple[int, int]:
        return self._guide_step + 1, len(GUIDE_STEPS[self._guide_kind])

    def _install_page(self, r: StageResult) -> Page:
        p = Page(STAGE_INSTALL, INSTALL_TITLE, INSTALL_TEXT.format(driver=self._driver_name()))
        self.progress = ProgressPanel()
        self.progress.setVisible(False)
        p.add_widget(self.progress)
        p.add_button("later", "Later", self._close)
        p.add_button("install", "Install", self._start_install, default=True)
        p.finish_layout()
        return p

    def _updates_page(self, found: tuple[int, str] | None) -> Page:
        """``found``: how many updates and how big, as dnf said it."""
        p = Page(PAGE_UPDATES, UPDATES_TITLE, UPDATES_TEXT)
        if found is not None:
            p.add_text(updates_size_text(*found), bold=True)
        p.add_text(UPDATES_AFTER)
        self.progress = ProgressPanel()
        self.progress.setVisible(False)
        p.add_widget(self.progress)
        p.add_button("later", "Later", self._close)
        p.add_button("updates", UPDATES_BUTTON, self._start_updates, default=True)
        p.finish_layout()
        return p

    def _reboot_page(self, name: str, title: str, text: str) -> Page:
        p = Page(name, title, text)
        p.add_text(REBOOT_NOTE)
        p.add_button("later", "Later", self._close)
        p.add_button("reboot", "Restart now", self._reboot, default=True)
        p.finish_layout()
        return p

    def _driver_problem_page(self, r: StageResult) -> Page:
        p = Page(STAGE_DRIVER_PROBLEM, DRIVER_PROBLEM_TITLE,
                 DRIVER_PROBLEM_KERNEL.format(kernel=r.other_kernel) if r.other_kernel
                 else DRIVER_PROBLEM_TEXT)
        for line in r.problems:
            p.add_text(f"•  {line}")
        p.add_text(DRIVER_PROBLEM_HELP)
        p.add_button("diagnostics", "Copy diagnostics", self._copy_diagnostics)
        p.add_button("close", "Back to Home", self._close)
        p.add_button("recheck", "Check again", self.recheck, default=not r.other_kernel)
        if r.other_kernel:
            p.add_button("reboot", "Restart now", self._reboot, default=True)
        p.finish_layout()
        return p

    def _copy_diagnostics(self) -> None:
        self._controller.copy_diagnostics()
        self._set_status(DIAGNOSTICS_COPIED)

    def _finish_page(self, r: StageResult) -> Page:
        st = self.facts.status if self.facts else None
        version = f" (NVIDIA {st.loaded_driver})" if st and st.loaded_driver else ""
        if r.no_card:
            p = Page(STAGE_FINISH, FINISH_TEST_TITLE, FINISH_TEST_TEXT)
        elif r.already_set_up:
            text = FINISH_ALREADY_TEXT.format(version=version)
            if r.via_fortnite:
                text += FINISH_FORTNITE
            if st is not None and st.nvidia_flatpak_sync:
                text += FINISH_FLATPAK_SYNC
            p = Page(STAGE_FINISH, FINISH_ALREADY_TITLE, text)
        else:
            p = Page(STAGE_FINISH, FINISH_SWITCHED_TITLE,
                     FINISH_SWITCHED_TEXT.format(version=version.replace(" (NVIDIA ", " (")))
        self.autostart_box = QCheckBox(CHECKBOX_AUTOSTART)
        self.autostart_box.setChecked(True)
        self.timer_box = QCheckBox(CHECKBOX_TIMER)
        self.timer_box.setChecked(True)
        p.add_widget(self.autostart_box)
        p.add_widget(self.timer_box)
        p.add_button("continue", "Continue", self._confirm_finish, default=True)
        p.finish_layout()
        return p

    def _done_page(self, r: StageResult) -> Page:
        p = Page(STAGE_DONE, DONE_TITLE, FINISH_TEST_TEXT if r.no_card else DONE_TEXT)
        p.add_button("close", "Back to Home", self._close, default=True)
        p.finish_layout()
        return p

    # ---- actions ----------------------------------------------------------------

    def _checked_continue(self) -> None:
        self._checked_ok = True
        self._show(self._intro_page())

    def _intro_continue(self) -> None:
        self._intro_ok = True
        s = self._controller.settings
        if not s.switched_here or self._starting_over():
            s.switched_here = True
            s.setup_complete = False  # it ends with the last page again, which turns everything on
            self._controller.save()
        if self.result is not None:
            self.result.needs_intro = False
            self._show(self._page_for(self.result))

    def _send_password(self, action: str) -> None:
        first, second = (f.text() for f in self.password_fields)
        problem = password_problem(first, second)
        if problem:
            self._set_status(problem)
            return
        stdin = (first + "\n").encode("ascii")
        for f in self.password_fields:
            f.clear()
        first = second = ""
        self._run(action, stdin)

    def _start_install(self) -> None:
        self._run_with_progress("update")

    def _start_updates(self) -> None:
        if self._updates_none:
            self.recheck()
        else:
            self._run_with_progress("fedora-updates")

    def _run_with_progress(self, action: str) -> None:
        if self.progress is not None:
            self.progress.reset()
            self.progress.setVisible(True)
        self._run(action)

    def _confirm_finish(self) -> None:
        self._autostart_choice = self.autostart_box.isChecked()
        self._run("adopt" if self.timer_box.isChecked() else "adopt-no-timer")

    def _reboot(self) -> None:
        self._come_back()
        # Only the two pages about the blue screen have a timeout, and at the default
        # nothing is set. MOK Manager forgets it after one use.
        if self._guide_box is not None and (self._wait != BLUE_SCREEN_WAIT or self._wait_sent):
            self._wait_sent = True
            self._run(f"reboot-wait-{self._wait}")
        else:
            self._run("reboot")

    def _come_back(self) -> None:
        """Open again after the restart, to show the next step."""
        s = self._controller.settings
        if s.setup_complete and not self._controller.autostart_on():
            s.autostart_for_setup = True  # the user had it off; off again afterwards
        s.resume_setup = True
        self._controller.save()
        self._controller.set_autostart(True)

    def _run(self, action: str, stdin: bytes | None = None) -> None:
        if self._action is not None or self._controller.busy():
            self._set_status("Please wait: another driver operation is still running.")
            return
        self._action = action
        self._set_status("Waiting for your password…" if not action.startswith("reboot") else "Restarting…")
        if self.page is not None:
            self.page.set_enabled_buttons(False)
        self.output_view.follow()
        self._log(f"--- {action} ---")
        if not self._controller.run_action(action, stdin):
            self._action = None
            if self.page is not None:
                self.page.set_enabled_buttons(True)
            self._set_status(FAILED_TEXT)

    def _on_output(self, line: str) -> None:
        if self._action is not None:
            self._log(line)
            if self.status_label is not None and self.status_label.text().startswith("Waiting"):
                self._set_status("Working…")

    def _on_progress(self, p) -> None:
        if self._action is not None and self.progress is not None:
            self.progress.on_progress(p)

    def _on_package(self, n: int, of: int) -> None:
        # The driver's steps can have several dnf runs each, so only the updates' one.
        if self._action == "fedora-updates" and self.progress is not None:
            self.progress.on_package(n, of)

    def _on_finished(self, action: str, code: int) -> None:
        if action != self._action:
            return
        self._action = None
        self._log(f"(finished with exit code {code})")
        ok = code in SUCCESS_EXITS
        if (self.progress is not None and action in ("update", "fedora-updates")
                and code not in PKEXEC_CANCELLED_EXITS):
            self.progress.finish(ok, undone=code == EXIT_UNDONE,
                                 stopped=code == EXIT_UPDATES_FIRST)
        if action == "update" and code == EXIT_UPDATES_FIRST:
            self._updates_none = False
            self._show(self._updates_page(self._controller.runner.updates))
            self._come_back()  # the updates need a restart too
            return
        if code in PKEXEC_CANCELLED_EXITS:
            self._set_status(CANCELLED_TEXT)
        elif not ok:
            # Stopped before changing anything: plain words, details stay folded.
            calm = NOTHING_CHANGED_TEXT.get(code) if action == "update" else None
            text = update_failed_text(code, self._controller.runner.left) if action == "update" else None
            if action == "mok-cleanup":
                calm = text = key_in_use_text(code, self._controller.runner.left)
            elif action == "fedora-updates":
                calm = NOTHING_CHANGED_TEXT.get(code)
                text = calm or UPDATES_FAILED
            elif action.startswith("reboot-wait-"):
                text = WAIT_FAILED
            self._set_status(text or FAILED_TEXT)
            self.set_details_visible(calm is None)
            if action == "update" and code == EXIT_UNAVAILABLE:
                # "…and let you know" only works if NV Guardian is running.
                self._controller.set_autostart(True)
        if not ok:
            if self.page is not None:
                self.page.set_enabled_buttons(True)
                for key in ("apply", "install", "updates", "continue", "remove"):
                    if key in self.page.buttons and code not in PKEXEC_CANCELLED_EXITS:
                        self.page.buttons[key].setText(
                            retry_label(code) if action == "update" else "Try again")
            return
        if code == EXIT_REBOOT_REQUIRED and action in RESTART_STAGE_AFTER:
            # The backend said so itself; the running system can't show the change yet.
            st = self.facts.status if self.facts is not None else None
            self.result = StageResult(RESTART_STAGE_AFTER[action])
            self._restart = (self.result.stage, st.boot_id if st is not None else None)
            log.info("setup stage: %s (after %s)", self.result.stage, action)
            self._show(self._page_for(self.result))
            return
        if action == "fedora-updates" and code == EXIT_OK:
            self._updates_none = True
            self.page.set_enabled_buttons(True)
            self.page.buttons["updates"].setText("Check again")
            self.progress.setVisible(False)
            self._set_status(UPDATES_NONE)
            return
        if action.startswith("reboot"):
            self._wait, self._wait_sent = BLUE_SCREEN_WAIT, False
            # A real restart ends this session. The fake backend only moves
            # to the next state, so show it as if the computer had restarted.
            if getattr(getattr(self._controller, "backend", None), "fake", False):
                self.recheck()
            return
        if action in ("adopt", "adopt-no-timer"):
            self._complete()
            return
        if action in OLD_TOOL_ACTIONS.values():
            self._old_tools_left = [t for t in self._old_tools_left
                                    if OLD_TOOL_ACTIONS[t] != action]
            if self._old_tools_left:
                self._run(OLD_TOOL_ACTIONS[self._old_tools_left[0]])
                return
            log.info("old tools removed: %s", ", ".join(self._old_tools_removing))
            self._close()
            self._controller.message.emit(APP_NAME, OLD_TOOL_REMOVED.format(
                tools=" and ".join(self._old_tools_removing)
                + (" were" if len(self._old_tools_removing) > 1 else " was")))
            return
        self.recheck()

    def _complete(self) -> None:
        s = self._controller.settings
        s.setup_complete = True
        s.resume_setup = False
        self._controller.save()
        self._controller.set_autostart(getattr(self, "_autostart_choice", True))
        log.info("setup complete")
        self._first_check = True  # once the last page is closed
        tools = old_tools_present(self.facts.status if self.facts else None)
        if tools:
            self._show(self._old_tool_page(tools))
        else:
            self._close()
        self.completed.emit()

    def _old_tool_page(self, tools: list[str]) -> Page:
        both = len(tools) > 1
        names = " and ".join(tools)
        remove = "Remove them" if both else "Remove it"
        p = Page(PAGE_OLD_TOOL, OLD_TOOL_TITLE_BOTH if both else OLD_TOOL_TITLE.format(tools=names),
                 OLD_TOOL_TEXT.format(tools=names, what=OLD_TOOL_WHAT_BOTH if both
                                      else OLD_TOOL_WHAT[tools[0]]))
        p.add_button("keep", "Keep them" if both else "Keep it", self._close)
        p.add_button("remove", remove,
                     lambda: self._remove_old_tools(tools), default=True)
        p.finish_layout()
        # The details start with what the button does; the log of taking over comes after it.
        files = self.facts.status.old_tool_files if self.facts and self.facts.status else {}
        parts = []
        for tool in tools:
            if files.get(tool):
                parts.append("\n".join([OLD_TOOL_FILES.format(button=remove, tool=tool),
                                        *(f"    {f}" for f in files[tool])]))
            else:
                parts.append(OLD_TOOL_FILES_UNKNOWN.format(tool=tool))
        if self.output_text():
            parts.append(f"{OLD_TOOL_LOG}\n{self.output_text()}")
        self.output_view.show_from_top("\n\n".join(parts))
        return p

    def _remove_old_tools(self, tools: list[str]) -> None:
        """One after the other; the page closes when the last one is done."""
        self._old_tools_removing = list(tools)
        self._old_tools_left = list(tools)
        self._run(OLD_TOOL_ACTIONS[tools[0]])

    # ---- phone -----------------------------------------------------------------------

    def toggle_phone_steps(self, kind: str) -> None:
        if self.phone_panel is not None and not self.phone_panel.isHidden():
            self._hide_phone_steps()
        else:
            self.show_phone_steps(kind)

    def show_phone_steps(self, kind: str) -> QWidget:
        """Replace the pictures with a QR code (or large text) for a phone."""
        if self.phone_panel is not None:
            self.phone_panel.setParent(None)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        text = phone_text(kind, self._wait)
        pix = qr_pixmap(text)
        if pix is not None:
            layout.addWidget(QLabel("Scan this with your phone's camera:"))
            img = QLabel()
            img.setPixmap(pix)
            layout.addWidget(img, alignment=Qt.AlignmentFlag.AlignLeft)
        else:
            layout.addWidget(QLabel("Take a photo of these steps with your phone:"))
            big = QLabel(text)
            big.setWordWrap(True)
            big.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            f = QFont(big.font())
            f.setPointSizeF(f.pointSizeF() * 1.3)
            big.setFont(f)
            layout.addWidget(big)
        panel.setProperty("has_qr", pix is not None)
        self.phone_panel = panel
        if self.page is not None and self._guide_box is not None:
            index = self.page.layout_.indexOf(self._guide_box)
            self.page.layout_.insertWidget(index + 1, panel)
            panel.show()  # added to a visible page: Qt won't show it by itself
            self._guide_box.setVisible(False)
            self.page.buttons["phone"].setText("Back to the pictures")
        return panel

    def _hide_phone_steps(self) -> None:
        if self.phone_panel is not None:
            self.phone_panel.setVisible(False)
        if self._guide_box is not None:
            self._guide_box.setVisible(True)
        if self.page is not None and "phone" in self.page.buttons:
            self.page.buttons["phone"].setText("Show these steps on my phone")

    # ---- page area ---------------------------------------------------------------------

    def _build(self) -> None:
        self.widget = QWidget()
        outer = QVBoxLayout(self.widget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(12)
        self._page_holder = QVBoxLayout()
        outer.addLayout(self._page_holder)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        f = QFont(self.status_label.font())
        f.setBold(True)
        self.status_label.setFont(f)
        self.status_label.setVisible(False)
        outer.addWidget(self.status_label)
        self.details_button = QToolButton()
        self.details_button.setCheckable(True)
        self.details_button.setAutoRaise(True)
        self.details_button.toggled.connect(self.set_details_visible)
        outer.addWidget(self.details_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.output_view = LogView()
        self.output_view.setFixedHeight(200)
        outer.addWidget(self.output_view)
        self.set_details_visible(False)

    def _show(self, page: Page) -> None:
        if self.page is not None:
            self._page_holder.removeWidget(self.page)
            self.page.hide()
            self.page.setParent(None)  # Python owns it now; dropped below
        if page.name not in (STAGE_INSTALL, PAGE_UPDATES):
            self.progress = None
        if page.name not in (STAGE_ENROLL, STAGE_REMOVE_KEY):
            self.password_fields = None
        if page.name not in (STAGE_ENROLL_REBOOT, STAGE_REMOVE_REBOOT):
            self._guide_box = self.wait_box = None
            self.phone_panel = None
        self.page = page
        if "reboot" in page.buttons or page.name == STAGE_FIRMWARE:
            self._come_back()  # also if the user restarts some other way
        self._page_holder.addWidget(page)
        page.show()
        self._set_status("")
        self.page_changed.emit(page.name)

    def _set_status(self, text: str) -> None:
        if self.status_label is None:
            return
        self.status_label.setText(text)
        self.status_label.setVisible(bool(text))

    def _log(self, line: str) -> None:
        if line:
            self.output_view.append_line(line)

    def _close(self) -> None:
        """Leave the assistant (Later / Not now / Back to Home)."""
        if self._first_check:
            self._first_check = False
            self._controller.first_check()
        if self._host is not None:
            self._host.show_page(PAGE_HOME)
        else:
            self.widget.hide()
