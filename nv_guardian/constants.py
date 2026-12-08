# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Project constants."""

from pathlib import Path

APP_NAME = "NV Guardian"
# Launcher, desktop file, icon and folder names. The launcher must never start
# with "nvidia": SELinux would run it as the X server (see selinux.py).
APP_ID = "nv-guardian"

# The only driver source.
DRIVER_SOURCE = "ublue-akmods-nvidia-open"
DRIVER_IMAGE_TEMPLATE = "ghcr.io/ublue-os/akmods-nvidia-open:main-{fedora}"

# Backend (nv-guardian-cli) locations.
AVAILABLE_JSON = Path("/var/lib/nv-guardian/available.json")
# The RPM's copy first (/usr/bin on Fedora 45, where /usr/sbin links to it),
# then a "make install" copy. Keep in step with the helper's list.
CLI_PATHS = (Path("/usr/bin/nv-guardian-cli"), Path("/usr/sbin/nv-guardian-cli"),
             Path("/usr/local/sbin/nv-guardian-cli"))
HELPER_PATH = Path("/usr/libexec/nv-guardian/helper")
# Only looks for updates; needs no password (its own polkit action).
CHECK_HELPER_PATH = Path("/usr/libexec/nv-guardian/check-helper")

# nv-guardian-cli exit codes.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_UPDATE_AVAILABLE = 10
EXIT_REBOOT_REQUIRED = 20
EXIT_SETUP_INCOMPLETE = 30
# "update" stopped before it changed anything:
EXIT_UNAVAILABLE = 40   # no driver for this Fedora version, or its kernel can't be had
EXIT_UNVERIFIED = 41    # a signature is missing or wrong, or couldn't be checked
EXIT_NOT_FETCHED = 42   # something couldn't be downloaded
EXIT_UPDATES_FIRST = 45 # Fedora's own updates have to be installed first
EXIT_SERVER = 46        # Fedora's download server failed; the internet connection is fine
EXIT_WRONG_CONTEXT = 4  # the helper refused: started with the wrong permissions
# "update" failed part way:
EXIT_UNDONE = 43        # and everything is back as it was
EXIT_LEFTOVERS = 44     # something couldn't be put back; its LEFT_MARK lines say what
                        # ("restore": it stopped part way, and they say how it is now)
# "restore":
EXIT_CONFLICT = 47      # the other driver can't be installed here; nothing was changed
EXIT_KEPT = 48          # it failed, and the driver is still as it was
LEFT_MARK = "@@LEFT "
UPDATES_MARK = "@@UPDATES "  # exit 45: how many Fedora updates, and how much dnf would download
# Seconds the blue screen (MOK Manager) waits for a key: its own default, and the most
# NV Guardian offers. Keep in step with the helper and nv-guardian-cli.
BLUE_SCREEN_WAIT, BLUE_SCREEN_WAIT_MAX = 10, 30
BASIC_DRIVER_MARK = "@@BASIC-DRIVER"  # the NVIDIA driver is gone; nouveau starts until the next update
EXIT_KEY_IN_USE = 49    # mok-cleanup: something still needs the key; LEFT_MARK lines say what
# "update" of a working driver stopped before it changed anything:
EXIT_NO_COPY = 51       # no copy of the current driver to go back to
EXIT_NO_SPACE = 52      # not enough free disk space; LEFT_MARK lines say where
EXIT_BUSY = 50          # another check or update was still running after waiting for it
# Plain words for every result where the user has nothing to repair.
NOTHING_CHANGED_TEXT = {
    EXIT_UNAVAILABLE: "Universal Blue's driver for your Fedora version isn't available right "
                      f"now, so nothing was changed. {APP_NAME} will check again and let you "
                      "know.",
    EXIT_UNVERIFIED: f"{APP_NAME} couldn't confirm that the download is genuine, so it didn't "
                     "install it. Nothing was changed. Please try again later.",
    EXIT_NOT_FETCHED: f"{APP_NAME} couldn't get everything it needs, so nothing was changed. "
                      "Check your internet connection and try again.",
    EXIT_UPDATES_FIRST: "This computer is missing Fedora updates that the driver needs. "
                        "Install all updates in Discover and restart, then come back here. "
                        "Nothing was changed.",
    EXIT_SERVER: "Fedora's download server had a problem. This is usually temporary, and your "
                 "internet connection is fine. Please try again in a few minutes. Nothing was "
                 "changed, and what's already downloaded is kept.",
    EXIT_WRONG_CONTEXT: f"{APP_NAME} was started with the wrong permissions, so nothing was "
                        f"changed. Quit {APP_NAME} and open it again from the app menu.",
    EXIT_UNDONE: "The install didn't work, so everything was put back the way it was before. "
                 "Your computer will start as usual. You can try again.",
    EXIT_NO_COPY: "There's no copy of your current driver to go back to, so nothing was changed.",
    EXIT_NO_SPACE: "There isn't enough free disk space, so nothing was changed. Free up some "
                   "space, then try again.",
    EXIT_BUSY: f"{APP_NAME} is still busy with another check or update in the background, so "
               "nothing was changed. Please try again in a few minutes.",
}
LEFTOVERS_TEXT = ("The install didn't work, and {app} couldn't put everything back. This is "
                  "still different from before:\n{left}\nTrying again first cleans up what's "
                  "left. If that doesn't help, please copy the details for a bug report.")
