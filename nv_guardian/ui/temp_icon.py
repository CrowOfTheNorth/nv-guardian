# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The tray icon with the GPU temperature: the full-size shield, the number tight in the
lower-right corner, and the status dot in the upper right.

The digits are drawn as outlines and placed by what's really inked (the dark edge
included), not by the font's line height and spacing, so nothing is cut off or floats."""

from __future__ import annotations

from typing import NamedTuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPixmap,
    QTransform,
)

from nv_guardian.gpu_temp import NORMAL
from nv_guardian.icons import best_icon_file
from nv_guardian.ui.resources import BADGE_COLOURS, NUMBER_COLOURS, NUMBER_EDGE, draw_badge

DIMMED = 0.25         # what's left of the number in the darker half of a blink
NUMBER_HEIGHT = 0.54  # of the icon
# Trays at 100%, and what they ask for on scaled screens.
TRAY_SIZES = (16, 22, 24, 32, 48)
USUAL_SCALES = (1.0, 1.25, 1.5, 2.0)


class TempLook(NamedTuple):
    """Everything the icon depends on: a new one is drawn only if this changes."""
    temp: int
    band: int = NORMAL
    dimmed: bool = False


def _font() -> QFont:
    families = QFontDatabase.families()
    font = QFont(next((f for f in ("Noto Sans", "DejaVu Sans") if f in families), QFont().family()))
    font.setPixelSize(200)  # scaled as an outline, so it's exact at every size
    font.setWeight(QFont.Weight.Bold)
    font.setStretch(QFont.Stretch.SemiCondensed)
    return font


def _outline(text: str) -> QPainterPath:
    path = QPainterPath()
    path.addText(QPointF(0, 0), _font(), text)
    return path


def edge_width(px: int) -> float:
    return max(1.0, px * 0.045)


def inked(path: QPainterPath, px: int) -> QRectF:
    """What's drawn: the digits and the dark edge around them."""
    edge = edge_width(px)
    return path.boundingRect().adjusted(-edge, -edge, edge, edge)


def number_path(px: int, temp: int) -> QPainterPath:
    number, zero = _outline(str(temp)), _outline("0").boundingRect()
    # All two-digit numbers have one size; only three digits are smaller.
    widest = max(_outline("00°").boundingRect().width(), number.boundingRect().width())
    if not zero.height() or not widest:
        return QPainterPath()  # no usable font
    scale = min(px * NUMBER_HEIGHT / zero.height(), (px - 2 * edge_width(px)) / widest)
    number = QTransform.fromScale(scale, scale).map(number)
    ink = inked(number, px)
    return number.translated(px - ink.right(), px - ink.bottom())


def _shield(px: int) -> QImage:
    image = QImage(best_icon_file(px))
    if image.width() != px:
        image = image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def draw(px: int, look: TempLook, state: str) -> QImage:
    """``px``: real pixels. Only the number is dimmed, never the shield or the dot."""
    image = _shield(px)
    path = number_path(px, look.temp)
    stroker = QPainterPathStroker()
    stroker.setWidth(2 * edge_width(px))
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    number = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    number.fill(0)
    p = QPainter(number)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.fillPath(stroker.createStroke(path).united(path), QColor(NUMBER_EDGE))
    p.fillPath(path, QColor(NUMBER_COLOURS[look.band]))
    p.end()
    p = QPainter(image)
    p.setOpacity(DIMMED if look.dimmed else 1.0)
    p.drawImage(0, 0, number)
    p.end()
    if state in BADGE_COLOURS:
        draw_badge(image, px, BADGE_COLOURS[state], upper=True)
    return image


def pixel_sizes() -> list[int]:
    """Every tray size in real pixels, for the usual scales and the screens' own."""
    scales = {*USUAL_SCALES, *(s.devicePixelRatio() for s in QGuiApplication.screens())}
    return sorted({round(size * scale) for size in TRAY_SIZES for scale in scales})


def temperature_icon(look: TempLook, state: str) -> QIcon:
    icon = QIcon()
    for px in pixel_sizes():
        icon.addPixmap(QPixmap.fromImage(draw(px, look, state)))
    return icon
