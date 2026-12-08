# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""What the backend currently says, and what the tray should show for it.

A ``Snapshot`` is rebuilt from ``nv-guardian-cli`` output on every refresh;
nothing here is cached state of our own. ``None`` for a part means "could
not be read" (missing file, command failed, bad JSON).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from nv_guardian.constants import CHECKING_TEXT, HELD_WARNING_DAYS
from nv_guardian.models import AvailableInfo, CheckResult, StatusInfo

TRAY_OK = "ok"
TRAY_UPDATE = "update"
TRAY_REBOOT = "reboot"
TRAY_WARNING = "warning"
TRAY_BUSY = "busy"
TRAY_STATES = (TRAY_OK, TRAY_UPDATE, TRAY_REBOOT, TRAY_WARNING, TRAY_BUSY)

HELD_SECURITY_TEXT = "Staying on this driver also keeps your kernel from getting security updates."


@dataclass
class Snapshot:
    status: StatusInfo | None = None
    check: CheckResult | None = None
    available: AvailableInfo | None = None
    errors: list[str] = field(default_factory=list)
    # The backend's own text (status/check JSON, available.json), for "Copy diagnostics".
    raw: dict[str, str | None] = field(default_factory=dict)


@dataclass
class TrayState:
    kind: str
    title: str
    details: list[str] = field(default_factory=list)

    def tooltip(self, app_name: str) -> str:
        return "\n".join([app_name, self.title, *self.details])


# Plain-language names for nv-guardian-cli's check ids (the wording rule:
# no internal names on normal screens; the backend's own message goes only in
# "Show details").
CHECK_PROBLEMS = {
    "secure_boot": "Secure Boot is turned off.",
    "tpm": "No TPM security chip was found.",
    "iommu": "Memory protection (IOMMU) is turned off.",
    "lockdown": "Startup settings needed by anti-cheat games are missing.",
    "kexec": "Startup settings needed by anti-cheat games are missing.",
    "kargs": "Startup settings needed by anti-cheat games are missing.",
    "bpf_lsm": "Security monitoring that anti-cheat games rely on is turned off.",
    "unsigned_modules": "An unsigned driver is loaded.",
    "module_signer": "The NVIDIA driver in use isn't signed by Universal Blue.",
    "foreign_mok": "An old security key that anti-cheat games reject is still installed.",
    "akmod_installed": "The old RPM Fusion NVIDIA driver is still installed.",
    "gpu_blacklist": "Another graphics driver could take over the NVIDIA card.",
    "flatpak_runtime": "Flatpak games can't use the NVIDIA driver yet.",
}
CHECK_NAMES = {
    "secure_boot": "Secure Boot",
    "tpm": "TPM security chip",
    "iommu": "Memory protection (IOMMU)",
    "lockdown": "Core system protected from tampering",
    "kexec": "Running system can't be swapped out",
    "kargs": "Startup settings for anti-cheat",
    "bpf_lsm": "Security monitoring for anti-cheat",
    "unsigned_modules": "Only signed drivers loaded",
    "module_signer": "NVIDIA driver signed by Universal Blue",
    "foreign_mok": "No rejected security keys installed",
    "akmod_installed": "No RPM Fusion driver installed",
    "gpu_blacklist": "Other graphics drivers kept off the NVIDIA card",
    "flatpak_runtime": "Flatpak graphics runtime matches your driver",
}
# The technical names, shown only under "Show details".
CHECK_TECHNICAL = {
    "secure_boot": "Secure Boot",
    "tpm": "TPM 2.0",
    "iommu": "IOMMU",
    "lockdown": "kernel lockdown (integrity mode)",
    "kexec": "kexec disabled (kexec_load_disabled)",
    "kargs": "EAC kernel arguments",
    "bpf_lsm": "BPF LSM (Linux Security Module)",
    "unsigned_modules": "no unsigned kernel modules (taint flag E)",
    "module_signer": "out-of-tree module signer",
    "foreign_mok": "enrolled MOKs",
    "akmod_installed": "akmod-nvidia (RPM Fusion)",
    "gpu_blacklist": "nouveau / nova_core blacklist",
    "flatpak_runtime": "Flatpak GL/GL32 NVIDIA runtimes (org.freedesktop.Platform.GL.nvidia-*)",
}
UNKNOWN_PROBLEM = "A readiness check failed."
NO_STATUS = "Couldn't read the driver status."
NO_CHECK = "Couldn't run the readiness check."
DRIVER_NOT_INSTALLED = "The NVIDIA driver isn't installed."
DRIVER_NOT_RUNNING = "The signed NVIDIA driver is installed, but it didn't start."
KEY_NOT_ENROLLED = "The Universal Blue security key isn't installed yet."
TEST_COMPUTER = "Test computer without an NVIDIA card"
CHECK_FAILED = "Couldn't check for driver updates. NV Guardian will try again later."
CANT_VERIFY = ("NV Guardian couldn't confirm that new drivers are genuine. NV Guardian itself may "
               "need an update.")


