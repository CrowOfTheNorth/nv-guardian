# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""NV Guardian's own look, "Use my system colors", and WCAG AA contrast (4.5:1)."""

import configparser
import json
import re
from collections import Counter

import pytest
from conftest import wait_until
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPalette
from PySide6.QtWidgets import QAbstractButton, QCheckBox, QLabel, QRadioButton

from nv_guardian.settings import Settings, load_settings
from nv_guardian.ui import resources, theme
from nv_guardian.ui.main_window import MainWindow

AA = 4.5
R, G = QPalette.ColorRole, QPalette.ColorGroup


@pytest.fixture
def look(qapp):
    """Switch looks; afterwards the app is as other tests expect it."""
    style = qapp.style().objectName()
    yield lambda system: theme.apply(qapp, system)
    qapp.styleHints().unsetColorScheme()
    qapp.setStyleSheet("")
    qapp.setStyle(style)
    qapp.setPalette(QPalette())
    qapp.setProperty(theme.SCHEME_PROPERTY, None)
    resources.own_theme = False


def test_contrast_matches_wcag():
    assert theme.contrast("#000000", "#ffffff") == pytest.approx(21)
    assert theme.contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)


def test_palette_contrast(qapp):
    p = theme.own_palette()
    for group in (G.Active, G.Inactive, G.Disabled):
        for text, backs in ((R.WindowText, (R.Window, R.AlternateBase)), (R.Text, (R.Base, R.AlternateBase)),
                            (R.PlaceholderText, (R.Window, R.Base, R.AlternateBase)),
                            (R.ButtonText, (R.Button,)), (R.HighlightedText, (R.Highlight, R.Accent)),
                            (R.Link, (R.Window, R.Base, R.AlternateBase)),
                            (R.LinkVisited, (R.Window, R.AlternateBase)), (R.ToolTipText, (R.ToolTipBase,))):
            for back in backs:
                if group == G.Disabled and back == R.Accent:
                    continue  # nothing writes on it
                assert theme.contrast(p.color(group, text), p.color(group, back)) >= AA, (group, text, back)


def test_stylesheet_contrast():
    """Every rule with a text colour, on its own background or on all a label can be on."""
    seen = 0
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", theme.STYLESHEET):
        rule = dict(re.findall(r"(?:^|;)\s*([\w-]+):\s*(#[0-9a-f]{6})", body))
        if "color" in rule:
            backs = [rule["background"]] if "background" in rule else [theme.WINDOW, theme.SIDEBAR, theme.CARD]
            assert min(theme.contrast(rule["color"], b) for b in backs) >= AA, selector.strip()
            seen += 1
    assert seen >= 12


def test_status_colours_on_every_background():
    for colour in resources.OWN_SHADES.values():
        for back in (theme.WINDOW, theme.SIDEBAR, theme.CARD, theme.FIELD):
            assert theme.contrast(colour, back) >= AA


def test_progress_bar_contrast():
    assert theme.contrast(theme.TEXT, theme.BUTTON_HOVER) >= AA and theme.contrast(theme.ON_GREEN, theme.GREEN) >= AA


@pytest.mark.parametrize("text, window", [("#232629", "#eff0f1"), ("#fcfcfc", "#202326"), ("#000000", "#ffffff")])
def test_dimmed_text_and_links_are_readable_with_system_colours(qapp, look, text, window):
    for colour in ("#0057ae", "#a9c3ff", window):  # the first is KDE's link blue, too dark on a dark window
        assert theme.contrast(theme.readable(QColor(colour), QColor(text), QColor(window)), window) >= AA
    look(True)
    p = qapp.palette()
    for role in (R.PlaceholderText, R.Link, R.LinkVisited):
        assert theme.contrast(p.color(role), p.color(R.Window)) >= AA


def _drawn_contrast(widget) -> float:
    """The strongest contrast between the background that was drawn and the text."""
    image = widget.window().grab(widget.rect().translated(widget.mapTo(widget.window(), widget.rect().topLeft()))).toImage()
    skip = 24 if isinstance(widget, (QCheckBox, QRadioButton)) else 3  # the box, the frame
    image = image.convertToFormat(QImage.Format.Format_RGB32).copy(skip, 3, image.width() - skip - 3, image.height() - 6)
    pixels = Counter(memoryview(image.constBits()).cast("I"))
    back = QColor(pixels.most_common(1)[0][0])
    return max(theme.contrast(QColor(c), back) for c in pixels)


@pytest.mark.parametrize("system", [False, True])
@pytest.mark.parametrize("name", ["update-available", "up-to-date", "update-interrupted", "offline", "setup-fresh",
                                  "uninstall"])
