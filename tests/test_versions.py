# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

import pytest

from nvidia_guardian.versions import (
    bump_version,
    compare_versions,
    is_known_version,
    is_version_newer,
)


@pytest.mark.parametrize(
    "installed, latest, newer",
    [
        ("620.85.02", "620.85.03", True),
        ("620.85.02", "620.85.10", True),
        ("620.85.09", "620.85.10", True),
        ("620.85.02", "620.85.2", False),   # zero padding is not a new version
        ("620.85.2", "620.85.02", False),
        ("620.85", "620.85.0", False),      # trailing .0 is not a new version
        ("620.85.02", "625.10", True),
        ("625.10", "620.85.02", False),
        ("620.85.02", "620.85.02", False),
    ],
)
def test_is_version_newer(installed, latest, newer):
    assert is_version_newer(installed, latest) is newer


def test_compare_versions_sign():
    assert compare_versions("620.85.02", "620.85.03") == -1
    assert compare_versions("620.85.03", "620.85.02") == 1
    assert compare_versions("620.85.02", "620.85.2") == 0


@pytest.mark.parametrize(
    "version, expected",
    [
        ("620.85.02", "620.85.03"),   # the archived helper returned 620.85.3
        ("620.85.09", "620.85.10"),
        ("620.85.99", "620.85.100"),
        ("575.64", "575.65"),
        ("620.85.2", "620.85.3"),
    ],
)
def test_bump_version_keeps_zero_padding(version, expected):
    assert bump_version(version) == expected


@pytest.mark.parametrize("bad", ["", "unknown", "620", "620.x.1", "v620.85"])
def test_bump_version_rejects_non_versions(bad):
    with pytest.raises(ValueError):
        bump_version(bad)


@pytest.mark.parametrize(
    "version, known",
    [("620.85.02", True), ("575.64", True), ("620", False), ("unknown", False), ("", False), (None, False)],
)
def test_is_known_version(version, known):
    assert is_known_version(version) is known
