"""Data contracts.

``DriverVersionInfo`` is carried over from the archive. The rest model the
JSON that ``signed-nvidia`` produces (see its README, "For front ends").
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


def _str(d: dict, key: str) -> str | None:
    v = d.get(key)
    return v if isinstance(v, str) and v != "" else None


def _bool(d: dict, key: str) -> bool | None:
    v = d.get(key)
    return v if isinstance(v, bool) else None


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
    """``/var/lib/signed-nvidia/available.json``."""

    checked_at: str | None = None
    last_success_at: str | None = None
    update_available: bool | None = None
    current_driver: str | None = None
    current_kernel: str | None = None
    available_driver: str | None = None
    available_kernel: str | None = None
    available_digest: str | None = None
    held_days: int | None = None
    note: str | None = None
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
            note=_str(d, "note"),
            error=_str(d, "error"),
        )

    @property
    def has_update(self) -> bool:
        """Only a real, complete update counts (never guessed)."""
        return bool(self.update_available and self.available_driver and self.available_kernel)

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
    """``signed-nvidia status --json``."""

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

    @classmethod
    def from_dict(cls, d: dict) -> StatusInfo:
        kmod = d.get("installed_kmod") if isinstance(d.get("installed_kmod"), dict) else {}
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
        )


@dataclass
class CheckItem:
    id: str
    status: str  # pass | warn | fail
    message: str
    fix_hint: str | None = None


@dataclass
class CheckResult:
    """``signed-nvidia check --json``."""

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
