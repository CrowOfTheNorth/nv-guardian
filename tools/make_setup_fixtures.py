#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write the setup-assistant fixtures under ``tests/fixtures/setup-*``.

Each fixture is a fake machine for ``--fake-backend``. ``after-<action>[-N]/``
folders hold the state the fake helper switches to after that action
succeeds (see ``nv_guardian/fake_helper.py``); "reboot" moves the fake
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
VM_GPU = ("00:01.0 VGA compatible controller [0300]: Red Hat, Inc. Virtio 1.0 GPU "
          "[1af4:1050] (rev 01)\n")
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
    "flatpak_runtime": "Flatpak NVIDIA graphics runtimes match the driver (620.85.02)",
}
FAIL_MESSAGES = {
    "secure_boot": ("Secure Boot is disabled", "enable Secure Boot in firmware setup"),
    "iommu": ("IOMMU not active", "enable VT-d / AMD-Vi in firmware setup"),
    "module_signer": ("nvidia is signed by akmods local key, not a trusted key",
                      "sudo nv-guardian-cli update"),
    "foreign_mok": ("self-enrolled MOK found: akmods local key",
                    "sudo nv-guardian-cli mok-cleanup"),
    "akmod_installed": ("akmod-nvidia (RPM Fusion) is installed", "sudo nv-guardian-cli update"),
    "gpu_blacklist": ("competing GPU driver loaded: nouveau (it can claim the GPU before nvidia)",
                      "sudo nv-guardian-cli update, then restart"),
    "kargs": ("missing kernel arguments: " + " ".join(EAC_ARGS),
              "sudo nv-guardian-cli kargs --apply"),
}


OLD_FILES = {
    "fortnite-on-linux": ["/etc/systemd/system/fortnite-on-linux-update.service",
                          "/etc/systemd/system/fortnite-on-linux-update.timer",
                          "/usr/local/sbin/fortnite-on-linux", "/var/lib/fortnite-on-linux/"],
    "nvidia-flatpak-sync": ["/etc/systemd/system/nvidia-flatpak-sync.service",
                            "/usr/local/bin/nvidia-flatpak-sync.sh",
                            "/var/log/nvidia-flatpak-sync.log"],
}


def status(boot: str, **changes) -> dict:
    """Universal Blue driver, key enrolled, everything done; ``changes`` override."""
    s = {
        "version": "1.1.0", "root": False, "fedora_release": "45",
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
        "nvidia_flatpak_sync": False, "old_tool_backups": [], "protected": True,
        "flatpak_sync_pending": None, "nvidia_gpu": True, "nvidia_packages": True,
        "flatpak_nvidia_runtimes": True,
        "boot_id": boot, "requested_in_boot": {"enroll": None, "delete": None, "kargs": None},
    }
    req = changes.pop("requested", {})
    s.update(changes)
    s["requested_in_boot"] = {**s["requested_in_boot"], **req}
    files = {tool: OLD_FILES[tool] for tool, key in (("fortnite-on-linux", "fortnite_on_linux"),
             ("nvidia-flatpak-sync", "nvidia_flatpak_sync")) if s[key]}
    if files:
        s["old_tool_files"] = files
    return s


def rpmfusion(boot: str, **changes) -> dict:
    """RPM Fusion akmod driver signed by the local akmods key."""
    base = dict(module_signer="akmods local key", installed_kmod={}, managed_kernel=None,
                managed_driver=None, image_digest=None, last_update=None,
                check_timer="disabled", ublue_key_enrolled=False, akmods_mok_enrolled=True,
                foreign_moks=["akmods local key"], akmod_installed=True, protected=False)
    base.update(changes)
    return status(boot, **base)


FLATPAK_BEHIND = ("Flatpak NVIDIA graphics runtime for 620.85.02 is missing "
                  "(installed: org.freedesktop.Platform.GL.nvidia-610-43-01)")


