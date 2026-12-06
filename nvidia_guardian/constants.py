"""Project constants (adapted from the archived ``shared/constants.py``).

The D-Bus names were dropped: the rebuild runs as one process and uses a
pkexec helper for root work instead of a daemon.
"""

APP_NAME = "NVIDIA Guardian"
APP_ID = "nvidia-guardian"

# The only driver source (see docs/REBUILD_PLAN.md).
DRIVER_SOURCE = "ublue-akmods-nvidia-open"
DRIVER_IMAGE_TEMPLATE = "ghcr.io/ublue-os/akmods-nvidia-open:main-{fedora}"

STATE_IDLE = "IDLE"
STATE_UPDATE_AVAILABLE = "UPDATE_AVAILABLE"

TOPIC_UPDATE_AVAILABLE = "update.available"
TOPIC_STATE_CHANGED = "state.changed"

# One size, used everywhere (the archive mixed 800x550 and 900x640).
UPDATE_WINDOW_SIZE = (900, 640)
