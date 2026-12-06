# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Project constants."""

from pathlib import Path

# User-visible name (CrowOfTheNorth, Phase 3 kickoff). Package, folder and icon file
# names keep "nvidia-guardian" until the public-release rename.
APP_NAME = "NV Guardian"
APP_ID = "nvidia-guardian"

# The only driver source (see docs/REBUILD_PLAN.md).
DRIVER_SOURCE = "ublue-akmods-nvidia-open"
DRIVER_IMAGE_TEMPLATE = "ghcr.io/ublue-os/akmods-nvidia-open:main-{fedora}"

# Backend (signed-nvidia) locations.
AVAILABLE_JSON = Path("/var/lib/signed-nvidia/available.json")
# The RPM's copy first (/usr/bin on Fedora 45, where /usr/sbin links to it),
# then a "make install" copy. Keep in step with the helper's list.
SIGNED_NVIDIA_PATHS = (Path("/usr/bin/signed-nvidia"), Path("/usr/sbin/signed-nvidia"),
                       Path("/usr/local/sbin/signed-nvidia"))
HELPER_PATH = Path("/usr/libexec/nvidia-guardian/helper")

# signed-nvidia exit codes.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_UPDATE_AVAILABLE = 10
EXIT_REBOOT_REQUIRED = 20
EXIT_SETUP_INCOMPLETE = 30
# The GUI treats 0 and 20 as success (20 = installed, reboot required).
SUCCESS_EXITS = frozenset({EXIT_OK, EXIT_REBOOT_REQUIRED})
# pkexec: 126 = authorization dismissed/denied, 127 = could not authenticate.
PKEXEC_CANCELLED_EXITS = frozenset({126, 127})

# Popups.
HELD_WARNING_DAYS = 14
SNOOZE_CHOICES_DAYS = (1, 3, 7)

# Background refresh of status/check (the timer does the actual update check).
REFRESH_INTERVAL_MS = 30 * 60 * 1000

TOPIC_SNAPSHOT_CHANGED = "snapshot.changed"


RELEASES_API = "https://api.github.com/repos/NVIDIA/open-gpu-kernel-modules/releases/tags/{version}"
