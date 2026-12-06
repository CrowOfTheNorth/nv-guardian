# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""QR code of the blue-screen steps, so they can be read on a phone.

Uses the optional ``qrcode`` module (``sudo dnf install python3-qrcode``)
only to compute the module matrix; drawing is done here with Qt. Without it,
callers show the steps as large text instead (still easy to photograph).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap


def qr_matrix(text: str) -> list[list[bool]] | None:
    """The QR modules for ``text``, or None if the qrcode module isn't installed."""
    try:
        import qrcode  # type: ignore[import-not-found]
    except ImportError:
        return None
    qr = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(text)
    qr.make(fit=True)
    return [list(row) for row in qr.get_matrix()]


def qr_pixmap(text: str, size: int = 320) -> QPixmap | None:
    matrix = qr_matrix(text)
    if not matrix:
        return None
    n = len(matrix)
    scale = max(1, size // n)
    pix = QPixmap(n * scale, n * scale)
    pix.fill(QColor("white"))
    painter = QPainter(pix)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("black"))
    for y, row in enumerate(matrix):
        for x, dark in enumerate(row):
            if dark:
                painter.drawRect(x * scale, y * scale, scale, scale)
    painter.end()
    return pix
