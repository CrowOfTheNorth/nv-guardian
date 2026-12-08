# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Plays the "too hot" sound with ``pw-play`` (PipeWire), one at a time."""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

log = logging.getLogger(__name__)

MAX_PLAY_MS = 5_000
NO_PLAYER = "Sounds can't be played here: the package pipewire-utils is missing."
NOT_PLAYED = "The sound couldn't be played."
USED_DEFAULT = "That sound couldn't be played, so the standard warning sound is used instead."


class SoundPlayer(QObject):
    problem = Signal(str)  # "" once a sound plays

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process: QProcess | None = None
        self._old: list[QProcess] = []  # released at the next sound (see ActionRunner._done)
        self._fallback: Path | None = None
        self._volume = 0
        self._cap = QTimer(self)
        self._cap.setSingleShot(True)
        self._cap.setInterval(MAX_PLAY_MS)
        self._cap.timeout.connect(self._cut)

    def is_playing(self) -> bool:
        return self._process is not None

    def play(self, path: Path | None, volume: int, fallback: Path | None = None) -> None:
        """``fallback`` is played if ``path`` is missing or can't be played."""
        self._cut()
        self._volume, self._fallback = volume, fallback if fallback != path else None
        if path is not None and path.is_file():
            self.problem.emit("")
            self._start(path)
        else:
            self._failed("the file is missing")

    def _start(self, path: Path) -> None:
        program = shutil.which("pw-play")
        if program is None:
            self.problem.emit(NO_PLAYER)
            return
        for old in [p for p in self._old if p.state() == QProcess.ProcessState.NotRunning]:
            self._old.remove(old)
            old.setParent(None)
        process = QProcess(self)
        process.setStandardOutputFile(QProcess.nullDevice())
        process.setStandardErrorFile(QProcess.nullDevice())
        process.finished.connect(lambda code, _status, p=process: self._ended(p, code))
        process.errorOccurred.connect(
            lambda error, p=process: self._ended(p, 1)
            if error == QProcess.ProcessError.FailedToStart else None)
        self._process = process
        self._cap.start()
        # Without restore-props=false, a desktop whose notification sounds are muted would
        # mute this too, and this volume would be remembered for all other notifications.
        # The volume is cubed as in the desktop's own sliders: half sounds like half.
        process.start(program, ["--media-role", "Notification", "-P", "{ state.restore-props=false }",
                                "--volume", f"{volume_share(self._volume):.4f}", str(path)])

    def _ended(self, process: QProcess, code: int) -> None:
        if process is not self._process:
            return  # one that was cut off
        self._old.append(process)
        self._process = None
        self._cap.stop()
        if code:
            self._failed(f"pw-play: exit code {code}")

    def _failed(self, why: str) -> None:
        log.info("sound not played (%s)", why)
        fallback, self._fallback = self._fallback, None
        if fallback is not None and fallback.is_file():
            self.problem.emit(USED_DEFAULT)
            self._start(fallback)
        else:
            self.problem.emit(NOT_PLAYED)

    def _cut(self) -> None:
        process, self._process = self._process, None
        self._cap.stop()
        if process is not None:
            self._old.append(process)
            process.terminate()

    def stop(self) -> None:
        """For quitting: nothing is left running."""
        self._cut()
        for process in self._old:
            if not process.waitForFinished(500) and process.state() != QProcess.ProcessState.NotRunning:
                process.kill()
                process.waitForFinished(500)


def volume_share(percent: int) -> float:
    return (percent / 100) ** 3
