# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Data contracts.

``DriverVersionInfo`` is carried over from the archive. The rest model the
JSON that ``nv-guardian-cli`` produces (see its README, "For front ends").
Parsing is defensive: a missing, unreadable or malformed file never raises;
fields that aren't there (or have the wrong type) become ``None``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class DriverVersionInfo:
    gpu_model: str
    installed_version: str
    basic_driver: bool = False  # nouveau is loaded instead of NVIDIA's


def _str(d: dict, key: str) -> str | None:
    v = d.get(key)
    return v if isinstance(v, str) and v != "" else None


def _bool(d: dict, key: str) -> bool | None:
    v = d.get(key)
    return v if isinstance(v, bool) else None


def _lists(d: dict, key: str) -> dict[str, list[str]]:
    value = d.get(key)
    if not isinstance(value, dict):
        return {}
    return {name: [x for x in items if isinstance(x, str) and x]
            for name, items in value.items() if isinstance(items, list)}


def _int(d: dict, key: str) -> int | None:
    v = d.get(key)
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def load_json_object(text: str | bytes | None) -> dict[str, Any] | None:
    if text is None:
        return None
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


@dataclass
class AvailableInfo:
    """``/var/lib/nv-guardian/available.json``."""

    checked_at: str | None = None
    last_success_at: str | None = None
    update_available: bool | None = None
    current_driver: str | None = None
    current_kernel: str | None = None
    available_driver: str | None = None
    available_kernel: str | None = None
    available_digest: str | None = None
    held_days: int | None = None
    # Has Flathub published the Flatpak graphics runtime for the new driver?
    # None: unknown (no Flatpak, offline, or not checked).
    flatpak_runtime_available: bool | None = None
    # Can Fedora supply the exact kernel the new driver needs? None: unknown.
    kernel_available: bool | None = None
    note: str | None = None
    # The check couldn't confirm that the new driver is genuine (``error`` says why).
    unverified: bool = False
    error: str | None = None

    @classmethod
    def from_dict(cls, d: dict) -> AvailableInfo:
        return cls(
            checked_at=_str(d, "checked_at"),
            last_success_at=_str(d, "last_success_at"),
            update_available=_bool(d, "update_available"),
            current_driver=_str(d, "current_driver"),
            current_kernel=_str(d, "current_kernel"),
            available_driver=_str(d, "available_driver"),
            available_kernel=_str(d, "available_kernel"),
            available_digest=_str(d, "available_digest"),
            held_days=_int(d, "held_days"),
            flatpak_runtime_available=_bool(d, "flatpak_runtime_available"),
            kernel_available=_bool(d, "kernel_available"),
            note=_str(d, "note"),
            unverified=_bool(d, "unverified") is True,
            error=_str(d, "error"),
        )

    @property
    def has_update(self) -> bool:
        """Only a real, complete update counts (never guessed)."""
        return bool(self.update_available and self.available_driver and self.available_kernel
                    and self.kernel_available is not False and not self.unverified)

    @property
    def update_key(self) -> tuple[str, str] | None:
        if not self.has_update:
            return None
        return (self.available_driver, self.available_kernel)  # type: ignore[return-value]


