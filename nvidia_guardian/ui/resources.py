"""App icon and the per-state tray icons.

One ``QIcon`` holds every shipped size of CrowOfTheNorth's icon, so Qt (and Plasma's
tray) picks the sharpest one. State badges are a small coloured dot in the
bottom-right corner, drawn on each size; "up to date" is the plain icon.
Colours follow the design doc: amber = update available, purple = reboot
needed, red = problem, blue = working.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from nvidia_guardian.icons import ICON_SIZES, asset_path, icon_file  # noqa: F401 (re-export)
from nvidia_guardian.snapshot import TRAY_BUSY, TRAY_OK, TRAY_REBOOT, TRAY_UPDATE, TRAY_WARNING

BADGE_COLOURS: dict[str, str] = {
    TRAY_UPDATE: "#f5a623",
    TRAY_REBOOT: "#9b59b6",
    TRAY_WARNING: "#e53935",
    TRAY_BUSY: "#1e88e5",
}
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


def badge_rect(size: int) -> QRectF:
    d = max(BADGE_MIN_PX, round(size * BADGE_SHARE))
    return QRectF(size - d, size - d, d, d)


def badged_pixmap(size: int, colour: str) -> QPixmap:
    pixmap = QPixmap(icon_file(size))
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    rect = badge_rect(size)
    ring = max(1.0, size / 32)  # white ring so the dot reads on dark and light panels
    p.setPen(QPen(QColor("white"), ring))
    p.setBrush(QColor(colour))
    p.drawEllipse(rect.adjusted(ring / 2, ring / 2, -ring / 2, -ring / 2))
    p.end()
    return pixmap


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
