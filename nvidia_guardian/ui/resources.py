"""Packaged assets and the per-state tray icons.

The state icons are the normal tray icon plus a badge drawn at runtime, so
they always match the base icon. Colours follow the design doc's status
badges: yellow = update available, purple = reboot required, red = needs
attention, blue = working. "Up to date" is the plain icon.
"""

from __future__ import annotations

from importlib.resources import as_file, files

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap

from nvidia_guardian.snapshot import TRAY_BUSY, TRAY_OK, TRAY_REBOOT, TRAY_UPDATE, TRAY_WARNING

ICON_SIZE = 64

# state -> (badge colour, glyph)
BADGES: dict[str, tuple[str, str]] = {
    TRAY_UPDATE: ("#f2b600", "↑"),
    TRAY_REBOOT: ("#8e44ad", "↻"),
    TRAY_WARNING: ("#d62d20", "!"),
    TRAY_BUSY: ("#1e88e5", "…"),
}

_cache: dict[str, QIcon] = {}


def asset_path(name: str) -> str:
    with as_file(files("nvidia_guardian") / "assets" / name) as path:
        return str(path)


def tray_icon() -> QIcon:
    return QIcon(asset_path("tray-icon.png"))


def _base_pixmap() -> QPixmap:
    src = QPixmap(asset_path("tray-icon.png"))
    canvas = QPixmap(ICON_SIZE, ICON_SIZE)
    canvas.fill(Qt.GlobalColor.transparent)
    if not src.isNull():
        scaled = src.scaled(ICON_SIZE, ICON_SIZE, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
        p = QPainter(canvas)
        p.drawPixmap((ICON_SIZE - scaled.width()) // 2, (ICON_SIZE - scaled.height()) // 2, scaled)
        p.end()
    return canvas


def state_icon(state: str) -> QIcon:
    if state == TRAY_OK or state not in BADGES:
        return tray_icon()
    if state in _cache:
        return _cache[state]
    pixmap = _base_pixmap()
    colour, glyph = BADGES[state]
    d = ICON_SIZE * 0.55
    rect = QRectF(ICON_SIZE - d - 1, ICON_SIZE - d - 1, d, d)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("white"), 3))
    p.setBrush(QColor(colour))
    p.drawEllipse(rect)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(int(d * 0.7))
    p.setFont(font)
    p.setPen(QColor("black" if state == TRAY_UPDATE else "white"))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, glyph)
    p.end()
    icon = QIcon(pixmap)
    _cache[state] = icon
    return icon
