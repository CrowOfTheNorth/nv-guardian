# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""User settings (``~/.config/nv-guardian/settings.json``) and autostart.

Skip / snooze rules (see the plan, Phase 2):

- An update is identified by its (driver, kernel) pair. A new kernel with the
  same driver is a new update too, because it carries kernel security fixes.
- "Skip this version" stores that pair. The popup returns as soon as
  ``available.json`` reports a different pair.
- "Remind me later" stores the pair plus an expiry time. Snoozing one update
  never hides a different (newer) one.

Corrupt or missing settings fall back to defaults; they never crash the app.
"""

from __future__ import annotations

import json
import logging
import os
import shlex
import shutil
import sys
from dataclasses import asdict, dataclass, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

from nvidia_guardian.constants import APP_ID, APP_NAME, OLD_APP_ID, SNOOZE_CHOICES_DAYS

log = logging.getLogger(__name__)

UpdateKey = tuple[str, str]  # (driver, kernel)


def config_home() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) if xdg and os.path.isabs(xdg) else Path.home() / ".config"


def settings_path() -> Path:
    return config_home() / APP_ID / "settings.json"


def autostart_path() -> Path:
    return config_home() / "autostart" / f"{APP_ID}.desktop"


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Settings:
    notifications_enabled: bool = True
    default_snooze_days: int = 1
    skipped_driver: str | None = None
    skipped_kernel: str | None = None
    snoozed_driver: str | None = None
    snoozed_kernel: str | None = None
    snooze_until: str | None = None  # ISO 8601, UTC
    # Setup assistant (Phase 3). Everything else about setup is read from the
    # system each time; these only remember what the user chose or saw.
    setup_complete: bool = False   # final "you're set up" screen confirmed
    switched_here: bool = False    # the user started the driver switch in the assistant
    # The last install stopped because the driver wasn't available: keep looking.
    waiting_for_driver: bool = False
    recovery_seen: str | None = None  # when the recovery happened that was already read
    window_geometry: str | None = None  # main window size/position (Qt saveGeometry, hex)

    # ---- skip / snooze ----------------------------------------------------

    def skip(self, key: UpdateKey) -> None:
        self.skipped_driver, self.skipped_kernel = key

    def clear_skip(self) -> None:
        self.skipped_driver = self.skipped_kernel = None

    def is_skipped(self, key: UpdateKey | None) -> bool:
        return key is not None and (self.skipped_driver, self.skipped_kernel) == tuple(key)

    def snooze(self, key: UpdateKey, days: int, now: datetime | None = None) -> None:
        if days <= 0:
            raise ValueError("snooze days must be positive")
        until = (now or _now()) + timedelta(days=days)
        self.snoozed_driver, self.snoozed_kernel = key
        self.snooze_until = until.isoformat()

    def snoozed_until(self) -> datetime | None:
        if not self.snooze_until:
            return None
        try:
            when = datetime.fromisoformat(self.snooze_until)
        except ValueError:
            return None
        return when if when.tzinfo else when.replace(tzinfo=timezone.utc)

    def is_snoozed(self, key: UpdateKey | None, now: datetime | None = None) -> bool:
        if key is None or (self.snoozed_driver, self.snoozed_kernel) != tuple(key):
            return False
        until = self.snoozed_until()
        return until is not None and (now or _now()) < until

    def should_prompt(self, key: UpdateKey | None, now: datetime | None = None) -> bool:
        return (
            key is not None
            and self.notifications_enabled
            and not self.is_skipped(key)
            and not self.is_snoozed(key, now)
        )

    # ---- persistence --------------------------------------------------------

    @classmethod
    def from_dict(cls, d: dict) -> Settings:
        s = cls()
        for f in fields(cls):
            if f.name not in d:
                continue
            value = d[f.name]
            default = getattr(s, f.name)
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, int):
                ok = isinstance(value, int) and not isinstance(value, bool)
            else:
                ok = value is None or isinstance(value, str)
            if ok:
                setattr(s, f.name, value)
        if s.default_snooze_days not in SNOOZE_CHOICES_DAYS:
            s.default_snooze_days = 1
        return s


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except (OSError, ValueError) as exc:
        log.warning("ignoring unreadable settings %s: %s", path, exc)
        return Settings()
    return Settings.from_dict(data) if isinstance(data, dict) else Settings()


def save_settings(settings: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---- autostart ---------------------------------------------------------------


def launch_command() -> str:
    """How autostart should start the app: the installed script, or this checkout."""
    exe = shutil.which(APP_ID)
    if exe:
        return shlex.quote(exe)
    package_parent = Path(__file__).resolve().parent.parent
    return (
        f"env PYTHONPATH={shlex.quote(str(package_parent))} "
        f"{shlex.quote(sys.executable or '/usr/bin/python3')} -m nvidia_guardian"
    )


def autostart_desktop_entry(exec_line: str, icon: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        "Comment=NVIDIA driver updates for Secure Boot and Easy Anti-Cheat\n"
        f"Exec={exec_line}\n"
        f"Icon={icon}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        "X-KDE-autostart-phase=2\n"
    )


def autostart_enabled(path: Path | None = None) -> bool:
    return (path or autostart_path()).is_file()


def set_autostart(enabled: bool, path: Path | None = None, exec_line: str | None = None,
                  icon: str | None = None) -> None:
    path = path or autostart_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if icon is None:
        from nvidia_guardian.icons import desktop_icon
        icon = desktop_icon()
    path.write_text(autostart_desktop_entry(exec_line or launch_command(), icon), encoding="utf-8")


# ---- the old name ------------------------------------------------------------


def take_over_old_files() -> list[str]:
    """Up to release 6 the user's files were under "nvidia-guardian". Move the
    settings, log and cache folders to the new name (never over existing ones)
    and replace the old autostart entry. Returns what was done, for the log."""
    from nvidia_guardian.diagnostics import state_home
    from nvidia_guardian.uninstall import cache_home

    done = []
    for base in (config_home(), state_home(), cache_home()):
        old, new = base / OLD_APP_ID, base / APP_ID
        if old.is_symlink() or not old.is_dir() or new.exists():
            continue
        try:
            old.rename(new)
            done.append(f"moved {old} to {new}")
        except OSError as exc:
            done.append(f"couldn't move {old}: {exc}")
    old_entry = config_home() / "autostart" / f"{OLD_APP_ID}.desktop"
    if old_entry.is_file() or old_entry.is_symlink():
        try:
            if not autostart_enabled():
                set_autostart(True)
            old_entry.unlink()
            done.append(f"replaced {old_entry} with {autostart_path()}")
        except OSError as exc:
            done.append(f"couldn't replace {old_entry}: {exc}")
    return done
