"""The one NV Guardian window (plan: "UI layout: one main window").

A left sidebar (icon, name, sections) and a ``QStackedWidget`` of pages:
Home, Driver update, Game compatibility, Setup, Settings. Tray items, popup
buttons and in-app buttons all come here via ``show_page``; nothing else
opens a window except the system password prompt.

Pages are laid out from the top in a readable-width column; extra space
goes below the content (``page_column``), never between sections.

Clicking a section emits ``page_requested``; the controller fills the page
with fresh data and calls ``show_page``. While a root action runs the
sidebar is disabled (``set_nav_enabled``).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, QSize, Qt, Signal
from PySide6.QtGui import QCloseEvent, QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from nvidia_guardian.constants import APP_NAME
from nvidia_guardian.ui.resources import app_icon, status_colour

log = logging.getLogger(__name__)

PAGE_HOME = "home"
PAGE_UPDATE = "update"
PAGE_COMPAT = "compat"
PAGE_SETUP = "setup"
PAGE_SETTINGS = "settings"
PAGES = (
    (PAGE_HOME, "Home"),
    (PAGE_UPDATE, "Driver update"),
    (PAGE_COMPAT, "Game compatibility"),
    (PAGE_SETUP, "Setup"),
    (PAGE_SETTINGS, "Settings"),
)

WINDOW_SIZE = QSize(940, 720)
WINDOW_MIN_SIZE = QSize(820, 600)
COLUMN_MAX_WIDTH = 680
SIDEBAR_WIDTH = 210


def title_font(widget: QWidget, scale: float = 1.6) -> QFont:
    font = QFont(widget.font())
    font.setPointSizeF(font.pointSizeF() * scale)
    font.setBold(True)
    return font


def bold_font(widget: QWidget) -> QFont:
    font = QFont(widget.font())
    font.setBold(True)
    return font


def page_title(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setFont(title_font(label))
    return label


def card() -> tuple[QFrame, QVBoxLayout]:
    """A framed box for one group of content."""
    frame = QFrame()
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(8)
    return frame, layout


def page_column(content: QWidget) -> QScrollArea:
    """Wrap a page: readable width, laid out from the top, spare space below."""
    holder = QWidget()
    outer = QVBoxLayout(holder)
    outer.setContentsMargins(28, 22, 28, 22)
    row = QHBoxLayout()
    content.setMaximumWidth(COLUMN_MAX_WIDTH)
    row.addWidget(content, 1)
    row.addStretch(0)
    outer.addLayout(row)
    outer.addStretch(1)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setWidget(holder)
    return scroll


class MainWindow(QMainWindow):
    page_requested = Signal(str)   # the user picked a section in the sidebar
    closed = Signal()              # hidden by the user (geometry worth saving)

    def __init__(self, label: str = "", fetcher=None, detect_fn=None) -> None:
        """``fetcher``: release-notes fetcher for the update page (tests pass a
        fake); ``detect_fn``: GPU detection for the Home page."""
        super().__init__()
        self._label = label
        self.setWindowTitle(f"{APP_NAME} [{label}]" if label else APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(WINDOW_SIZE)
        self.setMinimumSize(WINDOW_MIN_SIZE)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 18, 12, 12)
        side.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(64, 64))
        icon.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        name = QLabel(APP_NAME)
        name.setFont(title_font(name, 1.25))
        name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(icon)
        side.addWidget(name)
        if label:
            tag = QLabel(label)
            tag.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            tag.setStyleSheet(f"color: {status_colour('fail')}; font-weight: bold;")
            side.addWidget(tag)
        self.nav = QListWidget()
        self.nav.setFrameShape(QFrame.Shape.NoFrame)
        self.nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for key, text in PAGES:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(QSize(0, 36))
            self.nav.addItem(item)
        self.nav.setStyleSheet("QListWidget { background: transparent; }")
        self.nav.currentRowChanged.connect(self._on_nav)
        side.addWidget(self.nav, 1)

        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}
        self._contents: dict[str, QWidget] = {}
        for key, _text in PAGES:
            placeholder = QLabel("Loading…")
            self.add_page(key, placeholder)

        layout.addWidget(sidebar)
        layout.addWidget(line)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self._showing = PAGE_HOME
        self._select_nav(PAGE_HOME)

        # The pages (imported here: they use this module's layout helpers).
        from nvidia_guardian.driver_info import detect
        from nvidia_guardian.ui.home_page import HomePage
        from nvidia_guardian.ui.pages import CompatibilityPage, SettingsPage
        from nvidia_guardian.ui.update_page import UpdatePage

        self.home = HomePage(detect_fn or detect)
        self.add_page(PAGE_HOME, self.home)
        self.update_page = UpdatePage(host=self, fetcher=fetcher, parent=self)
        self.compat = CompatibilityPage()
        self.add_page(PAGE_COMPAT, self.compat)
        self.settings_page = SettingsPage()
        self.add_page(PAGE_SETTINGS, self.settings_page)
        # The Setup page is added by the setup assistant (it needs the controller).
        self.stack.setCurrentWidget(self._pages[PAGE_HOME])

    # ---- pages ------------------------------------------------------------------

    def add_page(self, key: str, content: QWidget) -> None:
        """Put ``content`` (a page's top-level widget) in the stack for ``key``."""
        old = self._pages.get(key)
        wrapped = page_column(content)
        if old is not None:
            index = self.stack.indexOf(old)
            self.stack.insertWidget(index, wrapped)
            if self.stack.currentWidget() is old:
                self.stack.setCurrentWidget(wrapped)
            self.stack.removeWidget(old)
            old.setParent(None)
        else:
            self.stack.addWidget(wrapped)
        self._pages[key] = wrapped
        self._contents[key] = content

    def content(self, key: str) -> QWidget:
        return self._contents[key]

    def show_page(self, key: str, front: bool = True) -> None:
        self._showing = key
        self.stack.setCurrentWidget(self._pages[key])
        self._select_nav(key)
        if front:
            self.bring_to_front()

    def current_page(self) -> str:
        return self._showing

    def is_showing(self, key: str) -> bool:
        return self.isVisible() and self._showing == key

    def bring_to_front(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def set_nav_enabled(self, enabled: bool) -> None:
        self.nav.setEnabled(enabled)

    def nav_texts(self) -> list[str]:
        return [self.nav.item(i).text() for i in range(self.nav.count())]

    # ---- geometry -----------------------------------------------------------------

    def geometry_hex(self) -> str:
        return bytes(self.saveGeometry().data()).hex()

    def restore_geometry_hex(self, value: str | None) -> None:
        if not value:
            return
        try:
            self.restoreGeometry(QByteArray(bytes.fromhex(value)))
        except ValueError:
            log.info("ignoring unreadable saved window geometry")

    # ---- internals ----------------------------------------------------------------

    def _select_nav(self, key: str) -> None:
        for i in range(self.nav.count()):
            if self.nav.item(i).data(Qt.ItemDataRole.UserRole) == key:
                self.nav.blockSignals(True)
                self.nav.setCurrentRow(i)
                self.nav.blockSignals(False)
                return

    def _on_nav(self, row: int) -> None:
        if row < 0:
            return
        key = self.nav.item(row).data(Qt.ItemDataRole.UserRole)
        self._select_nav(self._showing)  # the controller switches once the page is ready
        self.page_requested.emit(key)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt name)
        self.closed.emit()
        super().closeEvent(event)
