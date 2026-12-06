"""Where the backend lives and how to call it. No Qt here.

Two kinds:

- ``RealBackend``: ``signed-nvidia status/check --json`` without root, the
  world-readable ``available.json``, and privileged actions through
  ``pkexec <helper> <action>``.
- ``FakeBackend`` (``--fake-backend DIR``): reads ``status.json``,
  ``check.json`` and ``available.json`` from DIR, and "runs" actions by
  replaying ``DIR/<action>.out`` and ``DIR/<action>.exit`` through
  ``nvidia_guardian.fake_helper``. Nothing touches the system, and every
  window says FAKE BACKEND.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from nvidia_guardian.constants import AVAILABLE_JSON, HELPER_PATH, SIGNED_NVIDIA_PATHS

log = logging.getLogger(__name__)

# Keep in step with HELPER_ACTIONS in helper/nvidia-guardian-helper.
HELPER_ACTIONS = ("check-update", "update", "setup", "mok-cleanup", "kargs", "reboot")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_HELPER = REPO_ROOT / "helper" / "nvidia-guardian-helper"
DEV_SIGNED_NVIDIA = REPO_ROOT.parent / "signed-nvidia" / "signed-nvidia"

_PROGRESS_RE = re.compile(r"^@@PROGRESS (\d+) (\d+) (.*)$")


@dataclass(frozen=True)
class Progress:
    step: int
    total: int
    message: str

    @property
    def percent_before(self) -> int:
        """Share of steps already finished when this step starts."""
        return max(0, min(100, (self.step - 1) * 100 // self.total))


def parse_progress(line: str) -> Progress | None:
    m = _PROGRESS_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    step, total = int(m.group(1)), int(m.group(2))
    if total <= 0 or not 1 <= step <= total:
        return None
    return Progress(step, total, m.group(3).strip())


@dataclass(frozen=True)
class Command:
    program: str
    args: tuple[str, ...]
    env: dict[str, str] | None = None  # extra environment, if any


def find_signed_nvidia(explicit: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    which = shutil.which("signed-nvidia")
    if which:
        candidates.append(Path(which))
    candidates += [*SIGNED_NVIDIA_PATHS, DEV_SIGNED_NVIDIA]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            if c == DEV_SIGNED_NVIDIA:
                log.warning("using the development checkout of signed-nvidia: %s", c)
            return c
    return None


def find_helper(explicit: str | None = None) -> Path | None:
    for c in ([Path(explicit)] if explicit else []) + [HELPER_PATH, DEV_HELPER]:
        if c.is_file() and os.access(c, os.X_OK):
            if c == DEV_HELPER:
                log.warning("using the development helper %s (not installed to %s); pkexec "
                            "will ask for the admin password every time", c, HELPER_PATH)
            return c
    return None


class RealBackend:
    fake = False

    def __init__(self, signed_nvidia: Path | None, helper: Path | None,
                 available_path: Path = AVAILABLE_JSON) -> None:
        self.signed_nvidia = signed_nvidia
        self.helper = helper
        self.available_path = available_path

    def describe(self) -> str:
        return f"signed-nvidia: {self.signed_nvidia or 'not found'}; helper: {self.helper or 'not found'}"

    def read_command(self, name: str) -> Command | None:
        """``status`` or ``check`` as JSON, no root."""
        if name not in ("status", "check"):
            raise ValueError(name)
        if self.signed_nvidia is None:
            return None
        return Command(str(self.signed_nvidia), (name, "--json"))

    def read_fixture(self, name: str) -> str | None:  # pragma: no cover - real backend runs commands
        return None

    def action_command(self, action: str) -> Command | None:
        if action not in HELPER_ACTIONS:
            raise ValueError(f"not an allowed helper action: {action!r}")
        if self.helper is None:
            return None
        return Command("pkexec", (str(self.helper), action))


class FakeBackend:
    fake = True

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.available_path = directory / "available.json"

    def describe(self) -> str:
        return f"FAKE BACKEND: {self.directory}"

    def read_command(self, name: str) -> Command | None:
        if name not in ("status", "check"):
            raise ValueError(name)
        return None  # fixtures are read directly, see read_fixture

    def read_fixture(self, name: str) -> str | None:
        try:
            return (self.directory / f"{name}.json").read_text(encoding="utf-8")
        except OSError:
            return None

    def action_command(self, action: str) -> Command | None:
        if action not in HELPER_ACTIONS:
            raise ValueError(f"not an allowed helper action: {action!r}")
        return Command(
            sys.executable or "/usr/bin/python3",
            ("-m", "nvidia_guardian.fake_helper", str(self.directory), action),
            env={"PYTHONPATH": str(REPO_ROOT)},
        )


def make_backend(fake_dir: str | None, signed_nvidia: str | None = None,
                 helper: str | None = None) -> RealBackend | FakeBackend:
    if fake_dir:
        return FakeBackend(Path(fake_dir).resolve())
    return RealBackend(find_signed_nvidia(signed_nvidia), find_helper(helper))