RECOVERED = ("The last driver update was interrupted, for example by a power cut. NV Guardian put "
             "your previous driver back. You can start the update again whenever you like.")
UNFINISHED = ("The last driver update didn't finish, so your NVIDIA driver may not work. Repairing "
              "finishes the update.")
UNFINISHED_NOTE = ("The last driver update didn't finish. Your NVIDIA driver may not work until it's "
                   "repaired.")
BASIC_DRIVER = ("The last driver update didn't finish and couldn't be undone. For now, your computer uses "
                "Fedora's basic graphics driver: it's slower, and games may not run. Connect to the "
                "internet, then repair it.")
BASIC_DRIVER_NOTE = ("The last driver update didn't finish. For now, your computer uses Fedora's basic "
                     "graphics driver, so games may not run. Connect to the internet and click Repair now.")
NEEDS_REPAIR = "Driver update needs repair"
INTERRUPTED_TITLE = "Driver update interrupted"
DRIVER_REPAIR_TITLE = "NVIDIA driver needs repair"


def needs_repair(st: StatusInfo | None) -> bool:
    """An update was cut off, and the previous driver isn't completely back."""
    return st is not None and bool(st.recovery) and st.recovery != "restored"


def on_basic_driver(st: StatusInfo | None) -> bool:
    """The NVIDIA driver couldn't be put back, and nouveau starts until the next update."""
    return st is not None and st.recovery == "nouveau"


def repair_label(av: AvailableInfo | None) -> str:
    """The one button for it: the repair ends with the available update."""
    if av is not None and av.has_update and av.available_driver:
        return f"Repair and update to {av.available_driver}"
    return "Repair now"


def recovery_text(st: StatusInfo | None) -> str:
    """What happened to an update that was cut off, or ""."""
    if st is None or not st.recovery:
        return ""
    if on_basic_driver(st):
        return BASIC_DRIVER
    return UNFINISHED if needs_repair(st) else RECOVERED


def recovery_note(st: StatusInfo | None) -> tuple[str, str]:
    """The same as a notification: title and text."""
    if on_basic_driver(st):
        return DRIVER_REPAIR_TITLE, BASIC_DRIVER_NOTE
    if needs_repair(st):
        # "incomplete" can also follow an update that failed without being cut off.
        return (INTERRUPTED_TITLE if st.recovery == "unfinished" else DRIVER_REPAIR_TITLE), UNFINISHED_NOTE
    return INTERRUPTED_TITLE, recovery_text(st)


RUN_RUNNING = "running"


def run_note(st: StatusInfo) -> tuple[str, str]:
    """How an update ended that went on without NV Guardian: title and text, or ("", "")."""
    first = st.last_run_kind == "install"
    what = "driver installation" if first else "driver update"
    again = ("Open Setup to try again." if first else
             "You can start the update again whenever you like.")
    driver = f"NVIDIA driver {st.last_run_driver}" if st.last_run_driver else "The new NVIDIA driver"
    if st.last_run == RUN_RUNNING:
        return (f"{what.capitalize()} still running",
                f"The {what} is still running. Please don't turn off your computer. NV Guardian "
                "tells you when it's done.")
    if st.last_run == "installed":
        return (f"{what.capitalize()} finished",
                f"The {what} finished while NV Guardian was closed. {driver} is installed."
                + (" Restart your computer to use it." if st.reboot_required else ""))
    if st.last_run == "undone":
        return (f"{what.capitalize()} didn't work",
                f"The last {what} didn't work, so NV Guardian put everything back the way it was. {again}")
    if st.last_run == "unchanged":
        return (f"{what.capitalize()} stopped",
                f"The last {what} stopped before anything was changed. {again}")
    if st.last_run in ("failed", "interrupted"):
        return (f"{what.capitalize()} didn't finish",
                f"The last {what} didn't finish, so your NVIDIA driver may not work. "
                + ("Open Setup to finish it." if first else "Install the update again to finish it."))
    return "", ""