def check(*failing: str, warn: tuple[str, ...] = ()) -> dict:
    items = []
    for cid, msg in CHECK_MESSAGES.items():
        if cid in warn:
            items.append({"id": cid, "status": "warn", "message": FLATPAK_BEHIND,
                          "fix_hint": "sudo nv-guardian-cli flatpak-sync"})
        elif cid in failing:
            m, hint = FAIL_MESSAGES[cid]
            items.append({"id": cid, "status": "fail", "message": m, "fix_hint": hint})
        else:
            items.append({"id": cid, "status": "pass", "message": msg, "fix_hint": None})
    overall = "fail" if failing else "warn" if warn else "pass"
    return {"version": "1.1.0", "kernel": KERNEL, "overall": overall,
            "fails": len(failing), "warns": len(warn), "checks": items}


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
        "grubby --update-kernel=ALL --args=...", "==> Restart to use the new kernel arguments."], 20)
    write_action(d, "setup", [
        "verifying the Universal Blue signing key", "queued the Universal Blue key for enrollment",
        "==> Restart, choose Enroll MOK > Continue > Yes, enter the password, then run: sudo nv-guardian-cli update"], 20)
    write_action(d, "update", [
        "@@PROGRESS 1 5 Checking for the signed driver",
        "image ghcr.io/ublue-os/akmods-nvidia-open:main-45 digest sha256:dd72",
        "@@PROGRESS 2 5 Downloading the signed driver",
        "@@PROGRESS 3 5 Verifying signatures",
        "@@PROGRESS 4 5 Installing the signed driver",
        "removing akmod-nvidia", "installing kmod-nvidia " + DRIVER,
        "@@PROGRESS 5 5 Finishing up", "==> Done. Restart to use the new driver."], 20)
    write_action(d, "mok-cleanup", [
        "queued deletion of: akmods local key", "==> Restart, press a key at the blue MOK screen, choose Delete MOK > Continue > Yes, enter the password, and choose Reboot there."], 20)
    write_action(d, "adopt", [
        "recording driver " + DRIVER, "enabled nv-guardian-check.timer"], 0)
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

    # 4./5. Already set up: by fortnite-on-linux, or by nv-guardian-cli itself.
    d = fixture("setup-already-fortnite")
    write_state(d, status("boot-1", fortnite_on_linux=True, check_timer="not installed",
                          managed_driver=None, managed_kernel=None),
                check(), kargs(False))
    write_state(d / "after-adopt", status("boot-1", fortnite_on_linux=True), check(), kargs(False))
    d = fixture("setup-already-nv-guardian")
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

    # 9. fortnite-on-linux and nvidia-flatpak-sync both still installed.
    d = fixture("setup-already-both")
    write_state(d, status("boot-1", fortnite_on_linux=True, nvidia_flatpak_sync=True,
                          check_timer="not installed", managed_driver=None, managed_kernel=None,
                          protected=False),
                check(), kargs(False))
    write_state(d / "after-adopt", status(
        "boot-1", fortnite_on_linux=True, nvidia_flatpak_sync=True,
        old_tool_backups=["80-fortnite-on-linux.repo.bak", "nvidia-flatpak-sync.actions.bak"]),
        check(), kargs(False))

    # 10. A test VM: no NVIDIA card, TEST_NO_GPU=1, no NVIDIA driver at all.
    d = fixture("setup-test-no-gpu")
    write_state(d, rpmfusion("boot-1", test_no_gpu=True, loaded_driver=None,
                             module_signer=None, akmod_installed=False,
                             akmods_mok_enrolled=False, foreign_moks=[], nvidia_gpu=False,
                             nvidia_packages=False, flatpak_nvidia_runtimes=False),
                check("kargs", "module_signer"), kargs(True))
    (d / "lspci.txt").write_text(VM_GPU, encoding="utf-8")

    # 11. Fedora's basic driver (nouveau), as on real hardware. After exit code 20 the state
    # looks as if nothing happened until the restart: only the exit code says what's next.
    d = fixture("setup-from-nouveau")
    nouveau = dict(loaded_driver=None, module_signer=None, akmod_installed=False,
                   akmods_mok_enrolled=False, foreign_moks=[], nvidia_packages=False,
                   ublue_key_enrolled=True, flatpak_nvidia_runtimes=False)
    write_state(d, rpmfusion("boot-1", **nouveau), check("gpu_blacklist", "kargs"), kargs(True))
    write_state(d / "after-reboot-1", rpmfusion("boot-2", **nouveau), check("gpu_blacklist"), kargs(False))
    write_state(d / "after-update", rpmfusion("boot-2", **{**nouveau, "nvidia_packages": True}, installed_kmod={
        "driver": DRIVER, "kernel": KERNEL, "signer": "ublue kernel"}), check("gpu_blacklist"), kargs(False))
    write_state(d / "after-reboot-2", status("boot-3", check_timer="disabled", replaced_driver="none"),
                check(), kargs(False))
    write_state(d / "after-adopt", status("boot-3", replaced_driver="none"), check(), kargs(False))
    write_state(d / "after-adopt-no-timer", status("boot-3", check_timer="disabled", replaced_driver="none"),
                check(), kargs(False))
    write_action(d, "check-update", ["{}"], 0)
    write_available(d / "after-check-update", update=False)

    # 12. At the driver step, but Fedora updates are missing.
    d = fixture("setup-updates-first")
    write_state(d, rpmfusion("boot-1", **nouveau), check("gpu_blacklist"), kargs(False))
    write_action(d, "update", [
        "@@PROGRESS 1 11 Checking the Universal Blue security key",
        "@@PROGRESS 2 11 Downloading the new driver",
        "    packages that would have to change first:", "      glibc-2.44-2.fc45.x86_64",
        "@@UPDATES 412 729 MiB",
        "error: this driver needs newer versions of packages that are already on this computer "
        "(1 of them)."], 45)
    write_action(d, "fedora-updates", [
        "@@PROGRESS 1 3 Looking for Fedora updates",
        "Total size of inbound packages is 900 MiB. Need to download 729 MiB.",
        "@@PROGRESS 2 3 Downloading 412 updates (729 MiB)",
        "@@PROGRESS 3 3 Installing the updates",
        "[412/412] Total 100% |   0.0   B/s |   0.0   B |  00m00s",  # already downloaded
        "Running transaction",
        *(f"[{n:3}/824] Upgrading package-{n}" for n in range(20, 821, 20)),
        "==> The updates are installed. Restart to use them."], 20)
    write_state(d / "after-fedora-updates", rpmfusion("boot-1", requested={"updates": "boot-1"}, **nouveau),
                check("gpu_blacklist"), kargs(False))
    write_state(d / "after-reboot", rpmfusion("boot-2", requested={"updates": "boot-1"}, **nouveau),
                check("gpu_blacklist"), kargs(False))

    phase4b_fixtures()

    common_actions()
    # After common_actions, which gives every fixture a restore that works.
    write_action(OUT / "uninstall-no-rpmfusion", "restore", [
        "error: enable RPM Fusion nonfree first: https://rpmfusion.org/Configuration"], 1)
    print(f"wrote setup fixtures in {OUT}")


