# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""App icon and the per-state tray icons.

One ``QIcon`` holds every shipped size of the icon, so Qt (and Plasma's
tray) picks the sharpest one. State badges are a small coloured dot in the
bottom-right corner, drawn on each size; "up to date" is the plain icon.
Colours: amber = update available, purple = reboot
needed, red = problem, blue = working. With the GPU temperature on the icon
(``temp_icon``), the dot is in the top-right corner.
"""

from __future__ import annotations

import html

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QColor, QIcon, QPaintDevice, QPainter, QPen, QPixmap

from nv_guardian.gpu_temp import HOT, NORMAL, WARM
from nv_guardian.icons import ICON_SIZES, asset_path, icon_file  # noqa: F401 (re-export)
from nv_guardian.snapshot import TRAY_BUSY, TRAY_OK, TRAY_REBOOT, TRAY_UPDATE, TRAY_WARNING

TOOLTIP_WIDTH = 300


def tooltip(text: str) -> str:
    """Qt shows a plain tooltip as one long line; this is a box a few lines high."""
    return f'<table width="{TOOLTIP_WIDTH}"><tr><td>{html.escape(text)}</td></tr></table>'


BADGE_COLOURS: dict[str, str] = {
    TRAY_UPDATE: "#f5a623",
    TRAY_REBOOT: "#9b59b6",
    TRAY_WARNING: "#e53935",
    TRAY_BUSY: "#1e88e5",
}
# The GPU temperature on the tray icon, and the dark edge around it.
NUMBER_COLOURS = {NORMAL: "#ffffff", WARM: "#ffd21f", HOT: "#ff5a4d"}
NUMBER_EDGE = "#101010"
# Dot diameter as a share of the icon, with a floor so it stays visible at 16 px.
BADGE_SHARE = 0.36
BADGE_MIN_PX = 7

_app_icon: QIcon | None = None
_state_icons: dict[str, QIcon] = {}


def app_icon() -> QIcon:
    """Every size in one QIcon: tray, windows, dialogs."""
    global _app_icon
    if _app_icon is None:
        icon = QIcon()
        for size in ICON_SIZES:
            icon.addFile(icon_file(size), QSize(size, size))
        _app_icon = icon
    return _app_icon


def tray_icon() -> QIcon:
    return app_icon()


def badge_rect(size: int, upper: bool = False) -> QRectF:
    """``upper``: in the upper right, while the temperature is in the lower right."""
    d = max(BADGE_MIN_PX, round(size * BADGE_SHARE))
    return QRectF(size - d, 0 if upper else size - d, d, d)


def badged_pixmap(size: int, colour: str) -> QPixmap:
    pixmap = QPixmap(icon_file(size))
    draw_badge(pixmap, size, colour)
    return pixmap


def draw_badge(target: QPaintDevice, size: int, colour: str, upper: bool = False) -> None:
    p = QPainter(target)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = badge_rect(size, upper)
    ring = max(1.0, size / 32)  # white ring so the dot reads on dark and light panels
    p.setPen(QPen(QColor("white"), ring))
    p.setBrush(QColor(colour))
    p.drawEllipse(rect.adjusted(ring / 2, ring / 2, -ring / 2, -ring / 2))
    p.end()


def state_icon(state: str) -> QIcon:
    if state == TRAY_OK or state not in BADGE_COLOURS:
        return app_icon()
    icon = _state_icons.get(state)
    if icon is None:
        icon = QIcon()
        for size in ICON_SIZES:
            icon.addPixmap(badged_pixmap(size, BADGE_COLOURS[state]))
        _state_icons[state] = icon
    return icon


def clear_cache() -> None:
    """Drop cached icons (call before the QApplication goes away)."""
    global _app_icon
    _app_icon = None
    _state_icons.clear()


# ---- text colours that follow the theme ---------------------------------------
# One shade for light themes and one for dark themes, each readable on that
# background (at least 4.5:1, see tests/test_theme.py). They're for "Use my system
# colors"; NV Guardian's own look has its own. All its other colours are in theme.py.
STATUS_SHADES: dict[str, tuple[str, str]] = {   # (on a light window, on a dark window)
    "pass": ("#1d7a35", "#6fcf86"),
    "warn": ("#8a5a00", "#f2c14e"),
    "fail": ("#b3261e", "#ff8a80"),
}
OWN_SHADES = {"pass": "#76e01a", "warn": "#ffb347", "fail": "#ff7b72"}
own_theme = False  # set by theme.apply


def is_dark_theme(palette=None) -> bool:
    from PySide6.QtGui import QGuiApplication, QPalette

    palette = palette or QGuiApplication.palette()
    return palette.color(QPalette.ColorRole.Window).lightness() < 128


def status_colour(status: str, palette=None) -> str:
    """Colour for a ✔/⚠/✘ mark or a progress dot (pass, warn or fail)."""
    if own_theme and palette is None:
        return OWN_SHADES[status]
    light, dark = STATUS_SHADES[status]
    return dark if is_dark_theme(palette) else light
