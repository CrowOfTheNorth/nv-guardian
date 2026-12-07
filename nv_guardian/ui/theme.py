# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""NV Guardian's own dark look, and "Use my system colors".

The own look (the default) is Qt's Fusion style with a complete palette and a
small stylesheet, in the banner's colours, whatever the desktop uses. With
"Use my system colors" the desktop's style and palette come back.

``apply`` works while the window is open. Tested for WCAG AA contrast (4.5:1)
in tests/test_theme.py.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel

from nv_guardian.ui import resources

GREEN = "#76e01a"
GREEN_HOVER = "#8cf032"
GREEN_PRESSED = "#62bd14"
ON_GREEN = "#061006"
WINDOW = "#07100b"
SIDEBAR = "#040a07"
CARD = "#0d1a12"
FIELD = "#050c08"
BUTTON = "#12241a"
BUTTON_HOVER = "#1a3525"
BORDER = "#24432f"
BUTTON_BORDER = "#4b8a3a"
TEXT = "#eef5ef"
MUTED = "#a6b8aa"
DISABLED = "#83958a"

MIN_CONTRAST = 4.5  # WCAG AA for normal text

_ASSETS = Path(__file__).resolve().parent.parent / "assets" / "theme"
_CHECK = (_ASSETS / "check.svg").as_posix()
# KWin draws the title bar and the border. It's told which colours to use the way
# KColorSchemeManager does it: this property of the app, set before the palette
# (plasma-integration passes it on when the palette changes or a window opens).
SCHEME_PROPERTY = "KDE_COLOR_SCHEME_PATH"
SCHEME_FILE = (_ASSETS / "NVGuardian.colors").as_posix()

# Progress bars aren't in here on purpose: Fusion draws the percentage dark on the
# green part and light on the rest, which a stylesheet can't.
STYLESHEET = f"""
QWidget#sidebar {{ background: {SIDEBAR}; }}
QFrame#sidebarLine {{ background: {BORDER}; border: none; max-width: 1px; }}
QLabel#appName {{ color: {GREEN}; }}
QListWidget#nav {{ background: {SIDEBAR}; color: {TEXT}; border: none; outline: none; }}
QListWidget#nav::item {{ padding-left: 10px; border: 1px solid transparent; border-radius: 5px; }}
QListWidget#nav::item:hover {{ background: {BUTTON_HOVER}; color: {TEXT}; }}
QListWidget#nav::item:focus {{ border-color: {TEXT}; }}
QListWidget#nav::item:selected {{ background: {GREEN}; color: {ON_GREEN}; }}
QListWidget#nav::item:disabled {{ background: {SIDEBAR}; color: {DISABLED}; }}
QListWidget#nav::item:selected:disabled {{ background: {BUTTON}; color: {TEXT}; }}
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; }}
QPushButton {{ background: {BUTTON}; color: {TEXT}; border: 1px solid {BUTTON_BORDER};
               border-radius: 5px; padding: 6px 14px; }}
QPushButton:hover {{ background: {BUTTON_HOVER}; color: {TEXT}; border-color: {GREEN}; }}
QPushButton:pressed {{ background: {FIELD}; color: {TEXT}; }}
QPushButton:default {{ background: {GREEN}; color: {ON_GREEN}; border-color: {GREEN}; }}
QPushButton:default:hover {{ background: {GREEN_HOVER}; color: {ON_GREEN}; }}
QPushButton:default:pressed {{ background: {GREEN_PRESSED}; color: {ON_GREEN}; }}
QPushButton:focus {{ border-color: {TEXT}; }}
QPushButton:disabled {{ background: {CARD}; color: {DISABLED}; border-color: {BORDER}; }}
QLineEdit {{ background: {FIELD}; color: {TEXT}; border: 1px solid {BUTTON_BORDER}; border-radius: 4px; padding: 4px; }}
QLineEdit:focus {{ border-color: {GREEN}; }}
QLineEdit:disabled {{ background: {FIELD}; color: {DISABLED}; border-color: {BORDER}; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; background: {FIELD};
                                                border: 1px solid {DISABLED}; }}
QCheckBox::indicator {{ border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover,
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{ border-color: {TEXT}; }}
QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; image: url("{_CHECK}"); }}
QRadioButton::indicator:checked {{ border-color: {GREEN};
    background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5,
                                stop:0 {GREEN}, stop:0.55 {GREEN}, stop:0.65 {FIELD}, stop:1 {FIELD}); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {BORDER}; }}
QCheckBox::indicator:checked:disabled {{ background: {DISABLED}; }}
QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER}; }}
"""


