# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""User settings (``~/.config/nv-guardian/settings.json``) and autostart.

Skip / snooze rules:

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

from nv_guardian.constants import APP_ID, APP_NAME, SNOOZE_CHOICES_DAYS

log = logging.getLogger(__name__)

UpdateKey = tuple[str, str]  # (driver, kernel)

# The GPU temperature page's limits (lowest, highest).
TEMP_RANGE = (40, 110)
TEMP_POLL_RANGE = (2, 10)
TEMP_REPEAT_RANGE = (15, 120)


def _clamp(value: int, limits: tuple[int, int]) -> int:
    return max(limits[0], min(limits[1], value))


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
    # A restart page was shown: open the window at the next start, also after setup was confirmed.
    resume_setup: bool = False
    autostart_for_setup: bool = False  # turned on only for that start
    # The last install stopped because the driver wasn't available: keep looking.
    waiting_for_driver: bool = False
    recovery_seen: str | None = None  # when the recovery happened that was already read
    # When the driver update began whose end wasn't seen: NV Guardian was closed or killed
    # meanwhile, so it says how it ended at the next start. ISO 8601, UTC.
    update_started: str | None = None
    use_system_colors: bool = False  # False: NV Guardian's own dark look
    # GPU temperature on the tray icon. Temperatures: 0 = what the card's own limit suggests.
    temp_enabled: bool = False
    temp_gpu: str | None = None  # the card's UUID; None or not found: the first one
    temp_yellow: int = 0
    temp_red: int = 0
    temp_alert: int = 0
    temp_blink: bool = True
    temp_poll_seconds: int = 5
    temp_sound_enabled: bool = False
    temp_sound: str | None = None  # see sounds.py; None: the theme's warning sound
    temp_volume: int = 80
    temp_repeat_seconds: int = 45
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
        for name in ("temp_yellow", "temp_red", "temp_alert"):
            if getattr(s, name):
                setattr(s, name, _clamp(getattr(s, name), TEMP_RANGE))
        s.temp_poll_seconds = _clamp(s.temp_poll_seconds, TEMP_POLL_RANGE)
        s.temp_repeat_seconds = _clamp(s.temp_repeat_seconds, TEMP_REPEAT_RANGE)
        s.temp_volume = _clamp(s.temp_volume, (0, 100))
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
        f"{shlex.quote(sys.executable or '/usr/bin/python3')} -m nv_guardian"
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
    """Is there an entry, and not one that a desktop's own settings turned off?"""
    try:
        text = (path or autostart_path()).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    lines = {line.replace(" ", "").lower() for line in text.splitlines()}
    return not lines & {"hidden=true", "x-gnome-autostart-enabled=false"}


def set_autostart(enabled: bool, path: Path | None = None, exec_line: str | None = None,
                  icon: str | None = None) -> None:
    path = path or autostart_path()
    if not enabled:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if icon is None:
        from nv_guardian.icons import desktop_icon
        icon = desktop_icon()
    path.write_text(autostart_desktop_entry(exec_line or launch_command(), icon), encoding="utf-8")