def read_available(path: Path) -> AvailableInfo | None:
    """None if the file is missing or not valid JSON."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    d = load_json_object(text)
    return AvailableInfo.from_dict(d) if d is not None else None


@dataclass
class StatusInfo:
    """``nv-guardian-cli status --json``."""

    running_kernel: str | None = None
    loaded_driver: str | None = None
    module_signer: str | None = None
    reboot_required: bool | None = None
    kernel_mismatch: bool | None = None
    driver_library_mismatch: bool | None = None
    check_timer: str | None = None
    secure_boot: bool | None = None
    ublue_key_enrolled: bool | None = None
    ublue_key_pending: bool | None = None
    akmods_mok_enrolled: bool | None = None
    akmod_installed: bool | None = None
    installed_driver: str | None = None
    installed_kernel: str | None = None
    installed_signer: str | None = None
    managed_driver: str | None = None
    mok_delete_pending: bool | None = None
    foreign_moks: list[str] = field(default_factory=list)
    fortnite_on_linux: bool | None = None
    nvidia_flatpak_sync: bool | None = None
    old_tool_backups: list[str] = field(default_factory=list)
    protected: bool | None = None
    # What the signed driver replaced: "rpmfusion", "none" (no NVIDIA driver before),
    # or None (not recorded: installed before release 15, or by another tool).
    replaced_driver: str | None = None
    rpmfusion_enabled: bool | None = None         # its non-free software source
    flatpak_sync_pending: str | None = None
    # After an update was cut off or couldn't be undone: "restored", "incomplete", "unfinished"
    # or "nouveau" (None: never happened).
    recovery: str | None = None
    recovery_at: str | None = None
    recovery_left: list[str] = field(default_factory=list)
    # The last driver update or first install: "running", "unchanged", "installed", "undone",
    # "failed" or "interrupted" (None: none yet, or an older nv-guardian-cli).
    last_run: str | None = None
    last_run_kind: str | None = None              # "update" or "install"
    last_run_started: str | None = None
    last_run_driver: str | None = None
    nvidia_gpu: bool | None = None
    nvidia_packages: bool | None = None           # any NVIDIA driver package installed
    flatpak_nvidia_runtimes: bool | None = None
    # TEST_NO_GPU=1 in /etc/nv-guardian.conf: a test machine without a GPU.
    test_no_gpu: bool = False
    boot_id: str | None = None
    # The boot in which each change was queued (nv-guardian-cli records it).
    enroll_requested_boot: str | None = None
    delete_requested_boot: str | None = None
    kargs_requested_boot: str | None = None
    updates_requested_boot: str | None = None  # Fedora updates were installed in this boot
    # What removing each old tool would delete: name -> paths.
    old_tool_files: dict[str, list[str]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict) -> StatusInfo:
        kmod = d.get("installed_kmod") if isinstance(d.get("installed_kmod"), dict) else {}
        req = d.get("requested_in_boot") if isinstance(d.get("requested_in_boot"), dict) else {}
        moks = d.get("foreign_moks") if isinstance(d.get("foreign_moks"), list) else []
        rec = d.get("recovery") if isinstance(d.get("recovery"), dict) else {}
        run = d.get("last_run") if isinstance(d.get("last_run"), dict) else {}
        left = rec.get("left") if isinstance(rec.get("left"), list) else []
        backups = d.get("old_tool_backups") if isinstance(d.get("old_tool_backups"), list) else []
        return cls(
            running_kernel=_str(d, "running_kernel"),
            loaded_driver=_str(d, "loaded_driver"),
            module_signer=_str(d, "module_signer"),
            reboot_required=_bool(d, "reboot_required"),
            kernel_mismatch=_bool(d, "kernel_mismatch"),
            driver_library_mismatch=_bool(d, "driver_library_mismatch"),
            check_timer=_str(d, "check_timer"),
            secure_boot=_bool(d, "secure_boot"),
            ublue_key_enrolled=_bool(d, "ublue_key_enrolled"),
            ublue_key_pending=_bool(d, "ublue_key_pending"),
            akmods_mok_enrolled=_bool(d, "akmods_mok_enrolled"),
            akmod_installed=_bool(d, "akmod_installed"),
            installed_driver=_str(kmod, "driver"),
            installed_kernel=_str(kmod, "kernel"),
            installed_signer=_str(kmod, "signer"),
            managed_driver=_str(d, "managed_driver"),
            mok_delete_pending=_bool(d, "mok_delete_pending"),
            foreign_moks=[m for m in moks if isinstance(m, str) and m],
            fortnite_on_linux=_bool(d, "fortnite_on_linux"),
            nvidia_flatpak_sync=_bool(d, "nvidia_flatpak_sync"),
            old_tool_backups=[b for b in backups if isinstance(b, str) and b],
            protected=_bool(d, "protected"),
            replaced_driver=_str(d, "replaced_driver"),
            rpmfusion_enabled=_bool(d, "rpmfusion_enabled"),
            flatpak_sync_pending=_str(d, "flatpak_sync_pending"),
            recovery=_str(rec, "result"),
            recovery_at=_str(rec, "at"),
            recovery_left=[x for x in left if isinstance(x, str) and x],
            last_run=_str(run, "result"),
            last_run_kind=_str(run, "kind"),
            last_run_started=_str(run, "started"),
            last_run_driver=_str(run, "driver"),
            nvidia_gpu=_bool(d, "nvidia_gpu"),
            nvidia_packages=_bool(d, "nvidia_packages"),
            flatpak_nvidia_runtimes=_bool(d, "flatpak_nvidia_runtimes"),
            test_no_gpu=d.get("test_no_gpu") is True,
            boot_id=_str(d, "boot_id"),
            enroll_requested_boot=_str(req, "enroll"),
            delete_requested_boot=_str(req, "delete"),
            kargs_requested_boot=_str(req, "kargs"),
            updates_requested_boot=_str(req, "updates"),
            old_tool_files=_lists(d, "old_tool_files"),
        )


@dataclass
class CheckItem:
    id: str
    status: str  # pass | warn | fail
    message: str
    fix_hint: str | None = None


@dataclass
class CheckResult:
    """``nv-guardian-cli check --json``."""

    overall: str | None = None
    items: list[CheckItem] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict) -> CheckResult:
        items = []
        for raw in d.get("checks", []) if isinstance(d.get("checks"), list) else []:
            if not isinstance(raw, dict):
                continue
            cid, status, msg = _str(raw, "id"), _str(raw, "status"), _str(raw, "message")
            if cid and status in ("pass", "warn", "fail"):
                items.append(CheckItem(cid, status, msg or "", _str(raw, "fix_hint")))
        overall = _str(d, "overall")
        return cls(overall=overall if overall in ("pass", "warn", "fail") else None, items=items)

    @property
    def failures(self) -> list[CheckItem]:
        return [i for i in self.items if i.status == "fail"]


@dataclass
class KargsInfo:
    """``nv-guardian-cli kargs --json`` (no root: only the running kernel is known)."""

    required: list[str] = field(default_factory=list)
    running_missing: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict) -> KargsInfo:
        def strings(key: str) -> list[str]:
            v = d.get(key)
            return [x for x in v if isinstance(x, str) and x] if isinstance(v, list) else []

        return cls(required=strings("required"), running_missing=strings("running_missing"))
