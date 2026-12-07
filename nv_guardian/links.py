# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Every web address NV Guardian shows, in one place.

The GitHub account is ONE constant: change ``GITHUB_ACCOUNT`` (or
``REPO_NAME``) and every link follows.
"""

from __future__ import annotations

GITHUB_ACCOUNT = "CrowOfTheNorth"
REPO_NAME = "nv-guardian"

REPO_URL = f"https://github.com/{GITHUB_ACCOUNT}/{REPO_NAME}"
ISSUES_URL = f"{REPO_URL}/issues"
SPONSORS_URL = f"https://github.com/sponsors/{GITHUB_ACCOUNT}"
FLATPAK_SYNC_URL = f"https://github.com/{GITHUB_ACCOUNT}/nvidia-flatpak-sync"

# Projects NV Guardian builds on (not ours; these don't change with the account).
UBLUE_URL = "https://universal-blue.org/"
NEGATIVO17_URL = "https://negativo17.org/"
FORTNITE_ON_LINUX_URL = "https://deandark.me/FortniteOnLinux/"

