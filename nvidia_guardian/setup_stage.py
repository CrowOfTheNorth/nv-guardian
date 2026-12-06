# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Which setup step this computer is on, derived from real state only.

``derive_stage`` looks at ``signed-nvidia status/check/kargs --json`` and
the GPU/Atomic probe, and returns the first step that isn't done, in the
plan's order (Phase 3):

    unsupported / error → firmware → startup settings (kargs) → security key
    → install driver → remove old key → anything else failing → finish

Nothing is remembered between runs except ``setup_complete`` (the user saw
and confirmed the final screen once). "Reboot to finish" versus "the change
didn't take" comes from signed-nvidia's record of the boot in which each
change was queued (``requested_in_boot``) compared with the current boot.
Never repeat a step that's already done: each test below looks at the
actual system, not at what the wizard did before.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from nvidia_guardian.models import CheckResult, KargsInfo, StatusInfo
from nvidia_guardian.probe import SystemFacts
from nvidia_guardian.snapshot import CHECK_PROBLEMS, UNKNOWN_PROBLEM

STAGE_ERROR = "error"
STAGE_UNSUPPORTED = "unsupported"
STAGE_FIRMWARE = "firmware"
STAGE_KARGS = "kargs"
STAGE_KARGS_REBOOT = "kargs-reboot"
STAGE_ENROLL = "enroll"
STAGE_ENROLL_REBOOT = "enroll-reboot"
STAGE_INSTALL = "install"
STAGE_INSTALL_REBOOT = "install-reboot"
STAGE_REMOVE_KEY = "remove-key"
STAGE_REMOVE_REBOOT = "remove-reboot"
STAGE_OTHER = "other"
STAGE_FINISH = "finish"   # everything works; confirm autostart + daily check (adopt)
STAGE_DONE = "done"       # everything works and the user already confirmed

# Stages that are part of switching drivers: the "What will happen" intro
# is shown before the first of these.
SWITCH_STAGES = (STAGE_KARGS, STAGE_ENROLL, STAGE_INSTALL, STAGE_REMOVE_KEY)
FIRMWARE_CHECKS = ("secure_boot", "tpm", "iommu")

UB_SIGNER = "ublue"

FIRMWARE_HELP = {
    "secure_boot": "Turn on Secure Boot in your computer's firmware (BIOS/UEFI) settings. "
                   "It's usually under Boot or Security.",
    "tpm": "Turn on the TPM security chip in the firmware settings. It may be called "
           "fTPM (AMD), PTT (Intel) or Security Device.",
    "iommu": "Turn on IOMMU in the firmware settings. It may be called VT-d (Intel) or "
             "AMD-Vi / SVM (AMD).",
}


@dataclass
class SetupFacts:
    status: StatusInfo | None
    check: CheckResult | None
    kargs: KargsInfo | None
    system: SystemFacts


@dataclass
class StageResult:
    stage: str
    missed: bool = False                  # a reboot happened but the change didn't take
    problems: list[str] = field(default_factory=list)   # plain lines for the page
    fixes: list[str] = field(default_factory=list)      # plain "how to fix" lines
    already_set_up: bool = False          # FINISH reached without switching drivers here
    via_fortnite: bool = False
    # Show "What will happen" first: the driver itself is being switched and
    # the user hasn't seen that screen yet.
    needs_intro: bool = False


def _signed_by_ublue(signer: str | None) -> bool:
    return bool(signer) and UB_SIGNER in signer.lower()


def _failed(check: CheckResult, ids) -> list[str]:
    return [i.id for i in check.failures if i.id in ids]


def _same_boot(requested: str | None, current: str | None) -> bool:
    return bool(requested) and requested == current


def _rebooted_since(requested: str | None, current: str | None) -> bool:
    return bool(requested) and bool(current) and requested != current


def _queued(pending: bool | None, requested: str | None, current: str | None) -> bool:
    """A key request is waiting for the blue screen. Only root can read the
    request itself, so "unknown" counts when we queued one in this boot."""
    return bool(pending) or (pending is None and _same_boot(requested, current))


DRIVER_RPMFUSION, DRIVER_NVIDIA, DRIVER_NOUVEAU = "rpmfusion", "nvidia", "nouveau"


def current_driver(st: StatusInfo | None) -> str:
    """The driver that setup is about to replace."""
    if st is not None and st.akmod_installed:
        return DRIVER_RPMFUSION
    if st is None or st.nvidia_packages or st.installed_driver or st.loaded_driver:
        return DRIVER_NVIDIA
    return DRIVER_NOUVEAU


INTRO_STAGES = (STAGE_KARGS, STAGE_ENROLL, STAGE_INSTALL)


