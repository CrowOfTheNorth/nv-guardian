# NV Guardian (v2)

The app's user-visible name is **NV Guardian**. The package, folders and icon
files keep `nvidia-guardian` / `nvidia_guardian` until the public-release rename.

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
| 2. Tray + update popups wired to real data | **Done** |
| 3. First-run setup wizard | Not started |
| 4. Settings, restore, logs, packaging | Not started |

What works now:

- **Tray icon** (CrowOfTheNorth's shield icon, all sizes in one QIcon) that shows the real
  state with a small dot in the bottom-right corner: none = up to date, amber =
  update available, purple = reboot required, red = needs attention, blue =
  working. The tooltip says why.
- **Tray menu:** Check for updates now · Install driver update… (when there is
  one) · Open NV Guardian · Game compatibility check · Settings · Quit.
- **Update popup** when `/var/lib/signed-nvidia/available.json` reports a new
  driver: "NVIDIA X is available. Includes a Linux system update." (no raw
  kernel strings in the popup or tray) with Update now · Remind me in
  1 day · Skip this version · Details (1 day / 3 days / 1 week). After 14 days
  on an old driver it adds the kernel security sentence. Skip and snooze are
  per (driver, kernel) pair, so a newer driver or kernel pops up again.
- **Update window:** an ordinary dialog sized to its content: a "620.85.02 →
  625.12.04" header with the exact current/available driver and kernel builds
  and the GPU right under it, a short "What happens" paragraph, and "View
  NVIDIA's release notes" (NVIDIA's page via GitHub, or the GitHub release tag
  page while offline; "Release notes unavailable." only if GitHub says there
  is no such release). Then a progress bar and step list driven only
  by the helper's `@@PROGRESS` lines, with a collapsible log. The ending
  comes only from the exit code: 20 → Reboot now / Later, 0 → done, password
  prompt cancelled → nothing changed, anything else → didn't finish (log opens).
- **Main window** with GPU, driver, kernel, signer, Secure Boot, key and last
  check, plus a read-only readiness list (plain words; backend details under
  "Show details").
- **Settings:** popup on/off, "Remind me later" default, start at login
  (`~/.config/autostart/nvidia-guardian.desktop`), forget skipped version.
  Stored in `~/.config/nvidia-guardian/settings.json` (honours `XDG_CONFIG_HOME`).
- Nothing blocks the GUI thread: backend calls are `QProcess`, release notes
  use `QNetworkAccessManager`, GPU detection uses the thread pool.

Normal screens never show internal names (check-update, MOK, kargs, polkit,
exit codes); those go only in the collapsible log. A test enforces this for
every fixture scenario.

Not yet: the setup wizard (Phase 3), restore and logs (Phase 4).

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

### Try every popup and window safely: `--fake-backend`

```bash
/usr/bin/python3 -m nvidia_guardian --fake-backend tests/fixtures/update-available
```

The app then reads `status.json`, `check.json` and `available.json` from that
folder, and "runs" helper actions by replaying `<action>.out` / `<action>.exit`
(`nvidia_guardian/fake_helper.py`). Nothing on the system changes, and the
tray tooltip and windows say **FAKE BACKEND**. Scenarios in `tests/fixtures/`:

| Scenario | What you see |
|---|---|
| `up-to-date` | Plain icon, no popup |
| `update-available` | Badge + popup; Update now runs 8 steps and ends with Reboot now / Later |
| `held-20-days` | Same, plus the security sentence |
| `reboot-pending` | Reboot badge |
| `offline` | Warning; "Check for updates now" fails politely |
| `update-fails` | Update stops at step 4, log opens, Update now can retry |
| `setup-incomplete` | Warning; readiness list shows two ✘ items |

Editing the scenario's `available.json` while the app runs triggers a refresh,
like the real check timer does. `NG_FAKE_DELAY=1` slows the replay down.
Settings are real even in fake mode (`~/.config/nvidia-guardian/`).

### Real backend

The app finds `signed-nvidia` via `--backend`, `PATH`, `/usr/local/sbin`,
`/usr/sbin`, then the sibling checkout `../signed-nvidia/` (with a warning).
`status --json` and `check --json` run without root; the popup data comes
from the world-readable `available.json` written by the daily
`signed-nvidia-check.timer`.

Privileged actions only go through
`pkexec /usr/libexec/nvidia-guardian/helper <action>`. The helper
(`helper/nvidia-guardian-helper`) takes exactly one action from a fixed list
(`check-update`, `update`, `setup`, `mok-cleanup`, `kargs`, `reboot`;
`self-update` is reserved and refused until Phase 4) and runs one fixed
`signed-nvidia` command line with a clean environment. It only trusts a
root-owned, non-writable `signed-nvidia` in `/usr/local/sbin` or `/usr/sbin`.

To use the real helper:

```bash
cd ../signed-nvidia && sudo make install          # signed-nvidia → /usr/local/sbin, check timer
cd ../nvidia-guardian-v2 && sudo make install-helper   # helper + polkit policy (auth_admin_keep)
```

