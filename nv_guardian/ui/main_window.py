# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The one NV Guardian window.

A left sidebar (icon, name, sections, and About at the bottom) and a
``QStackedWidget`` of pages: Home, Driver update, Game compatibility, Setup,
Settings, About, and two that aren't in the sidebar: Uninstall (opens from the
app menu's "Uninstall NV Guardian" entry or from Settings) and GPU temperature
(from Settings). Tray items, popup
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
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from nv_guardian.constants import APP_NAME, WAIT_TEXT
from nv_guardian.ui.resources import app_icon
from nv_guardian.ui.theme import mark_label

log = logging.getLogger(__name__)

PAGE_HOME = "home"
PAGE_UPDATE = "update"
PAGE_COMPAT = "compat"
PAGE_SETUP = "setup"
PAGE_SETTINGS = "settings"
PAGE_ABOUT = "about"
PAGE_UNINSTALL = "uninstall"
PAGE_TEMPERATURE = "temperature"
PAGES = (
    (PAGE_HOME, "Home"),
    (PAGE_UPDATE, "Driver update"),
    (PAGE_COMPAT, "Game compatibility"),
    (PAGE_SETUP, "Setup"),
    (PAGE_SETTINGS, "Settings"),
)
BOTTOM_PAGES = ((PAGE_ABOUT, "About"),)
HIDDEN_PAGES = (PAGE_UNINSTALL, PAGE_TEMPERATURE)
# A page that belongs to a section: that one stays highlighted.
NAV_PARENT = {PAGE_TEMPERATURE: PAGE_SETTINGS}

