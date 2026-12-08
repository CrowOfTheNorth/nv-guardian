# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

import gc
import os
import platform
import shutil
import tempfile
import time
from pathlib import Path

import pytest

# Qt tests run without a display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The fake helper pauses between lines for humans; tests don't need that.
os.environ["NG_FAKE_DELAY"] = "0"

# ---- Hermetic: nothing reads the machine (or build chroot) the tests run on ----
# Every test gets its own empty home folder and an empty PATH, so no real
# notify-send, rpm, lspci, nvidia-smi, nv-guardian-cli or nv-guardian is
# found; every system path the app reads points into an empty fake machine.
# Subprocesses use sys.executable or absolute paths. Set here at import too,
# so QApplication and module-level code never see the real ones either.
_SESSION = Path(tempfile.mkdtemp(prefix="ng-tests-"))
FAKE_KERNEL = "7.3.6-300.fc45.x86_64"


def _hermetic_env(base: Path) -> dict[str, str]:
    for sub in ("home", "bin", "config", "state", "cache", "data"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return {
        "HOME": str(base / "home"),
        "XDG_CONFIG_HOME": str(base / "config"),
        "XDG_STATE_HOME": str(base / "state"),
        "XDG_CACHE_HOME": str(base / "cache"),
        "XDG_DATA_HOME": str(base / "data"),
        "XDG_CONFIG_DIRS": str(base / "etc-xdg"),
        "PATH": str(base / "bin"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
    }


os.environ.update(_hermetic_env(_SESSION))
os.environ["TMPDIR"] = str(_SESSION)  # Qt's single-instance sockets live here
os.environ.pop("PYTHONPATH", None)


@pytest.fixture(autouse=True)
def fake_machine(tmp_path_factory, monkeypatch):
    """Per test: fresh home/PATH, and every host path redirected into an empty
    fake machine. Returns the machine's folder (tests may create files in it)."""
    from nv_guardian import backend, diagnostics, driver_info, gpu_temp, icons, probe, selinux, sounds

    root = tmp_path_factory.mktemp("machine")
    for key, value in _hermetic_env(root).items():
        monkeypatch.setenv(key, value)
    machine = root / "fs"
    machine.mkdir()
    monkeypatch.setattr(driver_info, "SYS_MODULE_VERSION", machine / "sys-module-nvidia-version")
    monkeypatch.setattr(driver_info, "SYS_MODULE_NOUVEAU", machine / "sys-module-nouveau")
    monkeypatch.setattr(probe, "OSTREE_BOOTED", machine / "ostree-booted")
    monkeypatch.setattr(icons, "THEME_ICON_CHECK", machine / "hicolor-nv-guardian.png")
    monkeypatch.setattr(backend, "CLI_PATHS", (machine / "usr-bin-nv-guardian-cli",))
    monkeypatch.setattr(backend, "DEV_CLI", machine / "checkout-nv-guardian-cli")  # ../nv-guardian-cli
    monkeypatch.setattr(backend, "HELPER_PATH", machine / "libexec-helper")
    monkeypatch.setattr(backend, "CHECK_HELPER_PATH", machine / "libexec-check-helper")
    monkeypatch.setattr(backend, "AVAILABLE_JSON", machine / "available.json")
    monkeypatch.setattr(diagnostics, "OS_RELEASE", machine / "os-release")
    monkeypatch.setattr(selinux, "SELINUX_FS", machine / "selinux-enforce")  # missing: SELinux is off
    monkeypatch.setattr(selinux, "CONTEXT_FILE", machine / "selinux-context")
    monkeypatch.setattr(gpu_temp, "NVML_LIBRARY", str(machine / "libnvidia-ml.so.1"))
    monkeypatch.setattr(gpu_temp, "PCI_DEVICES", machine / "pci")
    monkeypatch.setattr(gpu_temp, "PROC_GPUS", machine / "proc-gpus")
    monkeypatch.setattr(sounds, "SYSTEM_SOUNDS", machine / "sounds")
    monkeypatch.setattr(platform, "release", lambda: FAKE_KERNEL)
    return machine

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SCENARIOS = sorted(p.name for p in FIXTURES.iterdir() if p.is_dir())


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
    # Tear Qt objects down while the QApplication still exists, in a known
    # order. Leaving it to interpreter shutdown can abort with heap corruption
    # (PySide destroys wrappers and the app in arbitrary order).
    from nv_guardian.ui.resources import clear_cache

    clear_cache()
    app.closeAllWindows()
    for _ in range(3):
        gc.collect()
        app.processEvents()


@pytest.fixture
def scenario(tmp_path):
    """Copy a fixture scenario to a temp dir (tests may modify it)."""

    def make(name: str) -> Path:
        dest = tmp_path / name
        shutil.copytree(FIXTURES / name, dest)
        return dest

    return make


def wait_until(app, condition, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        app.processEvents()
        if condition():
            return True
        time.sleep(0.01)
    app.processEvents()
    return condition()


def pytest_collection_modifyitems(items):
    """The theme tests first: windows left by other tests would be restyled each time."""
    items.sort(key=lambda item: item.path.name != "test_theme.py")
