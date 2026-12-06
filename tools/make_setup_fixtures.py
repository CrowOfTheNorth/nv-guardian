#!/usr/bin/python3
"""Write the setup-assistant fixtures under ``tests/fixtures/setup-*``.

Each fixture is a fake machine for ``--fake-backend``. ``after-<action>[-N]/``
folders hold the state the fake helper switches to after that action
succeeds (see ``nvidia_guardian/fake_helper.py``); "reboot" moves the fake
machine to a new boot. Re-run after changing a scenario:

    /usr/bin/python3 tools/make_setup_fixtures.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"

KERNEL = "7.3.6-300.fc45.x86_64"
DRIVER = "620.85.02"
EAC_ARGS = ["lockdown=integrity", "sysctl.kernel.kexec_load_disabled=1",
            "iommu.passthrough=0", "intel_iommu=on"]
GTX_1080 = ("01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GP104 "
            "[GeForce GTX 1080] [10de:1b80] (rev a1)\n")

CHECK_MESSAGES = {
    "secure_boot": "Secure Boot enabled",
    "tpm": "TPM 2.0 present",
    "iommu": "IOMMU active",
    "lockdown": "Kernel lockdown: none [integrity] confidentiality",
    "kexec": "kexec disabled",
    "bpf_lsm": "BPF LSM active",
    "unsigned_modules": "no unsigned modules loaded",
    "module_signer": "out-of-tree modules signed by trusted keys: nvidia (ublue kernel)",
    "foreign_mok": "only Fedora and Universal Blue MOKs are enrolled",
    "akmod_installed": "akmod-nvidia (RPM Fusion) not installed",
    "gpu_blacklist": "nouveau and nova_core are blacklisted and not loaded",
    "kargs": "EAC kernel arguments present",
}
FAIL_MESSAGES = {
    "secure_boot": ("Secure Boot is disabled", "enable Secure Boot in firmware setup"),
    "iommu": ("IOMMU not active", "enable VT-d / AMD-Vi in firmware setup"),
    "module_signer": ("nvidia is signed by akmods local key, not a trusted key",
                      "sudo signed-nvidia update"),
    "foreign_mok": ("self-enrolled MOK found: akmods local key",
                    "sudo signed-nvidia mok-cleanup"),
    "akmod_installed": ("akmod-nvidia (RPM Fusion) is installed", "sudo signed-nvidia update"),
    "kargs": ("missing kernel arguments: " + " ".join(EAC_ARGS),
              "sudo signed-nvidia kargs --apply"),
}


def status(boot: str, **changes) -> dict:
    """Universal Blue driver, key enrolled, everything done; ``changes`` override."""
    s = {
        "version": "0.2.0", "root": False, "fedora_release": "45",
        "image": "ghcr.io/ublue-os/akmods-nvidia-open:main-45",
        "running_kernel": KERNEL, "loaded_driver": DRIVER, "module_signer": "ublue kernel",
        "installed_kmod": {"driver": DRIVER, "kernel": KERNEL, "signer": "ublue kernel"},
        "managed_kernel": KERNEL, "managed_driver": DRIVER, "image_digest": "sha256:dd72",
        "last_update": "2026-11-30T10:00:00-05:00", "reboot_required": False,
        "kernel_mismatch": False, "driver_library_mismatch": False,
        "check_timer": "enabled", "auto_update_timer": "not installed", "update_hold": False,
        "secure_boot": True, "ublue_key_enrolled": True, "ublue_key_pending": False,
        "akmods_mok_enrolled": False, "foreign_moks": [], "mok_delete_pending": False,
        "akmod_installed": False, "fortnite_on_linux": False,
        "boot_id": boot, "requested_in_boot": {"enroll": None, "delete": None, "kargs": None},
    }
    req = changes.pop("requested", {})
    s.update(changes)
    s["requested_in_boot"] = {**s["requested_in_boot"], **req}
    return s


def rpmfusion(boot: str, **changes) -> dict:
    """RPM Fusion akmod driver signed by the local akmods key."""
    base = dict(module_signer="akmods local key", installed_kmod={}, managed_kernel=None,
                managed_driver=None, image_digest=None, last_update=None,
                check_timer="disabled", ublue_key_enrolled=False, akmods_mok_enrolled=True,
                foreign_moks=["akmods local key"], akmod_installed=True)
    base.update(changes)
    return status(boot, **base)


def check(*failing: str) -> dict:
    items = []
    for cid, msg in CHECK_MESSAGES.items():
        if cid in failing:
            m, hint = FAIL_MESSAGES[cid]
            items.append({"id": cid, "status": "fail", "message": m, "fix_hint": hint})
        else:
            items.append({"id": cid, "status": "pass", "message": msg, "fix_hint": None})
    return {"version": "0.2.0", "kernel": KERNEL, "overall": "fail" if failing else "pass",
            "fails": len(failing), "warns": 0, "checks": items}


def kargs(missing: bool) -> dict:
    return {"required": EAC_ARGS, "running_missing": EAC_ARGS if missing else [],
            "kernels": None, "boot_entries_ok": None, "reboot_required": False, "applied": False}


def write_state(d: Path, st: dict, ck: dict, kg: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    for name, data in (("status", st), ("check", ck), ("kargs", kg)):
        (d / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def write_action(d: Path, action: str, lines: list[str], code: int = 0) -> None:
    (d / f"{action}.out").write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    (d / f"{action}.exit").write_text(f"{code}\n", encoding="utf-8")


def actions(d: Path) -> None:
    """Helper outputs used across the setup fixtures."""
    write_action(d, "kargs", [
        "adding kernel arguments to every boot entry: " + " ".join(EAC_ARGS),
        "grubby --update-kernel=ALL --args=...", "done; reboot to apply"], 20)
    write_action(d, "setup", [
        "verifying the Universal Blue signing key", "queued the Universal Blue key for enrollment",
        "reboot and enroll it in the blue MOK screen"], 20)
    write_action(d, "update", [
        "@@PROGRESS 1 5 Checking for the signed driver",
        "image ghcr.io/ublue-os/akmods-nvidia-open:main-45 digest sha256:dd72",
        "@@PROGRESS 2 5 Downloading the signed driver",
        "@@PROGRESS 3 5 Verifying signatures",
        "@@PROGRESS 4 5 Installing the signed driver",
        "removing akmod-nvidia", "installing kmod-nvidia " + DRIVER,
        "@@PROGRESS 5 5 Finishing up", "reboot required"], 20)
    write_action(d, "mok-cleanup", [
        "queued deletion of: akmods local key", "reboot and delete it in the blue MOK screen"], 20)
    write_action(d, "adopt", [
        "recording driver " + DRIVER, "enabled signed-nvidia-check.timer"], 0)
    write_action(d, "adopt-no-timer", ["recording driver " + DRIVER], 0)
    write_action(d, "reboot", ["[FAKE BACKEND] (pretending to restart: the next state loads)"], 0)


def fixture(name: str) -> Path:
    d = OUT / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    actions(d)
    return d


def main() -> None:
    # 1. Fresh RPM Fusion install, the whole switch, one state per step.
    d = fixture("setup-fresh")
    all_fail = ("kargs", "module_signer", "foreign_mok", "akmod_installed")
    write_state(d, rpmfusion("boot-1"), check(*all_fail), kargs(True))
    write_state(d / "after-kargs", rpmfusion("boot-1", requested={"kargs": "boot-1"}),
                check(*all_fail), kargs(True))
    after_kargs = ("module_signer", "foreign_mok", "akmod_installed")
    write_state(d / "after-reboot-1", rpmfusion("boot-2", requested={"kargs": "boot-1"}),
                check(*after_kargs), kargs(False))
    req2 = {"kargs": "boot-1", "enroll": "boot-2"}
    write_state(d / "after-setup", rpmfusion("boot-2", ublue_key_pending=True, requested=req2),
                check(*after_kargs), kargs(False))
    write_state(d / "after-reboot-2", rpmfusion("boot-3", ublue_key_enrolled=True,
                                                 requested=req2),
                check(*after_kargs), kargs(False))
    installed = dict(installed_kmod={"driver": DRIVER, "kernel": KERNEL, "signer": "ublue kernel"},
                     managed_kernel=KERNEL, managed_driver=DRIVER, akmod_installed=False,
                     ublue_key_enrolled=True)
    write_state(d / "after-update", rpmfusion("boot-3", reboot_required=True, requested=req2,
                                               **installed),
                check("module_signer", "foreign_mok"), kargs(False))
    ub = dict(installed, module_signer="ublue kernel")
    write_state(d / "after-reboot-3", rpmfusion("boot-4", requested=req2, **ub),
                check("foreign_mok"), kargs(False))
    req4 = {**req2, "delete": "boot-4"}
    write_state(d / "after-mok-cleanup", rpmfusion("boot-4", mok_delete_pending=True,
                                                    requested=req4, **ub),
                check("foreign_mok"), kargs(False))
    write_state(d / "after-reboot-4", status("boot-5", check_timer="disabled", requested=req4),
                check(), kargs(False))
    write_state(d / "after-adopt", status("boot-5", requested=req4), check(), kargs(False))

    # 2. The blue screen was missed after setup (rebooted, key not enrolled).
    d = fixture("setup-key-missed")
    req = {"kargs": "boot-1", "enroll": "boot-2"}
    write_state(d, rpmfusion("boot-3", requested=req),
                check("module_signer", "foreign_mok", "akmod_installed"), kargs(False))
    write_state(d / "after-setup", rpmfusion("boot-3", ublue_key_pending=True,
                                             requested={**req, "enroll": "boot-3"}),
                check("module_signer", "foreign_mok", "akmod_installed"), kargs(False))

    # 3. Universal Blue driver already running, old akmods key still enrolled.
    d = fixture("setup-remove-key")
    write_state(d, status("boot-1", akmods_mok_enrolled=True, foreign_moks=["akmods local key"]),
                check("foreign_mok"), kargs(False))
    write_state(d / "after-mok-cleanup",
                status("boot-1", akmods_mok_enrolled=True, foreign_moks=["akmods local key"],
                       mok_delete_pending=True, requested={"delete": "boot-1"}),
                check("foreign_mok"), kargs(False))
    write_state(d / "after-reboot-1", status("boot-2", requested={"delete": "boot-1"}),
                check(), kargs(False))

    # 4./5. Already set up: by fortnite-on-linux, or by signed-nvidia itself.
    d = fixture("setup-already-fortnite")
    write_state(d, status("boot-1", fortnite_on_linux=True, check_timer="not installed",
                          managed_driver=None, managed_kernel=None),
                check(), kargs(False))
    write_state(d / "after-adopt", status("boot-1", fortnite_on_linux=True), check(), kargs(False))
    d = fixture("setup-already-signed-nvidia")
    write_state(d, status("boot-1"), check(), kargs(False))

    # 6. Pre-Turing GPU.
    d = fixture("setup-unsupported-gpu")
    write_state(d, rpmfusion("boot-1"), check("kargs", "module_signer", "foreign_mok",
                                              "akmod_installed"), kargs(True))
    (d / "lspci.txt").write_text(GTX_1080, encoding="utf-8")

    # 7. Firmware settings off; only the user can fix these.
    d = fixture("setup-firmware")
    write_state(d, rpmfusion("boot-1", secure_boot=False),
                check("secure_boot", "iommu", "kargs", "module_signer", "foreign_mok",
                      "akmod_installed"), kargs(True))

    # 8. Atomic Fedora (Kinoite, Bazzite…).
    d = fixture("setup-atomic")
    write_state(d, status("boot-1"), check(), kargs(False))
    (d / "system.json").write_text('{"atomic": true}\n', encoding="utf-8")

    common_actions()
    print(f"wrote setup fixtures in {OUT}")


def write_patch(d: Path, name: str, patch: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.patch.json").write_text(json.dumps(patch, indent=2) + "\n", encoding="utf-8")


def common_actions() -> None:
    """Settings-page actions for every fixture (Phase 4A): the daily-check
    timer, going back to RPM Fusion, removing fortnite-on-linux. Their
    effects only patch status.json, so they work from any state. Fixtures
    that aren't setup-* are machines that finished setup earlier."""
    for d in sorted(p for p in OUT.iterdir() if p.is_dir()):
        write_action(d, "timer-on", [
            "Created symlink '/etc/systemd/system/timers.target.wants/signed-nvidia-check.timer'.",
            "NEXT                        LEFT  LAST PASSED UNIT                     ACTIVATES",
            "Sun 2026-12-07 06:12:00 EST 9h    -    -      signed-nvidia-check.timer signed-nvidia-check.service"])
        write_patch(d / "after-timer-on", "status", {"check_timer": "enabled"})
        write_action(d, "timer-off", [
            "Removed '/etc/systemd/system/timers.target.wants/signed-nvidia-check.timer'."])
        write_patch(d / "after-timer-off", "status", {"check_timer": "disabled"})
        write_action(d, "restore", [
            "==> This puts RPM Fusion's akmods driver back. Its MOK will make EAC v2 games refuse to start again.",
            "==> Releasing kernel and NVIDIA packages back to normal updates",
            "dnf remove -y --noautoremove kmod-nvidia-" + KERNEL,
            "dnf install -y --allowerasing akmod-nvidia xorg-x11-drv-nvidia-cuda kernel-devel-" + KERNEL,
            "==> Queuing the akmods key; enroll it on the blue screen at next boot",
            "akmods --force",
            "==> Restored. Reboot. Normal kernel and driver updates are back on."])
        write_patch(d / "after-restore", "status", {
            "installed_kmod": {}, "managed_kernel": None, "managed_driver": None,
            "image_digest": None, "check_timer": "disabled", "akmod_installed": True,
            "reboot_required": False})
        write_action(d, "remove-old-tool", [
            "==> Removing the old fortnite-on-linux tool",
            "    /etc/systemd/system/fortnite-on-linux-update.service",
            "    /etc/systemd/system/fortnite-on-linux-update.timer",
            "    /usr/local/sbin/fortnite-on-linux",
            "    Kept the backup of its dnf override: /var/lib/signed-nvidia/80-fortnite-on-linux.repo.bak",
            "==> fortnite-on-linux removed"])
        write_patch(d / "after-remove-old-tool", "status", {"fortnite_on_linux": False})
        settings = d / "settings.json"
        if d.name.startswith("setup-"):
            settings.unlink(missing_ok=True)  # a first run
        else:
            settings.write_text('{\n  "setup_complete": true\n}\n', encoding="utf-8")


if __name__ == "__main__":
    main()
