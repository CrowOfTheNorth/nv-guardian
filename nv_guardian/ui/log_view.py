# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The "Show details" box: stays at the newest line while a step runs, unless the
user has scrolled up. Scrolling back down to the end makes it follow again.

``QPlainTextEdit`` only does that while it's visible, and these boxes are usually
folded when the output starts.
"""

from __future__ import annotations

from PySide6.QtWidgets import QPlainTextEdit, QWidget


class LogView(QPlainTextEdit):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self._following = True
        self._own_change = False
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self._on_scrolled)
        bar.rangeChanged.connect(lambda *_: self._to_end())

    def following(self) -> bool:
        return self._following

    def follow(self) -> None:
        """A new step starts: show its output, wherever the box was."""
        self._following = True
        self._to_end()

    def append_line(self, line: str) -> None:
        bar = self.verticalScrollBar()
        before = bar.value()
        self._own_change = True
        try:
            self.appendPlainText(line)
            if not self._following:
                bar.setValue(before)
        finally:
            self._own_change = False
        self._to_end()

    def show_from_top(self, text: str) -> None:
        """Something to read from its beginning."""
        self._own_change = True
        try:
            self.setPlainText(text)
            self._following = False
            self.verticalScrollBar().setValue(0)
        finally:
            self._own_change = False

    def showEvent(self, event) -> None:  # noqa: N802 (Qt)
        bar = self.verticalScrollBar()
        before = bar.value()
        self._own_change = True
        try:
            super().showEvent(event)  # can jump to the text cursor
            if not self._following:
                bar.setValue(before)
        finally:
            self._own_change = False
        self._to_end()

    def _to_end(self) -> None:
        if not self._following:
            return
        bar = self.verticalScrollBar()
        self._own_change = True
        try:
            bar.setValue(bar.maximum())
        finally:
            self._own_change = False

    def _on_scrolled(self, value: int) -> None:
        if not self._own_change and self.isVisible():
            self._following = value >= self.verticalScrollBar().maximum()
