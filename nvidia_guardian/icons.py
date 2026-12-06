# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""CrowOfTheNorth's NV Guardian icon, in every size that ships (no Qt here).

``assets/nv-guardian-<size>.png`` are the shipped sizes. The master
``assets/nv-guardian-source.png`` (1254 px) is kept in the repo only as
the source file; nothing loads it and it is not packaged.
"""

from __future__ import annotations

from importlib.resources import as_file, files
from pathlib import Path

ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)
ICON_NAME = "nv-guardian"
SOURCE_ICON = f"{ICON_NAME}-source.png"


def asset_path(name: str) -> str:
    with as_file(files("nvidia_guardian") / "assets" / name) as path:
        return str(path)


def icon_file(size: int) -> str:
    if size not in ICON_SIZES:
        raise ValueError(f"no {size}px icon; sizes are {ICON_SIZES}")
    return asset_path(f"{ICON_NAME}-{size}.png")


# The RPM installs the icon into the hicolor theme under the app's id (APP_ID).
THEME_ICON_NAME = "nv-guardian"
THEME_ICON_CHECK = Path("/usr/share/icons/hicolor/256x256/apps") / f"{THEME_ICON_NAME}.png"


def desktop_icon(check: Path | None = None) -> str:
    """For .desktop files: the theme icon's name when the RPM installed it,
    otherwise the packaged file's full path (a checkout)."""
    return THEME_ICON_NAME if (check or THEME_ICON_CHECK).is_file() else best_icon_file(256)


def best_icon_file(size: int = 256) -> str:
    """Smallest shipped size that is at least ``size`` (for .desktop files, notifications)."""
    return icon_file(next((s for s in ICON_SIZES if s >= size), ICON_SIZES[-1]))
