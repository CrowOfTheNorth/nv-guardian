# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""CrowOfTheNorth's icon: every size ships, one QIcon holds them all, state dots, no NVIDIA artwork."""

import fnmatch
import re
import tomllib
from pathlib import Path

import pytest

from nvidia_guardian.icons import ICON_SIZES, SOURCE_ICON, best_icon_file, icon_file

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "nvidia_guardian" / "assets"


def test_assets_are_exactly_the_icon_set():
    names = sorted(p.name for p in ASSETS.iterdir() if p.is_file())
    assert names == sorted([f"nv-guardian-{s}.png" for s in ICON_SIZES] + [SOURCE_ICON])


def test_mok_illustrations_are_drawn_svgs():
    """Simple drawn mockups made by tools/make_mok_screens.py, nothing else."""
    names = sorted(p.name for p in (ASSETS / "mok").iterdir())
    assert names == sorted(f"{k}-{n}.svg" for k in ("enroll", "delete") for n in range(1, 7))


def test_sizes_are_square(qapp):
    from PySide6.QtGui import QImage

    for size in ICON_SIZES:
        img = QImage(icon_file(size))
        assert (img.width(), img.height()) == (size, size) and img.hasAlphaChannel()


def test_source_is_not_loaded_or_packaged():
    code = "\n".join(p.read_text() for p in (ROOT / "nvidia_guardian").rglob("*.py")
                     if p.name != "icons.py")
    assert "source.png" not in code and "SOURCE_ICON" not in code
    assert "tray-icon" not in code
    globs = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["nvidia_guardian"]
    shipped = [p.name for p in ASSETS.iterdir() if any(fnmatch.fnmatch(f"assets/{p.name}", g) for g in globs)]
    assert SOURCE_ICON not in shipped and len(shipped) == len(ICON_SIZES)


def test_best_icon_file():
    assert best_icon_file(100).endswith("-128.png")
    assert best_icon_file(9999).endswith("-512.png")
    with pytest.raises(ValueError):
        icon_file(20)


def test_app_icon_has_every_size(qapp):
    from nvidia_guardian.ui.resources import app_icon

    sizes = sorted(s.width() for s in app_icon().availableSizes())
    assert sizes == list(ICON_SIZES)


@pytest.mark.parametrize("state", ["update", "reboot", "warning", "busy"])
def test_state_icon_has_coloured_dot_bottom_right(qapp, state):
    from PySide6.QtGui import QColor

    from nvidia_guardian.ui.resources import BADGE_COLOURS, badge_rect, state_icon

    icon = state_icon(state)
    assert sorted(s.width() for s in icon.availableSizes()) == list(ICON_SIZES)
    for size in (16, 22, 64):
        img = icon.pixmap(size, size).toImage()
        c = badge_rect(size).center()
        assert img.pixelColor(int(c.x()), int(c.y())).name() == QColor(BADGE_COLOURS[state]).name()
        # top-left stays the plain icon
        plain = state_icon("ok").pixmap(size, size).toImage()
        assert img.pixelColor(1, 1) == plain.pixelColor(1, 1)


def test_ok_state_is_plain_icon(qapp):
    from nvidia_guardian.ui.resources import app_icon, state_icon

    assert state_icon("ok").cacheKey() == app_icon().cacheKey()


def test_no_nvidia_logo_reference_in_code():
    code = "\n".join(p.read_text() for p in (ROOT / "nvidia_guardian").rglob("*.py"))
    assert not re.search(r"nvidia[-_ ]?logo", code, re.I)
