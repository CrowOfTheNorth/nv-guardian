# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Every web address NV Guardian shows, in one place.

CrowOfTheNorth's GitHub account name is about to change, so the account is ONE
constant: set ``GITHUB_ACCOUNT`` (and ``REPO_NAME`` if the repository gets a
new name) and every link follows. While it is still the placeholder, the
About page shows the links greyed out instead of opening a page that
doesn't exist.
"""

from __future__ import annotations

# TODO(CrowOfTheNorth): the new GitHub account name. Placeholder until it's picked.
GITHUB_ACCOUNT = "YOUR-GITHUB-NAME"
REPO_NAME = "nv-guardian"

PLACEHOLDER = "YOUR-GITHUB-NAME"

REPO_URL = f"https://github.com/{GITHUB_ACCOUNT}/{REPO_NAME}"
ISSUES_URL = f"{REPO_URL}/issues"
SPONSORS_URL = f"https://github.com/sponsors/{GITHUB_ACCOUNT}"

# Projects NV Guardian builds on (not ours; these don't change with the account).
UBLUE_URL = "https://universal-blue.org/"
NEGATIVO17_URL = "https://negativo17.org/"
FORTNITE_ON_LINUX_URL = "https://deandark.me/FortniteOnLinux/"


def links_ready() -> bool:
    """False while the account name is still the placeholder."""
    return GITHUB_ACCOUNT != PLACEHOLDER
