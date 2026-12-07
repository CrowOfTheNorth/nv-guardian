# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Where the backend lives and how to call it. No Qt here.

Two kinds:

- ``RealBackend``: ``signed-nvidia status/check --json`` without root, the
  world-readable ``available.json``, and privileged actions through
  ``pkexec <helper> <action>``. Looking for updates has its own helper,
  ``pkexec <check-helper>``, which needs no password.
- ``FakeBackend`` (``--fake-backend DIR``): reads ``status.json``,
  ``check.json`` and ``available.json`` from DIR, and "runs" actions by
  replaying ``DIR/<action>.out`` and ``DIR/<action>.exit`` through
  ``nvidia_guardian.fake_helper``. Nothing touches the system, and every
  window says FAKE BACKEND.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from nvidia_guardian.constants import (
    AVAILABLE_JSON,
    CHECK_HELPER_PATH,
    HELPER_PATH,
    SIGNED_NVIDIA_PATHS,
)
from nvidia_guardian.probe import is_atomic

log = logging.getLogger(__name__)

# Run by the check helper, never by the main one.
CHECK_ACTION = "check-update"
# Keep in step with ACTIONS in helper/nv-guardian-helper.
HELPER_ACTIONS = ("update", "update-without-copy", "setup", "mok-cleanup", "kargs", "adopt",
                  "adopt-no-timer", "timer-on", "timer-off", "restore", "remove-old-tool",
                  "remove-old-flatpak-sync", "flatpak-sync", "restore-nouveau", "remove-key",
                  "purge", "purge-put-back", "remove-packages", "reboot")
# The RPM NV Guardian ships in (signed-nvidia included); keep in step with the
# helper's PACKAGE_NAMES.
PACKAGE_NAMES = ("nv-guardian",)
READ_COMMANDS = ("status", "check", "kargs", "can-install", "restore-preview-nouveau",
                 "restore-preview-rpmfusion")

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV_HELPER = REPO_ROOT / "helper" / "nv-guardian-helper"
DEV_CHECK_HELPER = REPO_ROOT / "helper" / "nv-guardian-check-helper"
DEV_SIGNED_NVIDIA = REPO_ROOT.parent / "signed-nvidia" / "signed-nvidia"

_PROGRESS_RE = re.compile(r"^@@PROGRESS(-UNDO|-SKIP)? (\d+) (\d+) (.*)$")


