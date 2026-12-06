# NVIDIA Guardian (v2)

A KDE Plasma tray app for Fedora that will manage the **Universal Blue signed
NVIDIA driver** (`ghcr.io/ublue-os/akmods-nvidia-open:main-<fedora>`), so Easy
Anti-Cheat games work under Secure Boot. It's a rebuild of the prototype in
`../nvidia-guardian/` (now an archive; don't edit it).

- Plan: [docs/REBUILD_PLAN.md](docs/REBUILD_PLAN.md)
- Audit of the old prototype: [docs/CURRENT_STATE.md](docs/CURRENT_STATE.md)

## Status

| Phase | State |
|---|---|
| 0. Clean environment, package layout, move Qt code out of `dev/` | **Done** |
| 1. Extend `signed-nvidia` backend (`status`/`check`/`check-update --json`, …) | **Done** (in `../signed-nvidia`, v0.2.0) |
| 2. Tray + update popups wired to real data | Not started |
| 3. First-run setup wizard | Not started |
| 4. Settings, restore, logs, packaging | Not started |

What works now:

- Tray icon with **Open NVIDIA Guardian** and **Quit**. The tooltip shows your GPU and loaded driver.
- The main window shows the detected GPU and loaded driver version. Detection is read-only, needs no root, and runs off the GUI thread.
- `--detect` prints the same information as JSON.

What it does **not** do yet: check for updates, install anything, or touch
Secure Boot / MOK. The update window exists and is tested, but nothing opens it
until Phase 2. Its Update button stays disabled.

## Requirements (Fedora packages, no venv)

Use Fedora's own packages so a Fedora upgrade can't break the app the way it
broke the old 3.14 venvs:

```bash
sudo dnf install python3-pyside6 python3-pytest
```

Python 3.12 or newer is required (Fedora 45 ships 3.15). PySide6 is deliberately
not listed in `pyproject.toml`, so pip never replaces Fedora's copy.

## Run

From this folder (no `PYTHONPATH` needed):

```bash
/usr/bin/python3 -m nvidia_guardian            # tray app (Ctrl+C or tray → Quit)
/usr/bin/python3 -m nvidia_guardian --detect   # print GPU + driver as JSON
/usr/bin/python3 -m nvidia_guardian --version
/usr/bin/python3 -m nvidia_guardian -v         # debug logging
```

The examples use `/usr/bin/python3` on purpose: if a venv is active, a plain
`python3` may be the venv's interpreter instead of Fedora's.

To run it from anywhere, optionally install it for your user:

```bash
/usr/bin/python3 -m pip install --user --no-deps --no-build-isolation -e .
nvidia-guardian
```

Proper packaging (RPM, autostart, polkit helper) is Phase 4.

## Tests

```bash
/usr/bin/python3 -m pytest
```

Qt tests run offscreen (`QT_QPA_PLATFORM=offscreen` is set in `tests/conftest.py`),
so no window appears.

## Layout

| Path | Purpose | Origin in the archive |
|---|---|---|
| `nvidia_guardian/__main__.py`, `app.py` | Entry point, CLI flags, wiring | replaces `agent/app.py`, `daemon/app.py` (stubs) |
| `nvidia_guardian/controller.py` | Event → tray → notification → update window | `agent/controller.py` (no fake daemon client) |
| `nvidia_guardian/driver_info.py` | GPU + loaded driver detection (`/sys/module/nvidia/version`, `nvidia-smi`, `lspci`) | `daemon/driver_checker.py` (`get_installed_info`) |
| `nvidia_guardian/versions.py` | Version compare; `bump_version` keeps zero padding | `shared/versions.py` + `visual_test.py` helper (fixed) |
| `nvidia_guardian/events.py` | In-process event bus | `shared/event_bus.py` |
| `nvidia_guardian/models.py`, `state.py`, `constants.py` | Data contracts, state, constants | `shared/models.py`, `daemon/state.py`, `shared/constants.py` |
| `nvidia_guardian/ui/tray.py` | Tray icon + menu | `QtTrayManager` in `dev/visual_test.py` |
| `nvidia_guardian/ui/notifications.py` | Notification callbacks + tray popups | `agent/notifications.py`, `QtNotificationManager` |
| `nvidia_guardian/ui/update_window.py` | Update window (notes → progress) | `QtUpdateWindow` (fake steps, `.run` download and scraping removed) |
| `nvidia_guardian/ui/status_window.py` | Main window | replaces the `VisualTestWindow` debug panel |
| `nvidia_guardian/assets/tray-icon.png` | Tray icon | `assets/tray-icon.png` |
| `tests/` | pytest suite | new |

Not carried over (see the reuse table in the plan): `upstream_resolver.py`,
`check_upstream_driver.py`, `.run` download/SHA256 code, `nvidia-driver-switcher.sh`,
D-Bus scaffolding, `docs/roadmap.md`, the stale backup file, the old packaging skeleton.

## Decisions made in Phase 0

- The update window has one size everywhere, **900×640** (`UPDATE_WINDOW_SIZE`). The archive mixed 800×550 and 900×640.
- The archive's "Check for Update" menu item was dropped: it never checked anything. Phase 2 adds a real one.
- The `NG_USE_MOCK*` environment variables were dropped. Phase 2's `--fake-backend` fixtures replace them.