TEST_MODE_TAG = "TEST MODE\n(no NVIDIA graphics card)"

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
    frame.setObjectName("card")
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
    page_shown = Signal(str)       # also if it was showing already
    closed = Signal()              # hidden by the user (geometry worth saving)

    def __init__(self, label: str = "", fetcher=None, detect_fn=None) -> None:
        """``fetcher``: release-notes fetcher for the update page (tests pass a
        fake); ``detect_fn``: GPU detection for the Home page."""
        super().__init__()
        self._label = label
        self.may_close = lambda: True  # TrayWatch: not during a driver operation without a tray
        self.wait_box: QMessageBox | None = None
        self.setWindowTitle(f"{APP_NAME} [{label}]" if label else APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(WINDOW_SIZE)
        self.setMinimumSize(WINDOW_MIN_SIZE)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(12, 18, 12, 12)
        side.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(64, 64))
        icon.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        name = QLabel(APP_NAME)
        name.setObjectName("appName")
        name.setFont(title_font(name, 1.25))
        name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(icon)
        side.addWidget(name)
        if label:
            tag = QLabel(label)
            tag.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            mark_label(tag, "fail")
            side.addWidget(tag)
        self.test_tag = QLabel(TEST_MODE_TAG)
        self.test_tag.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.test_tag.setWordWrap(True)
        mark_label(self.test_tag, "fail")
        self.test_tag.setVisible(False)
        side.addWidget(self.test_tag)
        self.nav = self._nav_list(PAGES)
        side.addWidget(self.nav, 1)
        self.nav_bottom = self._nav_list(BOTTOM_PAGES)
        self.nav_bottom.setFixedHeight(40 * len(BOTTOM_PAGES))
        side.addWidget(self.nav_bottom)

        line = QFrame()
        line.setObjectName("sidebarLine")
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)

        self.stack = QStackedWidget()
        self._pages: dict[str, QWidget] = {}
        self._contents: dict[str, QWidget] = {}
        for key in [k for k, _t in PAGES + BOTTOM_PAGES] + list(HIDDEN_PAGES):
            placeholder = QLabel("Loading…")
            self.add_page(key, placeholder)

        layout.addWidget(sidebar)
        layout.addWidget(line)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self._showing = PAGE_HOME
        self._select_nav(PAGE_HOME)

        # The pages (imported here: they use this module's layout helpers).
        from nv_guardian.driver_info import detect
        from nv_guardian.ui.home_page import HomePage
        from nv_guardian.ui.about_page import AboutPage
        from nv_guardian.ui.pages import CompatibilityPage, SettingsPage
        from nv_guardian.ui.temperature_page import TemperaturePage
        from nv_guardian.ui.uninstall_page import UninstallPage
        from nv_guardian.ui.update_page import UpdatePage

        self.home = HomePage(detect_fn or detect)
        self.add_page(PAGE_HOME, self.home)
        self.update_page = UpdatePage(host=self, fetcher=fetcher, parent=self)
        self.compat = CompatibilityPage()
        self.add_page(PAGE_COMPAT, self.compat)
        self.settings_page = SettingsPage()
        self.add_page(PAGE_SETTINGS, self.settings_page)
        self.about = AboutPage()
        self.add_page(PAGE_ABOUT, self.about)
        self.uninstall = UninstallPage()
        self.add_page(PAGE_UNINSTALL, self.uninstall)
        self.temperature = TemperaturePage()
        self.add_page(PAGE_TEMPERATURE, self.temperature)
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
        self.page_shown.emit(key)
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

    def set_test_mode(self, on: bool) -> None:
        """nv-guardian-cli's TEST_NO_GPU=1 is set: say so on every page."""
        self.test_tag.setVisible(on)

    def set_nav_enabled(self, enabled: bool) -> None:
        self.nav.setEnabled(enabled)
        self.nav_bottom.setEnabled(enabled)

    def nav_texts(self) -> list[str]:
        return [lst.item(i).text() for lst in (self.nav, self.nav_bottom)
                for i in range(lst.count())]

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

    def _nav_list(self, pages) -> QListWidget:
        nav = QListWidget()
        nav.setObjectName("nav")
        nav.setFrameShape(QFrame.Shape.NoFrame)
        nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        for key, text in pages:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setSizeHint(QSize(0, 36))
            nav.addItem(item)
        nav.viewport().setAutoFillBackground(False)  # the window's colour, not a list's
        # Arrow keys move the current row; a click on the row that is current
        # but not highlighted (About or Uninstall is showing) is a click too.
        nav.currentRowChanged.connect(lambda row, n=nav: self._on_nav(n, row))
        nav.itemClicked.connect(lambda item, n=nav: self._on_nav(n, n.row(item)))
        nav.itemActivated.connect(lambda item, n=nav: self._on_nav(n, n.row(item)))
        return nav

    def _select_nav(self, key: str) -> None:
        """Highlight ``key`` (or the section it belongs to) in whichever list has it
        (none for the Uninstall page).

        The other list keeps its current row and only loses the highlight: a
        list with no current row picks its first row by itself when it gets
        focus, which would switch pages on its own."""
        key = NAV_PARENT.get(key, key)
        for nav in (self.nav, self.nav_bottom):
            row = next((i for i in range(nav.count())
                        if nav.item(i).data(Qt.ItemDataRole.UserRole) == key), -1)
            nav.blockSignals(True)
            if row >= 0:
                nav.setCurrentRow(row)
            elif nav.currentRow() < 0 and nav.count():
                nav.setCurrentRow(0)
            if row < 0:
                nav.clearSelection()
                if nav.hasFocus():
                    nav.clearFocus()  # no focus frame on a section that isn't showing
            nav.blockSignals(False)

    def _on_nav(self, nav: QListWidget, row: int) -> None:
        # A list with no current row (About or Uninstall is showing) picks its
        # first row by itself when it gets focus, even while the window closes:
        # only follow it while the window is on screen.
        if row < 0 or not self.isVisible():
            return
        key = nav.item(row).data(Qt.ItemDataRole.UserRole)
        if key == self._showing:
            return  # already there (a click also changes the current row)
        self._select_nav(self._showing)  # the controller switches once the page is ready
        self.page_requested.emit(key)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt name)
        if not self.may_close():
            event.ignore()
            self.say_wait()
            return
        self.closed.emit()
        super().closeEvent(event)

    def say_wait(self) -> None:
        if self.wait_box is None:
            self.wait_box = QMessageBox(QMessageBox.Icon.Information, APP_NAME, WAIT_TEXT,
                                        QMessageBox.StandardButton.Ok, self)
        self.wait_box.open()  # doesn't block: the operation's progress goes on behind it
