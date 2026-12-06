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
# Only looks for updates; needs no password (its own polkit action).
CHECK_HELPER_PATH = Path("/usr/libexec/nvidia-guardian/check-helper")

# signed-nvidia exit codes.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_UPDATE_AVAILABLE = 10
EXIT_REBOOT_REQUIRED = 20
EXIT_SETUP_INCOMPLETE = 30
# "update" stopped before it changed anything:
EXIT_UNAVAILABLE = 40   # no driver for this Fedora version, or its kernel can't be had
EXIT_UNVERIFIED = 41    # a signature is missing or wrong, or couldn't be checked
EXIT_NOT_FETCHED = 42   # something couldn't be downloaded
EXIT_BUSY = 50          # another check or update was still running after waiting for it
NOTHING_CHANGED_TEXT = {
    EXIT_UNAVAILABLE: "Universal Blue's driver for your Fedora version isn't available right "
                      f"now, so nothing was changed. {APP_NAME} will check again and let you "
                      "know.",
    EXIT_UNVERIFIED: f"{APP_NAME} couldn't confirm that the download is genuine, so it didn't "
                     "install it. Nothing was changed. Please try again later.",
    EXIT_NOT_FETCHED: f"{APP_NAME} couldn't get everything it needs, so nothing was changed. "
                      "Check your internet connection and try again.",
    EXIT_BUSY: f"{APP_NAME} is still busy with another check or update in the background, so "
               "nothing was changed. Please try again in a few minutes.",
}
CHECKING_TEXT = "Checking for updates…"
DRIVER_READY_TEXT = f"The NVIDIA driver is available now. Open {APP_NAME} to install it."
CHECK_BUSY_TEXT = (f"{APP_NAME} is already checking for updates or working on the driver in the "
                   "background. Please try again in a few minutes.")
# The GUI treats 0 and 20 as success (20 = installed, reboot required).
SUCCESS_EXITS = frozenset({EXIT_OK, EXIT_REBOOT_REQUIRED})
# pkexec: 126 = authorization dismissed/denied, 127 = could not authenticate.
PKEXEC_CANCELLED_EXITS = frozenset({126, 127})

# Popups.
HELD_WARNING_DAYS = 14
SNOOZE_CHOICES_DAYS = (1, 3, 7)

# Background refresh of status/check (the timer does the actual update check).
REFRESH_INTERVAL_MS = 30 * 60 * 1000
# After "isn't available right now": how often to look again (no password needed).
DRIVER_RECHECK_MS = 3 * 60 * 60 * 1000

TOPIC_SNAPSHOT_CHANGED = "snapshot.changed"


RELEASES_API = "https://api.github.com/repos/NVIDIA/open-gpu-kernel-modules/releases/tags/{version}"
