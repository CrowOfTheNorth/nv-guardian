# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The tests never read the machine they run on (conftest.fake_machine).

Every absolute system path in the app must be one that the fixture points
into the fake machine; a new one fails here until conftest handles it.
"""

import os
import re
from pathlib import Path

from nv_guardian import backend, diagnostics, driver_info, gpu_temp, icons, probe, sounds

PACKAGE = Path(__file__).resolve().parents[1] / "nv_guardian"
SYSTEM_PATH = re.compile(r'"/(?:sys|proc|etc|run|usr|var|lib|boot|dev|tmp)/[^"]*"')

# file -> the system paths in it, and how the tests keep away from them.
REVIEWED = {
    "constants.py": {  # used only through backend's names, which conftest patches
        '"/var/lib/nv-guardian/available.json"', '"/usr/bin/nv-guardian-cli"',
        '"/usr/sbin/nv-guardian-cli"', '"/usr/local/sbin/nv-guardian-cli"',
        '"/usr/libexec/nv-guardian/helper"', '"/usr/libexec/nv-guardian/check-helper"',
    },
    "backend.py": {'"/usr/bin/python3"'},  # only when sys.executable is empty
    "diagnostics.py": {'"/etc/os-release"'},
    "driver_info.py": {'"/sys/module/nvidia/version"', '"/sys/module/nouveau"'},
    "gpu_temp.py": {'"/sys/bus/pci/devices"', '"/proc/driver/nvidia/gpus"'},
    "sounds.py": {'"/etc/xdg"', '"/usr/share/sounds"'},  # XDG_CONFIG_DIRS is set
    "icons.py": {'"/usr/share/icons/hicolor/256x256/apps"'},
    "selinux.py": {'"/sys/fs/selinux/enforce"', '"/proc/self/attr/current"'},
    "probe.py": {'"/run/ostree-booted"'},
}


def test_every_system_path_is_reviewed():
    found: dict[str, set[str]] = {}
    for path in PACKAGE.rglob("*.py"):
        hits = set(SYSTEM_PATH.findall(path.read_text(encoding="utf-8")))
        if hits:
            found[str(path.relative_to(PACKAGE))] = hits
    assert found == REVIEWED


def test_constants_are_only_used_through_backend():
    for path in PACKAGE.rglob("*.py"):
        if path.name in ("constants.py", "backend.py"):
            continue
        text = path.read_text(encoding="utf-8")
        for name in ("AVAILABLE_JSON", "CLI_PATHS", "HELPER_PATH",
                     "CHECK_HELPER_PATH"):
            assert name not in text, f"{path.name} uses {name}; patch it in conftest.fake_machine"


def test_fixture_points_everything_into_the_fake_machine(fake_machine):
    for value in (driver_info.SYS_MODULE_VERSION, driver_info.SYS_MODULE_NOUVEAU,
                  probe.OSTREE_BOOTED, icons.THEME_ICON_CHECK,
                  backend.HELPER_PATH, backend.CHECK_HELPER_PATH, backend.AVAILABLE_JSON, backend.DEV_CLI,
                  diagnostics.OS_RELEASE, gpu_temp.NVML_LIBRARY, gpu_temp.PCI_DEVICES, gpu_temp.PROC_GPUS,
                  sounds.SYSTEM_SOUNDS, *backend.CLI_PATHS):
        assert fake_machine in Path(value).parents
    home = Path(os.environ["HOME"])
    assert fake_machine.parent == home.parent
    assert os.environ["PATH"] == str(home.parent / "bin")
    assert not any(Path(os.environ["PATH"]).iterdir())
