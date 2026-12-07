# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The About page (bottom of the sidebar): what NV Guardian is, who it builds
on, and how to support it. The only place with the "Support" button; never in
popups, the tray, setup or uninstall.

Every web address comes from ``nv_guardian.links``.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from nv_guardian import __version__, links
from nv_guardian.constants import APP_NAME
from nv_guardian.ui.main_window import bold_font, card, page_title
from nv_guardian.ui.resources import app_icon

DESCRIPTION = (
    "Keeps the Universal Blue signed NVIDIA driver up to date on Fedora, so anti-cheat "
    "games such as Fortnite can run with Secure Boot on. It checks for new drivers, asks "
    "before installing anything, and walks you through setup.")
SUPPORT_BUTTON = "Support NV Guardian ❤"
SUPPORT_TEXT = ("NV Guardian is free. If it saves you time, you can support its "
                "development on GitHub Sponsors.")
UBLUE_NOTE = ("NV Guardian relies on Universal Blue's signed drivers. Consider supporting "
              'them too: <a href="{url}">universal-blue.org</a>')
CREDITS = [
    ("Universal Blue", links.UBLUE_URL, "builds and signs the NVIDIA driver"),
    ("negativo17", links.NEGATIVO17_URL, "NVIDIA driver packaging (nvidia-driver-selinux)"),
    ("AmilieFOSS and deandark (FortniteOnLinux)", links.FORTNITE_ON_LINUX_URL,
     "the first scripts that used Universal Blue's signed driver on Fedora"),
    ("nvidia-flatpak-sync", links.FLATPAK_SYNC_URL,
     "keeps Flatpak's NVIDIA runtimes in step with the driver (MIT)"),
]
LICENSE_TEXT = "License: GPL-3.0-or-later"
COPYRIGHT_TEXT = "Copyright (C) 2026 CrowOfTheNorth"


def _note(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    return label


def _link(text: str, url: str | None) -> str:
    return f'<a href="{url}">{text}</a>' if url else text


class AboutPage(QWidget):
    url_requested = Signal(str)   # the controller opens it with QDesktopServices

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(96, 96))
        head.addWidget(icon, alignment=Qt.AlignmentFlag.AlignTop)
        names = QVBoxLayout()
        names.addWidget(page_title(APP_NAME))
        self.version_label = QLabel(f"Version {__version__}")
        names.addWidget(self.version_label)
        names.addStretch()
        head.addLayout(names, 1)
        layout.addLayout(head)
        layout.addWidget(_note(DESCRIPTION))

        row = QHBoxLayout()
        self.repo_button = QPushButton("Project page")
        self.repo_button.clicked.connect(lambda: self.url_requested.emit(links.REPO_URL))
        self.issues_button = QPushButton("Report a problem")
        self.issues_button.clicked.connect(lambda: self.url_requested.emit(links.ISSUES_URL))
        for b in (self.repo_button, self.issues_button):
            row.addWidget(b)
        row.addStretch()
        layout.addLayout(row)

        box, sl = card()
        sl.addWidget(_note(SUPPORT_TEXT))
        self.support_button = QPushButton(SUPPORT_BUTTON)
        self.support_button.clicked.connect(lambda: self.url_requested.emit(links.SPONSORS_URL))
        sl.addWidget(self.support_button, alignment=Qt.AlignmentFlag.AlignLeft)
        self.ublue_note = _note(UBLUE_NOTE.format(url=links.UBLUE_URL))
        self.ublue_note.setTextFormat(Qt.TextFormat.RichText)
        self.ublue_note.linkActivated.connect(self.url_requested.emit)
        sl.addWidget(self.ublue_note)
        layout.addWidget(box)

        box, cl = card()
        title = QLabel("Credits")
        title.setFont(bold_font(title))
        cl.addWidget(title)
        for name, url, what in CREDITS:
            label = _note(f"{_link(name, url)}: {what}")
            label.setTextFormat(Qt.TextFormat.RichText)
            label.linkActivated.connect(self.url_requested.emit)
            cl.addWidget(label)
        layout.addWidget(box)
        layout.addWidget(_note(f"{COPYRIGHT_TEXT} · {LICENSE_TEXT}"))