def phase4b_fixtures() -> None:
    """Machines that finished setup earlier (they get settings.json)."""
    # The Flatpak runtime is behind the driver: "Fix now" on Game compatibility.
    d = fixture("flatpak-runtime-behind")
    write_state(d, status("boot-1"), check(warn=("flatpak_runtime",)), kargs(False))
    write_state(d / "after-flatpak-sync", status("boot-1"), check(), kargs(False))
    write_available(d, update=False)

    # An update whose Flatpak runtime isn't on Flathub yet: warn, don't block.
    d = fixture("update-no-flatpak-runtime")
    write_state(d, status("boot-1"), check(), kargs(False))
    write_available(d, update=True, flatpak_runtime_available=False)

    # Set up with an early version, with nvidia-flatpak-sync still active: take over, then remove.
    d = fixture("old-flatpak-sync")
    write_state(d, status("boot-1", nvidia_flatpak_sync=True), check(), kargs(False))
    write_available(d, update=False)
    write_action(d, "adopt", [
        "==> Found nvidia-flatpak-sync; nv-guardian-cli keeps the Flatpak NVIDIA runtimes in step from now on",
        "systemctl disable nvidia-flatpak-sync.service",
        "==> Moving its dnf hook aside to /var/lib/nv-guardian/",
        "    nvidia-flatpak-sync's script and service file are left in place; remove them with: nv-guardian-cli remove-nvidia-flatpak-sync",
        "==> Managing kernel " + KERNEL + " with NVIDIA " + DRIVER,
        "==> Daily update check turned on"])
    write_patch(d / "after-adopt", "status",
                {"old_tool_backups": ["nvidia-flatpak-sync.actions.bak"]})

    # Everything there is to uninstall: both old tools' backups, the package.
    d = fixture("uninstall")
    write_state(d, status("boot-1", old_tool_backups=["80-fortnite-on-linux.repo.bak",
                                                      "nvidia-flatpak-sync.actions.bak"]),
                check(), kargs(False))
    write_available(d, update=False)
    (d / "packages.txt").write_text("nv-guardian\n", encoding="utf-8")

    # The same, but RPM Fusion's non-free source is off: restore stops at once.
    d = fixture("uninstall-no-rpmfusion")
    write_state(d, status("boot-1", rpmfusion_enabled=False), check(), kargs(False))
    write_available(d, update=False)