def test_text_on_every_page_as_drawn(qapp, look, scenario, name, system):
    if not QFontDatabase.families():
        pytest.skip("no fonts here, so no text is drawn")
    from nv_guardian.backend import make_backend
    from nv_guardian.controller import AppController
    from nv_guardian.ui.notifications import NotificationManager
    from nv_guardian.ui.tray import TrayIcon

    look(system)
    folder = scenario(name)
    main = MainWindow(label="FAKE BACKEND")
    controller = AppController(make_backend(str(folder)), TrayIcon(), NotificationManager(), main,
                               settings_file=folder / "settings.json", autostart_file=folder / "autostart.desktop")
    controller.start()
    assert wait_until(qapp, lambda: controller.snapshot is not None)
    main.resize(940, 2400)
    main.show()
    checked, bad = 0, []
    for page in main._pages:
        main.show_page(page)
        qapp.processEvents()
        for w in main.findChildren(QLabel) + main.findChildren(QAbstractButton):
            if not w.isVisible() or not w.text().strip() or w.visibleRegion().isEmpty():
                continue
            if system and not w.isEnabled():
                continue  # the desktop's own look for what can't be clicked
            checked += 1
            if (ratio := _drawn_contrast(w)) < AA:
                bad.append((page, w.text()[:50], round(ratio, 2)))
    controller.stop()
    main.close()
    assert checked > 40 and bad == []


def _scheme() -> dict[str, dict[str, str]]:
    parser = configparser.ConfigParser()
    parser.optionxform = str
    parser.read(theme.SCHEME_FILE)
    return {name: {k: QColor(*map(int, v.split(","))).name() for k, v in parser[name].items()}
            for name in parser.sections() if name != "General"}


def test_title_bar_scheme_matches_the_theme():
    s = _scheme()
    assert (s["WM"]["activeBackground"], s["WM"]["activeForeground"]) == (theme.WINDOW, theme.TEXT)
    assert "Colors:Header" not in s  # KWin would ignore [WM]
    for name, back, text in (("Window", theme.WINDOW, theme.TEXT), ("View", theme.FIELD, theme.TEXT),
                             ("Button", theme.BUTTON, theme.TEXT), ("Selection", theme.GREEN, theme.ON_GREEN)):
        assert (s[f"Colors:{name}"]["BackgroundNormal"], s[f"Colors:{name}"]["ForegroundNormal"]) == (back, text)
    known = {v for v in vars(theme).values() if isinstance(v, str) and v.startswith("#")} | set(resources.OWN_SHADES.values())
    assert {c for group in s.values() for c in group.values()} <= known


def test_title_bar_scheme_contrast():
    for name, g in _scheme().items():
        if name == "WM":
            pairs = [(g["activeForeground"], g["activeBackground"]), (g["inactiveForeground"], g["inactiveBackground"])]
        else:
            pairs = [(v, g["BackgroundNormal"]) for k, v in g.items() if k.startswith("Foreground")]
        assert min(theme.contrast(*p) for p in pairs) >= AA, name


def test_checkmark_is_there():
    assert f'url("{theme._CHECK}")' in theme.STYLESHEET and QImage(theme._CHECK).isNull() is False


def test_own_look_is_the_default():
    assert Settings().use_system_colors is False
    assert Settings.from_dict({"use_system_colors": "yes"}).use_system_colors is False


def test_switching_in_settings(qapp, look, scenario):
    """At once, saved, and marks and links that are already on screen change too."""
    from nv_guardian.backend import make_backend
    from nv_guardian.controller import AppController
    from nv_guardian.ui.notifications import NotificationManager
    from nv_guardian.ui.tray import TrayIcon

    look(False)
    folder = scenario("up-to-date")
    main = MainWindow(label="FAKE BACKEND")
    file = folder / "settings.json"
    controller = AppController(make_backend(str(folder)), TrayIcon(), NotificationManager(), main,
                               settings_file=file, autostart_file=folder / "autostart.desktop")
    mark = QLabel(f'<span style="color:{resources.status_colour("pass")}">✔</span> fine', main)
    controller.start()
    main.show()
    controller.open_settings()
    box = main.settings_page.system_colors
    assert box.text() == "Use my system colors" and not box.isChecked()
    assert qapp.palette().color(R.Window) == QColor(theme.WINDOW) and theme.GREEN in mark.text()

    assert qapp.property("KDE_COLOR_SCHEME_PATH") == theme.SCHEME_FILE  # the title bar
    box.click()
    assert qapp.property("KDE_COLOR_SCHEME_PATH") == ""
    assert load_settings(file).use_system_colors is True
    assert qapp.styleSheet() == "" and qapp.palette().color(R.Window) != QColor(theme.WINDOW)
    assert resources.status_colour("pass") in mark.text() and theme.GREEN not in mark.text()

    box.click()
    assert json.loads(file.read_text())["use_system_colors"] is False
    assert qapp.property("KDE_COLOR_SCHEME_PATH") == theme.SCHEME_FILE
    assert qapp.palette().color(R.Highlight) == QColor(theme.GREEN) and theme.GREEN in mark.text()
    controller.stop()
    main.close()