Without `make install-helper`, the app falls back to this checkout's helper
(it logs a warning, and pkexec asks for the password every time). If
signed-nvidia isn't installed either, that dev helper runs the sibling checkout
as root with a warning. That's fine for testing on your own machine, but it
means a user-writable file runs as root. `sudo make uninstall-helper`
removes the helper and policy.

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
| `nvidia_guardian/controller.py` | Snapshot → tray / popup / windows; runs helper actions; watches `available.json` | `agent/controller.py` (rewritten) |
| `nvidia_guardian/backend.py` | Finds signed-nvidia and the helper; real vs. fake backend; `@@PROGRESS` parser | new |
| `nvidia_guardian/snapshot.py` | Tray-state rules, plain-language problem texts, popup text | new |
| `nvidia_guardian/settings.py` | Settings file, skip/snooze rules, autostart file | new |
| `nvidia_guardian/fake_helper.py` | Replays fixture output for `--fake-backend` | new (replaces `NG_USE_MOCK*`) |
| `nvidia_guardian/driver_info.py` | GPU + loaded driver detection (`/sys/module/nvidia/version`, `nvidia-smi`, `lspci`) | `daemon/driver_checker.py` (`get_installed_info`) |
| `nvidia_guardian/versions.py` | Version compare; `bump_version` keeps zero padding | `shared/versions.py` + `visual_test.py` helper (fixed) |
| `nvidia_guardian/events.py` | In-process event bus | `shared/event_bus.py` |
| `nvidia_guardian/models.py`, `state.py`, `constants.py` | JSON contracts (`available.json`, `status`, `check`), state, constants | `shared/models.py`, `daemon/state.py`, `shared/constants.py` |
| `nvidia_guardian/ui/tray.py` | Tray icon + menu | `QtTrayManager` in `dev/visual_test.py` |
| `nvidia_guardian/ui/resources.py` | Assets + per-state badge icons | new |
| `nvidia_guardian/ui/notifications.py` | Update popup (`notify-send` actions, dialog fallback) | `agent/notifications.py`, `QtNotificationManager` |
| `nvidia_guardian/ui/update_window.py` | Update window, async release notes | `QtUpdateWindow` (fake steps, `.run` download and scraping removed) |
| `nvidia_guardian/ui/processes.py` | `QProcess` runners (helper actions, status/check) | new |
| `nvidia_guardian/ui/status_window.py` | Main window | replaces the `VisualTestWindow` debug panel |
| `nvidia_guardian/ui/dialogs.py` | Settings and readiness dialogs | new |
| `nvidia_guardian/icons.py`, `assets/nv-guardian-blue-<size>.png` | CrowOfTheNorth's icon in 16–512 px, used for tray, windows, notifications and the autostart entry. `nv-guardian-blue-source.png` is the 1254 px master: kept in the repo, never loaded, not packaged | new (the archive's NVIDIA-logo `tray-icon.png` was removed) |
| `helper/` | Root helper + polkit policy (`make install-helper`) | rewrite of the skeleton policy |
| `tests/` | pytest suite | new |

Not carried over (see the reuse table in the plan): `upstream_resolver.py`,
`check_upstream_driver.py`, `.run` download/SHA256 code, `nvidia-driver-switcher.sh`,
D-Bus scaffolding, `docs/roadmap.md`, the stale backup file, the old packaging skeleton.

## Decisions made in Phase 0

- ~~The update window has one size everywhere, 900×640.~~ Replaced in the Phase 3 polish: the window is a normal dialog sized to its content.
- The archive's "Check for Update" menu item was dropped: it never checked anything. Phase 2 adds a real one.
- The `NG_USE_MOCK*` environment variables were dropped. Phase 2's `--fake-backend` fixtures replace them.

## Decisions made in Phase 2

- The popup is a real Plasma notification with buttons (`notify-send --action`,
  run in a `QProcess`). Notifications only have flat buttons, so "Remind me" in
  the popup uses the default snooze from Settings; **Details** opens a dialog
  with the 1 day / 3 days / 1 week choice. Without `notify-send`, the dialog is
  shown directly.
- An update is the (driver, kernel) pair: skipping 625.12.04 on kernel 7.4.2
  doesn't hide 625.12.04 on a newer kernel (that one carries kernel security fixes).
- A dismissed popup (closed without a choice) doesn't come back in the same
  session; "Check for updates now" shows it again. Snooze and skip are saved.
- Tray priority: working > reboot required > setup problems > update > failed check > up to date.
  A skipped update shows the plain icon; the menu still offers "Install driver update…".
- Release notes: NVIDIA's GitHub release for each driver contains only a link to
  its driver details page, so the window shows that link. No text is scraped.
- `signed-nvidia`'s `@@PROGRESS` texts were changed to plain words, because they appear in the step list.
- Quit is refused while a driver operation is running.