def write_available(d: Path, *, update: bool, flatpak_runtime_available: bool | None = None) -> None:
    av = {"checked_at": "2026-12-06T08:00:00-05:00", "last_success_at": "2026-12-06T08:00:00-05:00",
          "update_available": update, "current_driver": DRIVER, "current_kernel": KERNEL,
          "available_driver": "625.12.04" if update else DRIVER,
          "available_kernel": "7.4.2-200.fc45.x86_64" if update else KERNEL,
          "available_digest": "sha256:abcd", "image": "ghcr.io/ublue-os/akmods-nvidia-open:main-45",
          "held_since": None, "held_days": 2 if update else None,
          "flatpak_runtime_available": flatpak_runtime_available, "note": None, "error": None}
    d.mkdir(parents=True, exist_ok=True)
    (d / "available.json").write_text(json.dumps(av, indent=2) + "\n", encoding="utf-8")


def write_patch(d: Path, name: str, patch: dict) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.patch.json").write_text(json.dumps(patch, indent=2) + "\n", encoding="utf-8")


DNF_CHANGED = "    changed: /etc/dnf/dnf.conf (the hold on kernel and NVIDIA packages is removed)"
NOUVEAU_ARGS = "rd.driver.blacklist=nouveau modprobe.blacklist=nouveau rd.driver.blacklist=nova_core modprobe.blacklist=nova_core nvidia-drm.modeset=1 nvidia-drm.fbdev=1"
GONE = {"installed_kmod": {}, "managed_kernel": None, "managed_driver": None,
        "image_digest": None, "check_timer": "disabled", "reboot_required": False,
        "protected": False}


# As nv-guardian-cli 0.4.9 printed it in a container (dnf's own lines left out).
RESTORE_LINES = [
    "==> This puts RPM Fusion's akmods driver back. Its MOK will make EAC v2 games refuse to start again.",
    "@@PROGRESS 1 5 Checking that RPM Fusion's driver can be installed",
    "==> Checking the switch to RPM Fusion's driver 620.73.04",
    f"    kernel-devel-{KERNEL}: from koji, Fedora's signature is good",
    "@@PROGRESS 2 5 Building the driver for this computer (this can take several minutes)",
    "==> Installing what's needed to build the driver",
    f"==> Building RPM Fusion's driver 620.73.04 for kernel {KERNEL} (this can take several minutes)",
    f"    built: NVIDIA 620.73.04 for {KERNEL}, signed by this computer's own key (fedora_1796608751_1ed8d271)",
    "@@PROGRESS 3 5 Preparing the approval for the next start",
    "==> Queuing the akmods key; enroll it on the blue screen at next boot",
    "@@PROGRESS 4 5 Switching to RPM Fusion's driver",
    "==> Switching the driver",
    "@@PROGRESS 5 5 Checking the new driver",
    f"==> Rebuilding the startup image for {KERNEL}",
    f"    checked: RPM Fusion's driver 620.73.04 is ready for kernel {KERNEL}",
    "==> Releasing kernel and NVIDIA packages back to normal updates",
    DNF_CHANGED,
    "    removed: /etc/dnf/protected.d/nv-guardian.conf",
    "==> Restored. Restart your computer. Normal kernel and driver updates are back on."]


