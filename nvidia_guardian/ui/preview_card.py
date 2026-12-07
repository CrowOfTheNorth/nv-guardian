# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Which other programs go along with the driver: the same card on the
Uninstall page and in Settings ("Go back to the RPM Fusion driver"). The page
keeps its button off until ``ready()``, so nobody starts without seeing it.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from nvidia_guardian.uninstall import Preview

PREVIEW_CHECKING = "Checking whether other programs need the NVIDIA driver…"
PREVIEW_FAILED = ("NV Guardian couldn't check whether other programs need the NVIDIA driver. Any "
                  "that do will be removed along with it.")
PREVIEW_NONE = "No other programs will be removed along with the driver."
PREVIEW_ONE = "This program needs the NVIDIA driver and will be removed too:"
PREVIEW_MANY = "These {n} programs need the NVIDIA driver and will be removed too:"
PREVIEW_MAYBE = ("These programs use the NVIDIA driver. They'll only be removed if they don't work "
                 "with RPM Fusion's driver:")
PREVIEW_DECIDE = "If you still need any of them, choose {button}."
PREVIEW_SHORT = 8  # programs listed before "Show all"


class PreviewCard(QWidget):
    def __init__(self, way_out: str, parent: QWidget | None = None) -> None:
        """``way_out``: the page's button for not going on."""
        super().__init__(parent)
        self._way_out = way_out
        self._preview: Preview | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)  # package summaries
        self.more_button = QPushButton()
        self.more_button.clicked.connect(lambda: self._show(everything=True))
        layout.addWidget(self.label)
        layout.addWidget(self.more_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.start()

    def start(self) -> None:
        self._preview = None
        self.label.setText(PREVIEW_CHECKING)
        self.more_button.setVisible(False)

    def ready(self) -> bool:
        return self._preview is not None

    def set_preview(self, preview: Preview) -> None:
        self._preview = preview
        self._show()

    def _show(self, everything: bool = False) -> None:
        p = self._preview
        if not p.ok:
            self.label.setText(PREVIEW_FAILED)
            return
        lines, hidden = [], 0
        for intro, programs in ((PREVIEW_ONE if len(p.removed) == 1
                                 else PREVIEW_MANY.format(n=len(p.removed)), p.removed),
                                (PREVIEW_MAYBE, p.maybe)):
            if programs:
                shown = programs if everything else programs[:PREVIEW_SHORT]
                hidden += len(programs) - len(shown)
                lines += [intro, *(f"• {prog.text()}" for prog in shown)]
        if lines:
            lines.append(PREVIEW_DECIDE.format(button=self._way_out))
        self.label.setText("\n".join(lines or [PREVIEW_NONE]))
        self.more_button.setText(f"Show {hidden} more")
        self.more_button.setVisible(hidden > 0)