@dataclass(frozen=True)
class Progress:
    step: int
    total: int
    message: str
    undo: bool = False  # the step before this one failed; this puts things back
    skipped: bool = False  # this step isn't needed here

    @property
    def percent_before(self) -> int:
        """Share of steps already finished when this step starts."""
        return max(0, min(100, (self.step - 1) * 100 // self.total))


def parse_progress(line: str) -> Progress | None:
    m = _PROGRESS_RE.match(line.rstrip("\r\n"))
    if not m:
        return None
    step, total = int(m.group(2)), int(m.group(3))
    if total <= 0 or not 1 <= step <= total:
        return None
    return Progress(step, total, m.group(4).strip(), undo=m.group(1) == "-UNDO",
                    skipped=m.group(1) == "-SKIP")


@dataclass(frozen=True)
class Command:
    program: str
    args: tuple[str, ...]
    env: dict[str, str] | None = None  # extra environment, if any


def find_signed_nvidia(explicit: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    candidates += list(SIGNED_NVIDIA_PATHS)
    which = shutil.which("signed-nvidia")
    if which:
        candidates.append(Path(which))
    candidates.append(DEV_SIGNED_NVIDIA)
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


def find_check_helper() -> Path | None:
    for c in (CHECK_HELPER_PATH, DEV_CHECK_HELPER):
        if c.is_file() and os.access(c, os.X_OK):
            return c
    return None


class RealBackend:
    fake = False

    def __init__(self, signed_nvidia: Path | None, helper: Path | None,
                 available_path: Path | None = None, check_helper: Path | None = None) -> None:
        self.signed_nvidia = signed_nvidia
        self.helper = helper
        self.check_helper = check_helper
        self.available_path = available_path or AVAILABLE_JSON

    def describe(self) -> str:
        return f"signed-nvidia: {self.signed_nvidia or 'not found'}; helper: {self.helper or 'not found'}"

    def read_command(self, name: str) -> Command | None:
        """One of READ_COMMANDS as JSON, no root."""
        if name not in READ_COMMANDS:
            raise ValueError(name)
        if self.signed_nvidia is None:
            return None
        args = (name,)
        if name.startswith("restore-preview-"):
            args = ("restore-preview", "--to", name.removeprefix("restore-preview-"))
        return Command(str(self.signed_nvidia), (*args, "--json"))

    def read_fixture(self, name: str) -> str | None:
        return None  # the real backend runs commands instead

    def lspci_command(self) -> Command | None:
        return Command("lspci", ("-nn",))

    def lspci_fixture(self) -> str | None:
        return None

    def is_atomic(self) -> bool:
        return is_atomic()

    def action_command(self, action: str) -> Command | None:
        if action == CHECK_ACTION:
            return Command("pkexec", (str(self.check_helper),)) if self.check_helper else None
        if action not in HELPER_ACTIONS:
            raise ValueError(f"not an allowed helper action: {action!r}")
        if self.helper is None:
            return None
        return Command("pkexec", (str(self.helper), action))

    def installed_packages(self) -> list[str]:
        """The NV Guardian RPM, if installed (rpm -q needs no root)."""
        import subprocess

        found = []
        for name in PACKAGE_NAMES:
            try:
                r = subprocess.run(["rpm", "-q", "--qf", "%{NAME}\n", name], capture_output=True,
                                   text=True, timeout=20, check=False)
            except (OSError, subprocess.SubprocessError):
                continue
            if r.returncode == 0 and r.stdout.strip() == name:
                found.append(name)
        return found

    def restart_command(self) -> Command:
        """The final restart after uninstalling: the helper may be gone by then,
        so ask logind directly (allowed for the user at the desk)."""
        return Command("systemctl", ("reboot",))


DEFAULT_FAKE_LSPCI = ("01:00.0 VGA compatible controller [0300]: NVIDIA Corporation GB203 "
                      "[GeForce RTX 5080] [10de:2c02] (rev a1)\n")


class FakeBackend:
    """Reads ``DIR/{status,check,kargs}.json``, ``DIR/lspci.txt`` and
    ``DIR/system.json`` (``{"atomic": bool}``); missing ones fall back to an
    RTX 5080 on regular Fedora. Actions replay through ``fake_helper``, which
    can also change the files (``after-<action>/``) to walk through setup."""

    fake = True

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.available_path = directory / "available.json"

    def lspci_command(self) -> Command | None:
        return None

    def lspci_fixture(self) -> str | None:
        try:
            return (self.directory / "lspci.txt").read_text(encoding="utf-8")
        except OSError:
            return DEFAULT_FAKE_LSPCI

    def is_atomic(self) -> bool:
        try:
            data = json.loads((self.directory / "system.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        return isinstance(data, dict) and data.get("atomic") is True

    def describe(self) -> str:
        return f"FAKE BACKEND: {self.directory}"

    def read_command(self, name: str) -> Command | None:
        if name not in READ_COMMANDS:
            raise ValueError(name)
        return None  # fixtures are read directly, see read_fixture

    def read_fixture(self, name: str) -> str | None:
        try:
            return (self.directory / f"{name}.json").read_text(encoding="utf-8")
        except OSError:
            return None

    def installed_packages(self) -> list[str]:
        """``DIR/packages.txt``: one installed package name per line (none if missing)."""
        try:
            text = (self.directory / "packages.txt").read_text(encoding="utf-8")
        except OSError:
            return []
        return [n for n in text.split() if n in PACKAGE_NAMES]

    def restart_command(self) -> Command:
        return self.action_command("reboot")

    def action_command(self, action: str) -> Command | None:
        if action != CHECK_ACTION and action not in HELPER_ACTIONS:
            raise ValueError(f"not an allowed helper action: {action!r}")
        return Command(
            sys.executable or "/usr/bin/python3",
            ("-m", "nvidia_guardian.fake_helper", str(self.directory), action),
            env={"PYTHONPATH": str(REPO_ROOT)},
        )


def make_backend(fake_dir: str | None, signed_nvidia: str | None = None,
                 helper: str | None = None) -> RealBackend | FakeBackend:
    if fake_dir:
        # Work on a private copy, so a walkthrough can change the files
        # without touching the fixtures in the repo.
        work = Path(tempfile.mkdtemp(prefix="nv-guardian-fake-"))
        shutil.copytree(Path(fake_dir).resolve(), work, dirs_exist_ok=True)
        log.info("fake backend: working copy of %s in %s", fake_dir, work)
        return FakeBackend(work)
    return RealBackend(find_signed_nvidia(signed_nvidia), find_helper(helper),
                       check_helper=find_check_helper())