def uninstall_actions(d: Path) -> None:
    """The uninstall steps (Phase 4B), as nv-guardian-cli prints them."""
    write_action(d, "restore", RESTORE_LINES)
    write_patch(d / "after-restore", "status", {**GONE, "akmod_installed": True})
    cuda = {"name": "cuda-nvcc", "summary": "CUDA NVCC"}
    tools = [{"name": "libnvidia-container-tools", "summary": "NVIDIA container runtime library (command-line tools)"},
             {"name": "nvidia-container-toolkit", "summary": "NVIDIA Container Toolkit"}]
    monitor = {"name": "gpu-monitor", "summary": "A made-up program that reads the card's sensors"}
    for to, removed, maybe in (("nouveau", [cuda, monitor, *tools], []),
                               ("rpmfusion", [], [cuda, monitor])):
        (d / f"restore-preview-{to}.json").write_text(json.dumps(
            {"to": to, "ok": True, "removed": removed, "may_be_removed": maybe, "error": None},
            indent=2) + "\n", encoding="utf-8")
    write_action(d, "restore-nouveau", [
        "==> This removes every NVIDIA driver package and goes back to Fedora's built-in nouveau driver.",
        "    Anti-cheat games, CUDA and NVIDIA's full gaming performance won't be available with nouveau.",
        "@@PROGRESS 1 5 Checking that Fedora's driver can take over",
        "@@PROGRESS 2 5 Removing the NVIDIA driver",
        "==> Removing the NVIDIA driver packages: kmod-nvidia-" + KERNEL + " nvidia-driver nvidia-driver-libs",
        "@@PROGRESS 3 5 Preparing the system to start with Fedora's driver",
        "==> Letting nouveau load again: removing " + NOUVEAU_ARGS + " from every boot entry",
        "    changed: boot entries (removed " + NOUVEAU_ARGS + " where present)",
        "    changed: /etc/default/grub (removed " + NOUVEAU_ARGS + " where present)",
        "==> Rebuilding the startup images so nouveau can load",
        "@@PROGRESS 4 5 Removing the graphics runtime for Flatpak apps",
        "==> Removing the Flatpak NVIDIA graphics runtimes",
        "==> Removing the Flatpak graphics runtime org.freedesktop.Platform.GL.nvidia-620-85-02 (system)",
        "    removed: Flatpak runtime org.freedesktop.Platform.GL.nvidia-620-85-02 (system)",
        "==> Removing the Flatpak graphics runtime org.freedesktop.Platform.GL32.nvidia-620-85-02 (system)",
        "    removed: Flatpak runtime org.freedesktop.Platform.GL32.nvidia-620-85-02 (system)",
        "@@PROGRESS 5 5 Checking the result",
        "    checked: no module settings or startup images keep nouveau from loading",
        "==> Releasing kernel and NVIDIA packages back to normal updates",
        DNF_CHANGED,
        "    removed: /etc/dnf/protected.d/nv-guardian.conf",
        "==> Restored. Restart your computer. Normal kernel and driver updates are back on."])
    write_patch(d / "after-restore-nouveau", "status", {**GONE, "akmod_installed": False,
                                                        "loaded_driver": None})
    write_action(d, "remove-key", [
        "==> Queuing the Universal Blue key for removal; confirm it on the blue screen at next boot",
        "==> Restart, choose Delete MOK > Continue > Yes, enter the password, and choose Reboot there."], 20)
    write_patch(d / "after-remove-key", "status", {"mok_delete_pending": True})
    purge = [
        "==> Removing the anti-cheat kernel arguments nv-guardian-cli added: " + " ".join(EAC_ARGS),
        "    changed: boot entries (removed " + " ".join(EAC_ARGS) + ")",
        "    removed: /etc/systemd/system/nv-guardian-check.service",
        "    removed: /etc/systemd/system/nv-guardian-check.timer",
        "    removed: /etc/systemd/system/nv-guardian-flatpak.service",
        "    removed: /usr/libexec/nv-guardian/helper",
        "    removed: /usr/share/polkit-1/actions/io.github.crowofthenorth.nvguardian.policy",
        "    removed: /etc/pki/nv-guardian/",
        "    removed: /var/lib/nv-guardian/",
        "    removed: /usr/local/sbin/nv-guardian-cli",
        "==> Everything nv-guardian-cli added is removed."]
    write_action(d, "purge", purge)
    write_action(d, "purge-put-back", [
        "    put back: /etc/dnf/repos.override.d/80-fortnite-on-linux.repo",
        "    put back: /etc/dnf/libdnf5-plugins/actions.d/nvidia-flatpak-sync.actions", *purge])
    write_action(d, "remove-packages", [
        "Removing: nv-guardian",
        "[FAKE BACKEND] (dnf remove -y --noautoremove nv-guardian)",
        "Complete!"])


