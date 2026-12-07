# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Uninstalling NV Guardian: which steps run, in what order, and the user's
own files. No Qt here; ``ui/uninstall_page.py`` shows it and the controller
runs the steps.

Order (docs/REBUILD_PLAN.md, "App menu entries and a clean uninstall"):

1. Put a driver back: RPM Fusion's (``restore``) or nouveau
   (``restore-nouveau``). This also puts the dnf.conf hold back byte for byte
   and, as its very last step, removes the package protection.
2. Optional: queue removal of the Universal Blue key (``remove-key``).
3. Remove everything nv-guardian-cli added (``purge``, or ``purge-put-back``
   to put the old tools' backed-up settings back first).
4. Remove the user's own NV Guardian files: settings, autostart, logs, cache.
5. Remove the NV Guardian package (``remove-packages``), last, and only if
   it's installed as an RPM.

A step that fails (or whose password prompt is cancelled) stops the rest, so
nothing is removed while the driver is still held.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from nv_guardian.constants import (
    APP_ID,
    EXIT_CONFLICT,
    EXIT_KEPT,
    EXIT_LEFTOVERS,
    EXIT_UNAVAILABLE,
    NOTHING_CHANGED_TEXT,
)

log = logging.getLogger(__name__)

DRIVER_RPMFUSION = "rpmfusion"
DRIVER_NOUVEAU = "nouveau"

STEP_DRIVER = "driver"
STEP_KEY = "key"
STEP_SYSTEM_FILES = "system-files"
STEP_USER_FILES = "user-files"
STEP_PACKAGES = "packages"

PENDING, RUNNING, DONE, FAILED, NOT_RUN = "pending", "running", "done", "failed", "not-run"

# What the backend prints for each thing it removed or changed.
REMOVED_PREFIX = "removed: "
CHANGED_PREFIX = "changed: "
PUT_BACK_PREFIX = "put back: "
# restore printed this when it queued RPM Fusion's key (blue screen at next boot).
AKMODS_KEY_QUEUED = "Queuing the akmods key"
# restore printed this when RPM Fusion isn't turned on.
NO_RPMFUSION = "enable RPM Fusion nonfree first"
_IN_THE_WAY = re.compile(r"error: .*(?:can't be installed next to|doesn't go together with): (.+?)\. ")

RPMFUSION_LINK = '<a href="https://rpmfusion.org/Configuration">rpmfusion.org/Configuration</a>'
# Why going back to another driver (``restore``) didn't work, in plain words.
NO_RPMFUSION_TEXT = ("RPM Fusion's non-free software source isn't turned on, so its driver "
                     f"can't be installed. Turn it on (see {RPMFUSION_LINK}), then "
                     "try again. Nothing was changed.")
# On the choice itself, in Uninstall and in Settings.
RPMFUSION_OFF_TEXT = ("Not available: RPM Fusion's non-free software source is turned off. Turn it on "
                      f"(see {RPMFUSION_LINK}), then open this page again.")
CONFLICT_TEXT = {
    DRIVER_RPMFUSION: "RPM Fusion's driver can't be installed on this computer right now. Nothing "
                      "was changed, and your driver works as before.",
    DRIVER_NOUVEAU: "Your computer can't switch to the nouveau driver right now. Nothing was "
                    "changed, and your driver works as before."}
IN_THE_WAY_TEXT = "This is in the way: {names}. If you don't need it, remove it and try again."
KEPT_TEXT = ("The switch didn't work, so NV Guardian stopped. Your driver wasn't changed and works "
             "as before. The details below show what happened.")
PART_WAY_TEXT = ("The switch stopped part way. Please don't restart your computer yet. This is how "
                 "it is now:\n{left}\nChoose “Try again” to finish the switch. If that doesn't help, "
                 "open Setup to put the signed driver back.")
NO_SOURCES_TEXT = ("Fedora doesn't offer the files that RPM Fusion's driver needs for your version "
                   "of Fedora's kernel right now. Nothing was changed. Please try again later.")


def restore_failed_text(driver: str, code: int, output: list[str], left: list[str]) -> str | None:
    """For Settings and Uninstall alike. None: nothing is known but the output."""
    if any(NO_RPMFUSION in line for line in output):
        return NO_RPMFUSION_TEXT
    if code == EXIT_LEFTOVERS and left:
        return PART_WAY_TEXT.format(left="\n".join(f"• {item}" for item in left))
    if code == EXIT_CONFLICT:
        found = next((m for m in map(_IN_THE_WAY.search, output) if m), None)
        text = CONFLICT_TEXT[driver]
        if not found:
            return text
        # "name-version-release.arch": the name is enough here.
        names = ", ".join(re.sub(r"-[^-]+-[^-]+\.(x86_64|i686|noarch)$", "", n)
                          for n in found[1].split())
        return f"{text} {IN_THE_WAY_TEXT.format(names=names)}"
    if code == EXIT_KEPT:
        return KEPT_TEXT
    if code == EXIT_UNAVAILABLE:
        return NO_SOURCES_TEXT
    return NOTHING_CHANGED_TEXT.get(code)


@dataclass
class Choices:
    driver: str = DRIVER_RPMFUSION
    remove_key: bool = False          # unchecked by default: keeping it is harmless
    put_back_old_tools: bool = False  # the old tools' dnf settings, if backed up

    @property
    def needs_password(self) -> bool:
        """A one-time password for the blue screen: RPM Fusion's key may need
        enrolling, and removing the Universal Blue key always needs one."""
        return self.driver == DRIVER_RPMFUSION or self.remove_key


@dataclass
class Facts:
    """What's on this computer (None = unknown), from ``status --json``."""
    nvidia_gpu: bool | None = None
    nvidia_packages: bool | None = None
    flatpak_runtimes: bool | None = None
    key_enrolled: bool | None = None
    rpmfusion: bool | None = None  # its non-free software source is turned on
    status_read: bool = True

    @classmethod
    def from_status(cls, st) -> Facts:
        if st is None:
            return cls(status_read=False)
        return cls(st.nvidia_gpu, st.nvidia_packages, st.flatpak_nvidia_runtimes,
                   st.ublue_key_enrolled, st.rpmfusion_enabled)

    def recommended(self) -> str | None:
        """None: there's nothing to go by, or the better driver can't be had right now.
        The slow one is then the user's own choice, never the default."""
        if self.nvidia_gpu is False:
            return DRIVER_NOUVEAU
        return DRIVER_RPMFUSION if self.status_read and self.rpmfusion is not False else None


@dataclass(frozen=True)
class Program:
    name: str
    summary: str = ""

    def text(self) -> str:
        return f"{self.summary} ({self.name})" if self.summary else self.name


@dataclass
class Preview:
    """What else goes with the driver, from ``restore-preview --json``. Not
    ``ok``: unknown, which must never look like "nothing"."""
    driver: str
    ok: bool = False
    removed: list[Program] = field(default_factory=list)
    maybe: list[Program] = field(default_factory=list)  # RPM Fusion: if its driver doesn't suit them

    @classmethod
    def from_dict(cls, driver: str, d: dict | None) -> Preview:
        if d is None or d.get("ok") is not True or d.get("to") != driver:
            return cls(driver)
        lists = []
        for key in ("removed", "may_be_removed"):
            raw = d.get(key)
            if not isinstance(raw, list) or not all(
                    isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"] for p in raw):
                return cls(driver)
            lists.append([Program(p["name"], p["summary"] if isinstance(p.get("summary"), str) else "")
                          for p in raw])
        return cls(driver, True, *lists)


@dataclass
class Step:
    key: str
    title: str
    action: str | None              # helper action; None = done in the app
    password: bool = False          # the one-time password goes on stdin
    state: str = PENDING
    code: int | None = None
    output: list[str] = field(default_factory=list)

    @property
    def driver(self) -> str:
        return DRIVER_NOUVEAU if self.action == "restore-nouveau" else DRIVER_RPMFUSION


def plan_steps(choices: Choices, packages: list[str]) -> list[Step]:
    steps = []
    if choices.driver == DRIVER_NOUVEAU:
        steps.append(Step(STEP_DRIVER, "Switch to the open-source nouveau driver",
                          "restore-nouveau"))
    else:
        steps.append(Step(STEP_DRIVER, "Put back the RPM Fusion NVIDIA driver", "restore",
                          password=True))
    if choices.remove_key:
        steps.append(Step(STEP_KEY, "Remove the Universal Blue security key", "remove-key",
                          password=True))
    steps.append(Step(STEP_SYSTEM_FILES, "Remove what NV Guardian added to the system",
                      "purge-put-back" if choices.put_back_old_tools else "purge"))
    steps.append(Step(STEP_USER_FILES, "Remove your NV Guardian settings, logs and autostart entry",
                      None))
    if packages:
        steps.append(Step(STEP_PACKAGES, "Remove the NV Guardian programs", "remove-packages"))
    return steps


def summary_lines(choices: Choices, packages: list[str], old_tool_backups: list[str],
                  facts: Facts | None = None) -> list[str]:
    """What will happen, in plain words, for the summary screen. Things known
    not to be installed aren't listed as being removed."""
    facts = facts or Facts()
    lines = []
    if choices.driver == DRIVER_NOUVEAU:
        if facts.nvidia_packages is False:
            lines.append("Use the open-source nouveau driver. No NVIDIA driver is installed, so "
                         "there's none to remove.")
        else:
            lines.append("Remove the NVIDIA driver and switch to the open-source nouveau driver.")
        if facts.flatpak_runtimes is not False:
            lines.append("Remove the Flatpak NVIDIA graphics runtimes (nouveau doesn't use them).")
    else:
        lines += ["Put back the RPM Fusion NVIDIA driver.",
                  "If your computer has to trust RPM Fusion's driver again, a blue screen asks "
                  "for your one-time password when it restarts."]
    lines.append("Put your system's update settings back exactly as they were, so kernel and "
                 "driver updates come through normal system updates again.")
    if facts.key_enrolled is False:
        pass  # no key to remove or keep
    elif choices.remove_key:
        lines.append("Remove the Universal Blue security key (a blue screen asks for your "
                     "one-time password when your computer restarts).")
    else:
        lines.append("Keep the Universal Blue security key (harmless).")
    lines.append("Turn off and remove the daily update check, the startup settings NV Guardian "
                 "added for anti-cheat games, and its saved driver information.")
    if old_tool_backups:
        if choices.put_back_old_tools:
            lines.append("Put back the settings of the tools NV Guardian took over from.")
        else:
            lines.append("Delete the backed-up settings of the tools NV Guardian took over from.")
    lines.append("Remove your NV Guardian settings, logs and autostart entry.")
    if packages:
        lines.append("Remove the NV Guardian programs.")
    lines.append("Then restart your computer to finish.")
    return lines


def changed_lines(output: list[str]) -> list[str]:
    """The backend's own "removed: …" / "changed: …" / "put back: …" lines (never made up)."""
    found = []
    for line in output:
        text = line.strip()
        for prefix in (REMOVED_PREFIX, CHANGED_PREFIX, PUT_BACK_PREFIX):
            i = text.find(prefix)
            if i != -1:
                found.append(text[i:])
                break
    return found


# ---- the user's own files ----------------------------------------------------------

def cache_home() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    return Path(xdg) if xdg and os.path.isabs(xdg) else Path.home() / ".cache"


def user_file_targets(settings_file: Path, autostart_file: Path, log_file: Path | None,
                      cache_dir: Path | None) -> list[Path]:
    """Files and folders that are NV Guardian's own, in the order to remove them."""
    targets = [settings_file, autostart_file]
    if log_file is not None:
        # The log and its rotated copies (guardian.log.1, …).
        targets += sorted(log_file.parent.glob(log_file.name + "*"))
    if cache_dir is not None:
        targets.append(cache_dir)
    return targets


def remove_user_files(targets: list[Path], folders: list[Path] = ()) -> tuple[list[str], list[str]]:
    """Remove each target that exists; then each folder in ``folders`` if it is
    now empty. Returns (removed, errors) as text for the checklist."""
    removed, errors = [], []
    for path in targets:
        try:
            if path.is_symlink() or path.is_file():
                path.unlink()
            elif path.is_dir():
                if path.name != APP_ID:  # only ever a folder named after us
                    errors.append(f"{path}: not NV Guardian's folder, left alone")
                    continue
                shutil.rmtree(path)
            else:
                continue
        except OSError as exc:
            errors.append(f"{path}: {exc.strerror or exc}")
            continue
        removed.append(str(path))
    for folder in folders:
        try:
            folder.rmdir()  # only when empty
            removed.append(f"{folder}/")
        except OSError:
            pass
    return removed, errors
