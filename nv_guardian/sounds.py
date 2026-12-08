# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sounds for the "too hot" alert (no Qt): the short ones of the desktop's sound
theme, and copies of the user's own files in ``~/.config/nv-guardian/sounds/``.

A choice is stored as "theme:<name>" or "own:<file name>"; anything else, or a sound
that's gone, means the theme's warning sound."""

from __future__ import annotations

import filecmp
import os
import shutil
import wave
from dataclasses import dataclass
from pathlib import Path

from nv_guardian.settings import config_home

SYSTEM_SOUNDS = Path("/usr/share/sounds")
THEME_TYPES = (".oga", ".ogg", ".wav")
OWN_TYPES = (".oga", ".ogg", ".wav", ".flac")
MAX_SECONDS = 3.0
MAX_OWN_BYTES = 50 * 1024 * 1024
DEFAULT_THEMES = ("ocean", "freedesktop")  # Plasma's own default, then what every desktop has
NOT_ALERTS = ("audio-channel-", "audio-test-", "theme-demo")  # speaker tests, the theme's sample
DEFAULT_NAMES = ("dialog-warning", "alarm-clock-elapsed", "dialog-error", "bell")


@dataclass(frozen=True)
class Sound:
    key: str
    label: str
    path: Path


def _ogg_seconds(path: Path) -> float | None:
    """Vorbis or Opus: the last page says how many samples there are."""
    with open(path, "rb") as f:
        head = f.read(4096)
        f.seek(max(0, path.stat().st_size - 70_000))  # a page is at most 65 kB
        tail = f.read()
    vorbis, last = head.find(b"\x01vorbis"), tail.rfind(b"OggS")
    if last < 0:
        return None
    samples = int.from_bytes(tail[last + 6:last + 14], "little", signed=True)
    if vorbis >= 0:
        rate = int.from_bytes(head[vorbis + 12:vorbis + 16], "little")
    else:
        rate = 48000 if b"OpusHead" in head else 0
    return samples / rate if rate and samples > 0 else None


def seconds(path: Path) -> float | None:
    """How long a theme's sound is, or None if it can't be read."""
    try:
        if path.suffix.lower() == ".wav":
            with wave.open(str(path)) as w:
                return w.getnframes() / w.getframerate()
        return _ogg_seconds(path)
    except (OSError, EOFError, wave.Error, ZeroDivisionError):
        return None


def chosen_theme() -> str | None:
    """The sound theme from System Settings ([Sounds] Theme= in kdeglobals), if one is set."""
    folders = [str(config_home()), *(os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":")]
    for folder in folders:
        try:
            lines = (Path(folder) / "kdeglobals").read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        group = ""
        for line in lines:
            if line.startswith("["):
                group = line.strip()
            elif group == "[Sounds]" and line.partition("=")[0].strip() == "Theme":
                theme = line.partition("=")[2].strip()
                if theme and "/" not in theme and not theme.startswith("."):
                    return theme
    return None


def theme_sounds() -> list[Sound]:
    """The short sounds of the current theme, or of the first default one that has any."""
    data = os.environ.get("XDG_DATA_HOME")
    user = (Path(data) if data and os.path.isabs(data) else Path.home() / ".local" / "share") / "sounds"
    for theme in dict.fromkeys((chosen_theme(), *DEFAULT_THEMES)):
        for top in (user, SYSTEM_SOUNDS) if theme else ():
            found: dict[str, Sound] = {}
            for f in sorted((top / theme).rglob("*"), key=lambda f: f.name.lower()):
                if (f.suffix.lower() not in THEME_TYPES or f.stem in found
                        or f.stem.startswith(NOT_ALERTS) or not f.is_file()):
                    continue
                length = seconds(f)
                if length is not None and length <= MAX_SECONDS:
                    label = f.stem.replace("-", " ").replace("_", " ").capitalize()
                    found[f.stem] = Sound(f"theme:{f.stem}", label, f)
            if found:
                return list(found.values())
    return []


def own_sounds(folder: Path) -> list[Sound]:
    try:
        files = sorted(folder.iterdir(), key=lambda f: f.name.lower())
    except OSError:
        return []
    return [Sound(f"own:{f.name}", f.name, f) for f in files
            if f.suffix.lower() in OWN_TYPES and f.is_file()]


def default_sound(sounds: list[Sound]) -> Sound | None:
    """The theme's warning sound."""
    by_key = {s.key: s for s in sounds if s.key.startswith("theme:")}
    return next((by_key[f"theme:{n}"] for n in DEFAULT_NAMES if f"theme:{n}" in by_key),
                next(iter(by_key.values()), None))


def find(key: str | None, sounds: list[Sound]) -> Sound | None:
    return next((s for s in sounds if s.key == key), None)


def add_own(source: Path, folder: Path) -> Sound:
    """Copy a file the user picked; ValueError (in plain words) if it can't be one."""
    if source.suffix.lower() not in OWN_TYPES:
        raise ValueError("Please choose an .oga, .ogg, .wav or .flac file.")
    if not source.is_file():
        raise ValueError("That file can't be used.")
    if source.stat().st_size > MAX_OWN_BYTES:
        raise ValueError("That file is too big. Please choose one under 50 MB.")
    folder.mkdir(parents=True, exist_ok=True)
    target, number = folder / source.name, 2
    while target.exists() and not filecmp.cmp(source, target, shallow=False):
        target = folder / f"{source.stem} ({number}){source.suffix}"
        number += 1
    if not target.exists():
        part = folder / f".{target.name}.part"
        try:
            shutil.copyfile(source, part)
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
    return Sound(f"own:{target.name}", target.name, target)
