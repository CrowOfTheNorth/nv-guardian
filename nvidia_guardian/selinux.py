# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Was NV Guardian started with the permissions of a normal program?

SELinux gives a program its context from the label of its file. Fedora labels
``/usr/bin/nvidia*`` as the X server, so an app started from a file with such a
name (ours was, up to release 6) runs as the X server, and so does everything
it starts: then no package's install script may run. Rather than let that fail
half way, the app stops at the start and the root helpers refuse to work.
"""

from __future__ import annotations

from pathlib import Path

from nvidia_guardian.constants import APP_NAME

SELINUX_FS = Path("/sys/fs/selinux/enforce")  # only there when SELinux is on
CONTEXT_FILE = Path("/proc/self/attr/current")
# What a program started by a normal Fedora user runs as. Keep in step with the helpers.
EXPECTED_TYPE = "unconfined_t"


def unexpected_type() -> str | None:
    """The SELinux type we run as if it isn't the expected one, else None."""
    if not SELINUX_FS.exists():
        return None
    try:
        context = CONTEXT_FILE.read_text(encoding="ascii", errors="replace").strip("\0\n ")
    except OSError:
        return "unknown"
    parts = context.split(":")
    kind = parts[2] if len(parts) > 2 else "unknown"
    return None if kind == EXPECTED_TYPE else kind


def problem_text(kind: str) -> str:
    return (f"{APP_NAME} was started with the wrong permissions, so installing a driver would "
            f"fail. Nothing was changed.\n\nClose this, then open {APP_NAME} from the app menu. "
            f"If you see this again, install {APP_NAME} again.\n\n"
            f"For a bug report: SELinux type {kind}, expected {EXPECTED_TYPE}.")