def no_card_expected(st: StatusInfo) -> bool:
    """A test machine (TEST_NO_GPU=1) without a card: the driver can't start there."""
    return st.test_no_gpu and st.nvidia_gpu is not True


def is_test_computer(st: StatusInfo | None) -> bool:
    """Test mode, and really no NVIDIA driver running: nothing may claim otherwise."""
    return st is not None and no_card_expected(st) and not st.loaded_driver


def signed_driver_installed(st: StatusInfo) -> bool:
    return "ublue" in (st.installed_signer or "").lower()


def driver_on_test_computer(st: StatusInfo) -> str:
    """The driver half of every line about a test computer."""
    if signed_driver_installed(st):
        return "The driver is installed but not running"
    return "The signed NVIDIA driver isn't installed"


def driver_not_running(st: StatusInfo | None) -> bool:
    """The signed driver is installed and no restart is pending, but it isn't loaded."""
    return (st is not None and signed_driver_installed(st)
            and not st.loaded_driver and not st.reboot_required and not no_card_expected(st))


def driver_not_installed(st: StatusInfo | None) -> bool:
    """A card, but no NVIDIA driver of any kind: Fedora's basic driver runs it."""
    return (st is not None and not st.loaded_driver and not st.installed_driver
            and st.nvidia_packages is False and not no_card_expected(st))


def nothing_set_up(st: StatusInfo | None) -> bool:
    """Setup hasn't changed anything yet."""
    return (st is not None and not signed_driver_installed(st) and not st.managed_driver
            and not (st.kargs_requested_boot or st.enroll_requested_boot or st.delete_requested_boot))


def setup_problems(snap: Snapshot) -> list[str]:
    """Reasons the system isn't ready (from status/check), as plain user-facing lines."""
    problems: list[str] = []
    if snap.status is None:
        problems.append(NO_STATUS)
    if driver_not_installed(snap.status):
        problems.append(DRIVER_NOT_INSTALLED)
    if snap.check is None:
        problems.append(NO_CHECK)
    else:
        for item in snap.check.failures:
            text = CHECK_PROBLEMS.get(item.id, UNKNOWN_PROBLEM)
            if text not in problems:
                problems.append(text)
    if driver_not_running(snap.status):
        problems.append(DRIVER_NOT_RUNNING)
    if snap.status is not None and snap.status.ublue_key_enrolled is False:
        problems.append(KEY_NOT_ENROLLED)
    return problems


def home_fix_label(snap: Snapshot) -> str:
    """Home's button for the problems it lists; it opens Setup, which knows the next step."""
    problems = [p for p in setup_problems(snap) if p not in (NO_STATUS, NO_CHECK)]
    if not problems:
        return ""
    if problems == [CHECK_PROBLEMS["foreign_mok"]]:
        return "Remove the key"
    if problems == [DRIVER_NOT_RUNNING]:
        return "Show what to do"
    return "Set up" if nothing_set_up(snap.status) else "Finish setup"


def derive_tray_state(snap: Snapshot, *, busy: bool = False, checking: bool = False,
                      skipped: bool = False) -> TrayState:
    """Priority: checking > busy > repair > reboot > setup problems > update > update-check error > ok."""
    if checking:
        return TrayState(TRAY_BUSY, CHECKING_TEXT)
    if busy:
        return TrayState(TRAY_BUSY, "Working…")

    st, av = snap.status, snap.available
    if needs_repair(st):  # a restart wouldn't help
        return TrayState(TRAY_WARNING, f"{NEEDS_REPAIR}.", [recovery_text(st)])
    if st is not None and st.reboot_required:
        return TrayState(TRAY_REBOOT, "Restart your computer to finish the driver update.")

    problems = setup_problems(snap)
    if problems:
        return TrayState(TRAY_WARNING, "Your system isn't fully set up for anti-cheat games.",
                         problems)

    if av is not None and av.has_update and not skipped:
        return TrayState(TRAY_UPDATE, update_headline(av),
                         [SYSTEM_UPDATE_TEXT] if driver_changes(av) and includes_system_update(av) else [])

    if av is None:  # not a problem, so no red dot
        return TrayState(TRAY_OK, "NV Guardian hasn't checked for driver updates yet.",
                         ["Use “Check for updates”."])
    if av.error or av.unverified:
        details = ([f"Last successful check: {friendly_time(av.last_success_at)}"]
                   if av.last_success_at else [])
        return TrayState(TRAY_WARNING, CANT_VERIFY if av.unverified else CHECK_FAILED, details)

    details = []
    if st is not None and st.loaded_driver:
        details.append(f"Driver {st.loaded_driver}")
    if is_test_computer(st):
        details.append(f"{TEST_COMPUTER}. {driver_on_test_computer(st)}.")
    if av.checked_at:
        details.append(f"Last checked {friendly_time(av.checked_at)}")
    if av.has_update and skipped:
        details.append(f"Skipped: {update_headline(av)}")
    return TrayState(TRAY_OK, "Up to date." if not av.has_update else "Update skipped.", details)