BASIC_DRIVER_TEXT = (
    f"The update didn't work, and {APP_NAME} couldn't put your previous NVIDIA driver back.\n\n"
    "When you restart, your computer will use Fedora's basic graphics driver instead. It's slower, "
    "and games may not run.\n\n"
    "To repair it, connect to the internet and click “Try again”, now or after a restart.")


NO_SPACE_TEXT = ("There isn't enough free disk space, so nothing was changed:\n{left}\n"
                 "Free up some space, then try again.")
# The question on the Driver update page (exit 51).
NO_COPY_QUESTION = (
    "Update without a way back?\n\n"
    f"Before an update, {APP_NAME} keeps a copy of your current driver, so it can put it back if "
    "something goes wrong. This time it can't get that copy.\n\n"
    "If you update anyway and it fails, you could be left without a working NVIDIA driver until "
    "it's fixed. Your current driver keeps working if you don't update. Nothing has changed yet.")
# In a repair, the leftovers of the old update may be undone by now, and the driver
# that's there may not work: no "nothing has changed", no "keeps working".
NO_COPY_REPAIR_QUESTION = (
    "Finish the repair without a way back?\n\n"
    f"Before an update, {APP_NAME} keeps a copy of your current driver, so it can put it back if "
    "something goes wrong. This time it can't get that copy.\n\n"
    "If you go on and it fails, you could be left without a working NVIDIA driver until it's "
    "fixed. The new driver hasn't been installed yet.")
NO_COPY_REPAIR_STOPPED = ("There's no copy of your current driver to go back to, so the new driver "
                          "wasn't installed.")
NO_COPY_SHORT = (f"{APP_NAME} can't get a copy of your current driver to go back to. The new driver "
                 "hasn't been installed yet.")
NO_COPY_NOT_NOW = "Not now"
NO_COPY_ANYWAY = "Update without a way back"
NO_COPY_REPAIR_ANYWAY = "Repair without a way back"


def update_failed_text(code: int, left: list[str]) -> str | None:
    """Plain words for a failed ``update``, or None if there are none for it."""
    if code == EXIT_LEFTOVERS and BASIC_DRIVER_MARK in left:
        return BASIC_DRIVER_TEXT
    if code == EXIT_LEFTOVERS and left:
        return LEFTOVERS_TEXT.format(app=APP_NAME, left="\n".join(f"• {item}" for item in left))
    if code == EXIT_NO_SPACE and left:
        return NO_SPACE_TEXT.format(left="\n".join(f"• {item}" for item in left))
    return NOTHING_CHANGED_TEXT.get(code)


KEY_IN_USE_TEXT = ("The old security key can't be removed yet. These still need it:\n{left}\n"
                   "Without the key, your computer would refuse to load them after the next "
                   "restart. Remove them first, then try again. Nothing was changed.")


def key_in_use_text(code: int, left: list[str]) -> str | None:
    """Plain words for a ``mok-cleanup`` that refused, or None."""
    if code != EXIT_KEY_IN_USE or not left:
        return None
    return KEY_IN_USE_TEXT.format(left="\n".join(f"• {item}" for item in left))


def retry_label(code: int) -> str:
    """The button after an ``update`` that stopped or failed."""
    return "Check again" if code == EXIT_UPDATES_FIRST else "Try again"


# Discover, opened on its Updates page (as its own "Updates" menu entry does).
DISCOVER_UPDATES = ("plasma-discover", "--mode", "update")
OPEN_DISCOVER = "Open Discover"
DISCOVER_FAILED = "Couldn't open Discover. Please open it from your app menu."
# Notifications, if Setup isn't on the screen when its Fedora updates end.
UPDATES_DONE = "The Fedora updates are installed. Restart to finish them."
UPDATES_STOPPED = f"The Fedora updates aren't finished. Open {APP_NAME} for details."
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
RUNNING_INTERVAL_MS = 10_000  # while an update goes on that this app can't follow
WAIT_TEXT = "Please wait: a driver operation is still running."
# After "isn't available right now": how often to look again (no password needed).
DRIVER_RECHECK_MS = 3 * 60 * 60 * 1000

TOPIC_SNAPSHOT_CHANGED = "snapshot.changed"


RELEASES_API = "https://api.github.com/repos/NVIDIA/open-gpu-kernel-modules/releases/tags/{version}"
