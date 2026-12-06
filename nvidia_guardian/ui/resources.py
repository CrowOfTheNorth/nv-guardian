"""Packaged assets."""

from __future__ import annotations

from importlib.resources import as_file, files

from PySide6.QtGui import QIcon


def asset_path(name: str) -> str:
    with as_file(files("nvidia_guardian") / "assets" / name) as path:
        return str(path)


def tray_icon() -> QIcon:
    return QIcon(asset_path("tray-icon.png"))