def common_actions() -> None:
    """Settings-page actions for every fixture (Phase 4A): the daily-check
    timer, going back to RPM Fusion, removing fortnite-on-linux. Their
    effects only patch status.json, so they work from any state. Fixtures
    that aren't setup-* are machines that finished setup earlier."""
    for d in sorted(p for p in OUT.iterdir() if p.is_dir()):
        write_action(d, "timer-on", [
            "Created symlink '/etc/systemd/system/timers.target.wants/nv-guardian-check.timer'.",
            "NEXT                        LEFT  LAST PASSED UNIT                     ACTIVATES",
            "Sun 2026-12-07 06:12:00 EST 9h    -    -      nv-guardian-check.timer nv-guardian-check.service"])
        write_patch(d / "after-timer-on", "status", {"check_timer": "enabled"})
        write_action(d, "timer-off", [
            "Removed '/etc/systemd/system/timers.target.wants/nv-guardian-check.timer'."])
        write_patch(d / "after-timer-off", "status", {"check_timer": "disabled"})
        write_action(d, "restore", RESTORE_LINES)
        if not (d / "restore-preview-rpmfusion.json").exists():
            (d / "restore-preview-rpmfusion.json").write_text(json.dumps(
                {"to": "rpmfusion", "ok": True, "removed": [], "may_be_removed": [], "error": None},
                indent=2) + "\n", encoding="utf-8")
        write_patch(d / "after-restore", "status", {
            "installed_kmod": {}, "managed_kernel": None, "managed_driver": None,
            "image_digest": None, "check_timer": "disabled", "akmod_installed": True,
            "reboot_required": False})
        write_action(d, "remove-old-tool", [
            "==> Removing the old fortnite-on-linux tool",
            "    /etc/systemd/system/fortnite-on-linux-update.service",
            "    /etc/systemd/system/fortnite-on-linux-update.timer",
            "    /usr/local/sbin/fortnite-on-linux",
            "    Kept the backup of its dnf override: /var/lib/nv-guardian/80-fortnite-on-linux.repo.bak",
            "==> fortnite-on-linux removed"])
        write_patch(d / "after-remove-old-tool", "status", {"fortnite_on_linux": False})
        write_action(d, "remove-old-flatpak-sync", [
            "==> Removing the old nvidia-flatpak-sync tool",
            "    /etc/systemd/system/nvidia-flatpak-sync.service",
            "    /usr/local/bin/nvidia-flatpak-sync.sh",
            "    /var/log/nvidia-flatpak-sync.log",
            "    removed: /etc/systemd/system/nvidia-flatpak-sync.service",
            "    removed: /usr/local/bin/nvidia-flatpak-sync.sh",
            "    removed: /var/log/nvidia-flatpak-sync.log",
            "    Kept the backup of its dnf hook: /var/lib/nv-guardian/nvidia-flatpak-sync.actions.bak",
            "==> nvidia-flatpak-sync removed"])
        write_patch(d / "after-remove-old-flatpak-sync", "status", {"nvidia_flatpak_sync": False})
        write_action(d, "flatpak-sync", [
            "==> Installing the Flatpak graphics runtime org.freedesktop.Platform.GL.nvidia-620-85-02 (system, from flathub)",
            "==> Installing the Flatpak graphics runtime org.freedesktop.Platform.GL32.nvidia-620-85-02 (system, from flathub)",
            "==> Removing the old Flatpak graphics runtime org.freedesktop.Platform.GL.nvidia-610-43-01 (system)",
            "==> Removing the old Flatpak graphics runtime org.freedesktop.Platform.GL32.nvidia-610-43-01 (system)",
            "==> Flatpak graphics runtimes are in step with the NVIDIA driver"])
        uninstall_actions(d)
        settings = d / "settings.json"
        if d.name.startswith("setup-"):
            settings.unlink(missing_ok=True)  # a first run
        else:
            settings.write_text('{\n  "setup_complete": true\n}\n', encoding="utf-8")


if __name__ == "__main__":
    main()