def friendly_time(iso: str | None) -> str:
    """'2026-12-06T08:00:00-05:00' -> 'Dec 6, 2026, 08:00' (local time); raw text if unparsable."""
    if not iso:
        return "never"
    try:
        when = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    if when.tzinfo is not None:
        when = when.astimezone()
    return f"{when:%b} {when.day}, {when:%Y, %H:%M}"


SYSTEM_UPDATE_TEXT = "Includes a Linux system update."


def driver_changes(av: AvailableInfo) -> bool:
    return bool(av.available_driver) and av.available_driver != av.current_driver


def includes_system_update(av: AvailableInfo) -> bool:
    """The update brings a new kernel. Unknown current kernel counts as yes."""
    return bool(av.available_kernel) and av.available_kernel != av.current_kernel


def update_headline(av: AvailableInfo) -> str:
    """Plain words, no raw kernel string (those are under "Show details")."""
    if driver_changes(av) or not includes_system_update(av):
        return f"NVIDIA {av.available_driver} is available."
    return f"A Linux system update for your NVIDIA {av.available_driver} driver is available."


def update_summary(av: AvailableInfo) -> str:
    text = update_headline(av)
    if driver_changes(av) and includes_system_update(av):
        text += " " + SYSTEM_UPDATE_TEXT
    return text


def popup_text(av: AvailableInfo) -> str:
    text = update_summary(av)
    if av.held_days is not None and av.held_days >= HELD_WARNING_DAYS:
        text += " " + HELD_SECURITY_TEXT
    return text


# ---- the one-line summary at the top of Home -------------------------------------

MARK_OK, MARK_WARN, MARK_FAIL = "✔", "⚠", "✘"


def home_status_line(snap: Snapshot, *, skipped: bool = False) -> tuple[str, str]:
    """(mark, text), e.g. ("✔", "Ready for anti-cheat games · Driver is up to date").

    The mark is the worst of the two halves: ✘ when games won't work, ⚠ when
    something wants attention (warnings, update, restart, failed check)."""
    ck, st, av = snap.check, snap.status, snap.available
    if needs_repair(st):
        return MARK_FAIL, f"Not ready for anti-cheat games · {NEEDS_REPAIR}"
    if is_test_computer(st):
        # Never "ready for games" or "up to date" here: no driver is running.
        return MARK_WARN, f"{TEST_COMPUTER} · " + (
            "Restart to finish the driver update" if st.reboot_required else driver_on_test_computer(st))
    overall = ck.overall if ck is not None else None
    games, mark = {
        "pass": ("Ready for anti-cheat games", MARK_OK),
        "warn": ("Ready for anti-cheat games, with warnings", MARK_WARN),
        "fail": ("Not ready for anti-cheat games yet", MARK_FAIL),
    }.get(overall or "", ("Game compatibility unknown", MARK_WARN))
    stopped, absent = driver_not_running(st), driver_not_installed(st)
    if st is not None and (stopped or absent or st.ublue_key_enrolled is False):
        games, mark = "Not ready for anti-cheat games yet", MARK_FAIL

    attention = True
    if st is not None and st.reboot_required:
        driver = "Restart to finish the driver update"
    elif absent:
        driver = "The NVIDIA driver isn't installed"
    elif stopped:
        driver = "The NVIDIA driver didn't start"
    elif av is not None and av.has_update and not skipped:
        driver = "Driver update available"
    elif av is None:
        driver = "Not checked for updates yet"
    elif av.unverified:
        driver = "Couldn't confirm new drivers are genuine"
    elif av.error:
        driver = "Couldn't check for updates"
    elif av.has_update:
        driver, attention = "Driver update skipped", False
    else:
        driver, attention = "Driver is up to date", False
    if attention and mark == MARK_OK:
        mark = MARK_WARN
    return mark, f"{games} · {driver}"
