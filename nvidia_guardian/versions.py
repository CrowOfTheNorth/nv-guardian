# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Driver version helpers.

Carried over from the archived ``shared/versions.py`` (compare logic) and
``DriverChecker.is_known_version``; ``bump_version`` replaces the archived
``VisualTestWindow._bump_version_for_demo``, which dropped zero padding
(620.85.02 -> 620.85.3).
"""

from __future__ import annotations

import re

_VERSION_RE = re.compile(r"^\d+(\.\d+)+$")


def is_known_version(version: str | None) -> bool:
    """True for dotted numeric versions such as ``620.85.02``."""
    return bool(version) and bool(_VERSION_RE.match(version.strip()))


def _to_parts(version: str) -> list[int]:
    parts: list[int] = []
    for piece in version.strip().split("."):
        try:
            parts.append(int(piece))
        except ValueError:
            parts.append(0)
    return parts


def compare_versions(a: str, b: str) -> int:
    """Return -1, 0 or 1. Zero padding and trailing ``.0`` parts are ignored."""
    pa, pb = _to_parts(a), _to_parts(b)
    width = max(len(pa), len(pb))
    pa += [0] * (width - len(pa))
    pb += [0] * (width - len(pb))
    return (pa > pb) - (pa < pb)


def is_version_newer(installed_version: str, latest_version: str) -> bool:
    """Return True when latest_version is newer than installed_version."""
    return compare_versions(latest_version, installed_version) > 0


def bump_version(version: str) -> str:
    """Return the next patch version, keeping the last part's zero padding.

    ``620.85.02`` -> ``620.85.03``; ``620.85.09`` -> ``620.85.10``.
    Only meant for building test fixtures, never for display as a real version.
    """
    if not is_known_version(version):
        raise ValueError(f"not a dotted numeric version: {version!r}")
    *head, last = version.strip().split(".")
    bumped = str(int(last) + 1).zfill(len(last))
    return ".".join([*head, bumped])