def driver_is_ublue(st: StatusInfo) -> bool:
    """Installed and running nvidia module both signed by Universal Blue."""
    return _signed_by_ublue(st.installed_signer) and _signed_by_ublue(st.module_signer)


def derive_stage(facts: SetupFacts, *, setup_complete: bool = False,
                 switched_here: bool = False) -> StageResult:
    result = _derive(facts, setup_complete=setup_complete, switched_here=switched_here)
    st = facts.status
    if (result.stage in INTRO_STAGES and not switched_here and st is not None
            and not driver_is_ublue(st)):
        result.needs_intro = True
    return result


def _derive(facts: SetupFacts, *, setup_complete: bool = False,
                 switched_here: bool = False) -> StageResult:
    """``switched_here``: the user went through the driver switch in this
    wizard (only changes the wording of the final screen)."""
    sysf = facts.system
    nv = sysf.nvidia_gpus
    if sysf.atomic:
        return StageResult(STAGE_UNSUPPORTED, problems=[
            "This is an Atomic edition of Fedora (Silverblue, Kinoite, Bazzite…). "
            "Those get the signed driver from their own system image, so NV Guardian isn't needed."])
    # A test machine (signed-nvidia's TEST_NO_GPU=1) may have no NVIDIA card.
    test_no_gpu = facts.status is not None and facts.status.test_no_gpu
    if sysf.lspci_ok and not nv and not test_no_gpu:
        return StageResult(STAGE_UNSUPPORTED, problems=["No NVIDIA graphics card was found."])
    if nv and all(g.supported is False for g in nv):
        names = ", ".join(g.name for g in nv)
        return StageResult(STAGE_UNSUPPORTED, problems=[
            f"Your graphics card ({names}) is too old for the signed open NVIDIA driver. "
            "It needs a GeForce GTX 16-series, RTX 20-series or newer."])

    st, ck = facts.status, facts.check
    if st is None or ck is None:
        return StageResult(STAGE_ERROR, problems=[
            "NV Guardian couldn't read your driver status. Make sure signed-nvidia is installed."])

    # 1. Firmware settings: only the user can fix these, in the BIOS/UEFI.
    fw = _failed(ck, FIRMWARE_CHECKS)
    if fw:
        return StageResult(STAGE_FIRMWARE, problems=[CHECK_PROBLEMS[i] for i in fw],
                           fixes=[FIRMWARE_HELP[i] for i in fw])

    # 2. Startup settings (kernel arguments).
    missing = facts.kargs.running_missing if facts.kargs is not None else []
    if missing or _failed(ck, ("kargs",)):
        if _same_boot(st.kargs_requested_boot, st.boot_id):
            return StageResult(STAGE_KARGS_REBOOT)
        return StageResult(STAGE_KARGS, missed=_rebooted_since(st.kargs_requested_boot, st.boot_id))

    # 3. Universal Blue security key.
    if not st.ublue_key_enrolled:
        if _rebooted_since(st.enroll_requested_boot, st.boot_id):
            return StageResult(STAGE_ENROLL, missed=True)
        if _queued(st.ublue_key_pending, st.enroll_requested_boot, st.boot_id):
            return StageResult(STAGE_ENROLL_REBOOT)
        return StageResult(STAGE_ENROLL)

    # 4. The driver itself: installed, running, and RPM Fusion's gone.
    installed_ok = _signed_by_ublue(st.installed_signer)
    running_ok = _signed_by_ublue(st.module_signer)
    if st.reboot_required or (installed_ok and not running_ok and not st.akmod_installed):
        return StageResult(STAGE_INSTALL_REBOOT)
    if not (installed_ok and running_ok) or st.akmod_installed:
        return StageResult(STAGE_INSTALL)

    # 5. Old security keys that anti-cheat rejects.
    if st.akmods_mok_enrolled or st.foreign_moks or _failed(ck, ("foreign_mok",)):
        if (_same_boot(st.delete_requested_boot, st.boot_id)
                and _queued(st.mok_delete_pending, st.delete_requested_boot, st.boot_id)):
            return StageResult(STAGE_REMOVE_REBOOT)
        return StageResult(STAGE_REMOVE_KEY,
                           missed=_rebooted_since(st.delete_requested_boot, st.boot_id))

    # 6. Anything else still failing.
    rest = [i for i in ck.failures if i.id not in FIRMWARE_CHECKS + ("kargs",)]
    if rest:
        problems: list[str] = []
        for i in rest:
            text = CHECK_PROBLEMS.get(i.id, UNKNOWN_PROBLEM)
            if text not in problems:
                problems.append(text)
        return StageResult(STAGE_OTHER, problems=problems)

    if setup_complete:
        return StageResult(STAGE_DONE)
    return StageResult(STAGE_FINISH, already_set_up=not switched_here,
                       via_fortnite=bool(st.fortnite_on_linux))
