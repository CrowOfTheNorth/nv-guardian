# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""CrowOfTheNorth's NV Guardian icon, in every size that ships (no Qt here).

``assets/nv-guardian-<size>.png`` are the shipped sizes. The master
``assets/nv-guardian-source.png`` (1254 px) is kept in the repo only as
the source file; nothing loads it and it is not packaged.
"""

from __future__ import annotations

from importlib.resources import as_file, files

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


def best_icon_file(size: int = 256) -> str:
    """Smallest shipped size that is at least ``size`` (for .desktop files, notifications)."""
    return icon_file(next((s for s in ICON_SIZES if s >= size), ICON_SIZES[-1]))