def own_palette() -> QPalette:
    """Every role, so nothing of the desktop's colours shows through."""
    role = QPalette.ColorRole
    colours = {
        role.Window: WINDOW, role.WindowText: TEXT, role.Base: FIELD, role.AlternateBase: CARD,
        role.Text: TEXT, role.PlaceholderText: MUTED, role.Button: BUTTON, role.ButtonText: TEXT,
        role.BrightText: TEXT, role.ToolTipBase: CARD, role.ToolTipText: TEXT,
        role.Highlight: GREEN, role.HighlightedText: ON_GREEN, role.Accent: GREEN,
        role.Link: GREEN, role.LinkVisited: GREEN,
        role.Light: BUTTON_HOVER, role.Midlight: BUTTON_HOVER, role.Mid: BORDER,
        role.Dark: BORDER, role.Shadow: SIDEBAR,
    }
    palette = QPalette()
    for r, colour in colours.items():
        palette.setColor(QPalette.ColorGroup.All, r, QColor(colour))
    for r in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText):
        palette.setColor(QPalette.ColorGroup.Disabled, r, QColor(DISABLED))
    palette.setColor(QPalette.ColorGroup.Disabled, role.Highlight, QColor(BORDER))
    palette.setColor(QPalette.ColorGroup.Disabled, role.HighlightedText, QColor(TEXT))
    return palette


def _luminance(colour: QColor) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return (0.2126 * channel(colour.redF()) + 0.7152 * channel(colour.greenF())
            + 0.0722 * channel(colour.blueF()))


def contrast(a: QColor | str, b: QColor | str) -> float:
    """WCAG contrast ratio of two opaque colours."""
    low, high = sorted((_luminance(QColor(a)), _luminance(QColor(b))))
    return (high + 0.05) / (low + 0.05)


def _mix(a: QColor, b: QColor, percent: int) -> QColor:
    return QColor(*(round((x * percent + y * (100 - percent)) / 100) for x, y in
                    ((a.red(), b.red()), (a.green(), b.green()), (a.blue(), b.blue()))))


def readable(colour: QColor, text: QColor, window: QColor) -> QColor:
    """``colour``, moved towards ``text`` only as far as it needs to be readable."""
    for percent in range(0, 101, 5):
        mixed = _mix(text, colour, percent)
        if contrast(mixed, window) >= MIN_CONTRAST + 0.3:
            return mixed
    return QColor(text)


def _system_palette(app: QApplication) -> None:
    """The desktop's palette. Only dimmed text and links change, if they're too faint."""
    app.setPalette(QPalette())
    now = app.palette()
    role = QPalette.ColorRole
    text, window = now.color(role.WindowText), now.color(role.Window)
    changed = QPalette()
    changed.setColor(role.PlaceholderText, readable(_mix(text, window, 60), text, window))
    for link in (role.Link, role.LinkVisited):
        changed.setColor(link, readable(now.color(link), text, window))
    app.setPalette(changed)


def _used_colours() -> list[str]:
    """The colours that are written into rich text, always in the same order."""
    muted = QApplication.palette().color(QPalette.ColorRole.PlaceholderText).name()
    return [resources.status_colour(s) for s in resources.STATUS_SHADES] + [muted]


def _recolour_labels(app: QApplication, old: list[str], new: list[str]) -> None:
    """Rich text keeps the mark and link colours it was made with: make it again."""
    swap = dict(zip(old, new))
    for label in app.allWidgets():
        if not isinstance(label, QLabel):
            continue
        if label.property("statusColour"):
            mark_label(label, label.property("statusColour"))
        text = label.text()
        if "<span" not in text and "<a " not in text:
            continue
        for was, now in swap.items():
            text = text.replace(f"color:{was}", f"color:\0{now}")
        label.setText("")  # the same text again wouldn't be read again
        label.setText(text.replace("\0", ""))


def mark_label(label: QLabel, status: str) -> None:
    """A whole label in a status colour."""
    label.setProperty("statusColour", status)
    label.setStyleSheet(f"color: {resources.status_colour(status)}; font-weight: bold;")


def apply(app: QApplication, system_colours: bool) -> None:
    """Switch the look, also while windows are open."""
    if app.property("systemStyle") is None:  # the first call
        app.setProperty("systemStyle", app.style().objectName())
        app.styleHints().colorSchemeChanged.connect(lambda _scheme: _system_changed(app))
    old = _used_colours()
    resources.own_theme = not system_colours
    if system_colours:
        app.setProperty(SCHEME_PROPERTY, "")
        app.styleHints().unsetColorScheme()
        app.setStyleSheet("")
        app.setStyle(app.property("systemStyle"))
        _system_palette(app)
    else:
        app.setProperty(SCHEME_PROPERTY, SCHEME_FILE)
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)  # other desktops
        app.setStyle("Fusion")
        palette = own_palette()
        app.setPalette(palette)
        palette.setColor(QPalette.ColorRole.Base, QColor(BUTTON_HOVER))  # the part still to come
        app.setPalette(palette, "QProgressBar")
        app.setStyleSheet(STYLESHEET)
    _recolour_labels(app, old, _used_colours())


def _system_changed(app: QApplication) -> None:
    """The desktop went from light to dark or back while its colours are in use."""
    if not resources.own_theme:
        old = _used_colours()
        _system_palette(app)
        _recolour_labels(app, old, _used_colours())
