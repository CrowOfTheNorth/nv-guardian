# Developing NV Guardian

How the app works, how to run, test and package it, and why it's built this way. For
installing and using it, see the [README](../README.md).

Everything it installs is called `nv-guardian`, the Python module `nv_guardian`, and the
command that does the root work `nv-guardian-cli` (in [backend/](../backend/README.md)).
The driver comes from `ghcr.io/ublue-os/akmods-nvidia-open:main-<fedora>`. NV Guardian is
a rebuild of an earlier prototype ("the archive" below), made in phases; the
decisions at the end are listed by phase.

## What the app does

- **One main window** (about 940×720, remembers its size and position), like
  the NVIDIA app on Windows: a sidebar with the icon and **Home · Driver
  update · Game compatibility · Setup · Settings**. Every page is laid out from
  the top in a readable-width column with normal spacing; spare space stays at
  the bottom. Tray items, popup buttons and in-page buttons all open this
  window at the right page; there is only ever one, brought to the front if
  it's open. Nothing else opens a window except the system password prompt.
  The sidebar is disabled while a password-protected action runs.
- **Tray icon** (the shield icon, all sizes in one QIcon) that shows the real
  state with a small dot in the bottom-right corner: none = up to date, amber =
  update available, purple = reboot required, red = needs attention, blue =
  working. The tooltip says why.
- **Tray menu:** Check for updates · Install driver update… (when there is
  one) · Open NV Guardian · Game compatibility check · Settings · Quit.
- **Update popup** when `/var/lib/nv-guardian/available.json` reports a new
  driver: "NVIDIA X is available. Includes a Linux system update." (no raw
  kernel strings in the popup or tray) with Update now · Remind me in
  1 day · Skip this version · Details (opens the Driver update page, which
  has the 1 day / 3 days / 1 week choice). After 14 days
  on an old driver it adds the kernel security sentence. Skip and snooze are
  per (driver, kernel) pair, so a newer driver or kernel pops up again.
- **Driver update page:** a "620.85.02 →
  625.12.04" header with the exact current/available driver and kernel builds
  and the GPU right under it, a short "What happens" paragraph, and "View
  NVIDIA's release notes" (NVIDIA's page via GitHub, or the GitHub release tag
  page while offline; "Release notes unavailable." only if GitHub says there
  is no such release), then Skip this version · Remind me in [1 day ▾] ·
  Update now. Then a progress bar and step list driven only
  by the helper's `@@PROGRESS` lines, with a collapsible log. The ending
  comes only from the exit code: 20 → Restart now / Later and what was installed, 0 → done, 51 → a question, password
  prompt cancelled → nothing changed, anything else → didn't finish (log opens).
  After an interrupted update the same page does the repair, with its own titles.
  With no update, the page says so and offers "Check for updates".
- **Home page:** one summary line at the top ("✔ Ready for anti-cheat games ·
  Driver is up to date", or what needs attention, with ⚠/✘), the graphics
  card and loaded driver, an update card when there is one, the last check,
  and the system facts under "Show details". One **Check for updates**
  button runs a real check and looks at the graphics card and driver again.
- **Game compatibility page:** the pass/fail list in plain words (the
  technical names, backend messages and fix commands are under "Show
  details"), Check again, Open setup assistant.
- **Settings page**, applied as soon as something changes (no Save button):
  popup on/off, "Remind me later" default, **Use my system colors**, start at login
  (`~/.config/autostart/nv-guardian.desktop`), forget skipped version,
  **Check for driver updates every day** (turns the check timer on or off
  through the password prompt; the box always shows what the system reports),
  **Copy diagnostics**, and **Go back to the RPM Fusion driver** (warning,
  the same list of other programs that may go as in the uninstall, "I understand"
  box, one-time password for the blue screen, then Restart
  now and the blue-screen steps if a key was queued). After NV Guardian took
  over from fortnite-on-linux it also offers **Remove fortnite-on-linux**.
  Stored in `~/.config/nv-guardian/settings.json` (honours `XDG_CONFIG_HOME`).
- **GPU temperature page** (a button in Settings, no sidebar entry; also "Show GPU temperature" in
  the tray menu): see "GPU temperature (1.1.0)" below.
- **Starting:** on a first run (setup not confirmed yet) the window opens at
  the Setup page. Once setup is confirmed, NV Guardian starts in the tray
  only; the window opens from a tray click, the tray menu or a popup button.
- **Log:** `~/.local/state/nv-guardian/guardian.log` (honours
  `XDG_STATE_HOME`), rotated at 512 KiB with 3 old files. It holds what ran
  and the helper's output; passwords go to the helper's stdin and are never
  logged. **Copy diagnostics** puts versions, `status`/`check --json`,
  `available.json`, the last driver update's output and the end of the log on
  the clipboard.
- **Setup page** (Phase 3 setup assistant): opens on a first launch until setup is
  confirmed, and from the sidebar or Game compatibility → "Open setup
  assistant". It always shows the
  first step this computer still needs, worked out from real state
  (`status`/`check`/`kargs --json`, `lspci`, `/run/ostree-booted`), so it
  resumes by itself after every restart and never repeats a finished step:
  1. Unsupported (Atomic Fedora, no NVIDIA card, pre-Turing card) or the
     driver status can't be read → explains why, nothing to do.
  2. Firmware settings off (Secure Boot, TPM, IOMMU) → what to change in the
     BIOS/UEFI, **Check again**. An Intel IOMMU that the firmware offers (ACPI's
     DMAR table) but Fedora hasn't turned on yet isn't one of these: step 4 adds
     `intel_iommu=on`. If it's still off after that restart, it is.
  3. "System check: Everything looks good" with what passed, until **Continue**;
     then "What will happen" (only when the driver is really being switched).
  4. Startup settings missing → **Apply**, then restart.
  5. Security key not added → one-time password (twice, 8+ characters, sent
     to the helper's stdin, never logged or stored) → illustrated guide to the
     blue screen (drawn mockups, step by step, plus "Show these steps on my
     phone") → **Restart now**.
  6. Driver not installed/running → same progress view as the Driver update page → restart.
     If the driver or its kernel can't be had, nothing changes and the page says so.
  7. Old akmods key still trusted → new one-time password → "Delete" guide → restart.
  8. Anything else still failing → plain list, **Check again**.
  9. All good → "You're ready for anti-cheat games" or, when nothing had to
     change (like a fortnite-on-linux machine), "Your NVIDIA driver is
     already set up for anti-cheat games", with **Start NV Guardian when I
     sign in** and **Check for driver updates every day** → one password
     prompt (helper `adopt`), then the tray. Coming from fortnite-on-linux,
     it then asks "Remove the old fortnite-on-linux tool?" (Keep it /
     Remove it); nothing is removed without that click.

  A restart that didn't do its job (the blue screen was missed, the settings
  didn't take) is detected from the boot in which nv-guardian-cli queued the
  change versus the current boot, and the page says so plainly.
- Nothing blocks the GUI thread: backend calls are `QProcess`, release notes
  use `QNetworkAccessManager`, GPU detection uses the thread pool.

Normal screens never show internal names (check-update, MOK, kargs, polkit,
exit codes); those go only in the collapsible log. A test enforces this for
every fixture scenario.

- **Flatpak games:** nv-guardian-cli keeps the Flatpak NVIDIA graphics runtime
  (`GL`/`GL32`) matched to the driver. Game compatibility has a "Flatpak
  graphics runtime matches your driver" item with **Fix now**; the Driver
  update page warns (never blocks) when Flathub hasn't published the runtime
  for the new driver yet.
- **Taking over from nvidia-flatpak-sync**, like fortnite-on-linux: setup
  does it as part of taking over; a machine set up earlier gets **Take over**
  and then **Remove nvidia-flatpak-sync** in Settings. Setup offers to remove
  whichever old tools are still installed.
- **Uninstall NV Guardian** (app menu entry, or Settings → "Uninstall NV
  Guardian…"): choose RPM Fusion or nouveau, optionally remove the Universal
  Blue key (off by default) and put the old tools' settings back, see a
  summary, then the steps run in order and a failing step stops the rest.
  The summary also lists the other programs that would go because they need
  the NVIDIA driver (CUDA tools, container toolkit, …), from a dnf dry run
  that needs no password and changes nothing (`restore-preview`). **Uninstall**
  stays off until it has answered; if it can't find out, the page says so.
  The final checklist lists only what the backend reported (`removed:`,
  `changed:`, `put back:` lines), shows the blue-screen steps if a key was
  queued, and offers **Restart to finish**.
- **About** (bottom of the sidebar): version, description, credits, license,
  **Support NV Guardian ❤** and a note about supporting Universal Blue.
  Settings ends with a small "Support development" link.
- **One notification style:** every notification (update available, no update,
  check results, reboot reminders, setup notices, errors) is sent the same way
  (`notifications.base_args`): app name "NV Guardian" and the shield logo.
- **`--show` / `--uninstall`** and one instance per user: starting NV Guardian
  again (for example from the app menu) opens the running one's window.

## Requirements (Fedora packages, no venv)

Use Fedora's own packages so a Fedora upgrade can't break the app the way it
broke the old 3.14 venvs:

```bash
sudo dnf install python3-pyside6 python3-pytest
sudo dnf install python3-qrcode   # optional: QR code for "Show these steps on my phone"
```

Without `python3-qrcode`, "Show these steps on my phone" shows the steps as
large text to photograph instead.

Python 3.12 or newer is required (Fedora 45 ships 3.15). PySide6 is deliberately
not listed in `pyproject.toml`, so pip never replaces Fedora's copy.

## Run

From this folder (no `PYTHONPATH` needed):

```bash
/usr/bin/python3 -m nv_guardian            # tray app (Ctrl+C or tray → Quit)
/usr/bin/python3 -m nv_guardian --detect   # print GPU + driver as JSON
/usr/bin/python3 -m nv_guardian --version
/usr/bin/python3 -m nv_guardian -v         # debug logging
/usr/bin/python3 -m nv_guardian --show     # open the window (or the running one's)
/usr/bin/python3 -m nv_guardian --uninstall  # open the Uninstall page
```

`data/nv-guardian.desktop` ("NV Guardian", `--show`) and
`data/uninstall-nv-guardian.desktop` ("Uninstall NV Guardian",
`--uninstall`) are the two app menu entries; the RPM installs them (see
"Packaging").

The examples use `/usr/bin/python3` on purpose: if a venv is active, a plain
`python3` may be the venv's interpreter instead of Fedora's.

### Try every window safely: `--fake-backend`

```bash
/usr/bin/python3 -m nv_guardian --fake-backend tests/fixtures/update-available
```

The app then reads `status.json`, `check.json` and `available.json` from that
folder, and "runs" helper actions by replaying `<action>.out` / `<action>.exit`
(`nv_guardian/fake_helper.py`). Nothing on the system changes, and the
tray tooltip and windows say **FAKE BACKEND**. Popups and other notifications are only
logged in fake mode ("update popup: …"), because on the desktop they'd look like a real
driver update. Scenarios in `tests/fixtures/`:

| Scenario | What you see |
|---|---|
| `up-to-date` | Plain icon, no popup |
| `update-available` | Badge + popup; Update now runs 11 steps and ends with "What was installed" and Restart now / Later |
| `held-20-days` | Same, plus the security sentence |
| `reboot-pending` | Restart badge |
| `offline` | Warning; "Check for updates" fails politely |
| `cant-verify` | New drivers can't be confirmed as genuine: tray warning and Driver update page, no popup |
| `update-fails` | Update stops at step 3, log opens, **Try again** |
| `update-no-copy` | Update now pauses ("Waiting for your choice") and asks "Update without a way back?", with **Not now** as the default |
| `update-interrupted` | An update was cut off and couldn't be undone completely: Home, the tray and a notification say so; **Repair and update to 625.12.04** shows 12 steps |
| `update-basic-driver` | The NVIDIA driver couldn't be put back, so Fedora's basic graphics driver is running: Home, the tray and a notification say so, and the repair puts the NVIDIA driver back |
| `setup-incomplete` | Warning; Game compatibility shows two ✘ items; Setup opens at the startup settings |
| `setup-fresh` | RPM Fusion driver: walk the whole switch, from "What will happen" to the final screen (see below) |
| `setup-from-nouveau` | Fedora's basic driver, as on real hardware: Home says the NVIDIA driver isn't installed, **Set up**; every step that ends with exit code 20 leads to "Restart to finish" although the state hasn't changed yet |
| `setup-key-missed` | Restarted but the blue screen was missed: "The security key wasn't added", try again |
| `setup-remove-key` | Universal Blue driver running, old key still there: opens at "Remove the old security key" |
| `setup-already-fortnite` | Already set up by fortnite-on-linux: the single "already set up" screen |
| `setup-already-nv-guardian` | Already set up by nv-guardian-cli: the same screen |
| `setup-unsupported-gpu` | GeForce GTX 1080: "isn't supported" |
| `setup-firmware` | Secure Boot and IOMMU off: firmware instructions |
| `setup-atomic` | Atomic Fedora: not needed there |
| `setup-test-no-gpu` | A VM with `TEST_NO_GPU=1` in `/etc/nv-guardian.conf`: no NVIDIA card, but setup carries on (opens at the startup settings) and the sidebar shows **TEST MODE** |
| `setup-test-no-gpu-restarted` | The same VM after installing the driver and restarting: setup goes on to its last screen |
| `setup-driver-not-started` | A real card, restarted after the install, but the driver isn't running: "The NVIDIA driver didn't start", with likely causes and **Copy diagnostics** |
| `setup-already-both` | fortnite-on-linux and nvidia-flatpak-sync both installed: after Continue, "Remove the old tools?" |
| `flatpak-runtime-behind` | Game compatibility: ⚠ Flatpak runtime, **Fix now** installs it |
| `update-no-flatpak-runtime` | Update available, but Flathub has no matching runtime yet: warning on the Driver update page |
| `old-flatpak-sync` | Set up with an early version, with nvidia-flatpak-sync still active: Settings → **Take over**, then **Remove** |
| `uninstall` | Everything to uninstall: both old tools' backups, the package. Settings → Uninstall NV Guardian… |
| `uninstall-no-rpmfusion` | RPM Fusion's non-free source is off: its driver is greyed out, with a note, in the uninstall and in Settings |

**Uninstall** works in every scenario (it's safe: only the fake helper runs).
In fake mode it removes only files in the working copy (`settings.json`,
`autostart.desktop`, `guardian.log`); "Restart to finish" replays `reboot`.
Never try the uninstall with the real backend on a machine you need.

The app works on a private copy of the scenario folder (its path is logged at
start), so runs never change `tests/fixtures/`. Editing `available.json` in
that copy while the app runs triggers a refresh, like the real check timer
does. `NG_FAKE_DELAY=1` slows the replay down. In fake mode the settings and
the autostart entry also live in that copy, so a walkthrough never changes
your real ones.

**Walking through setup with `setup-fresh`:** after a successful action the
fake helper copies `after-<action>[-N]/` over the working copy (N = how many
times that action ran). "Restart now" doesn't restart anything; it moves the
fake machine to its next boot (`after-reboot-1` … `-4`) and the assistant
shows the next step, as it would after a real restart. Any password of 8+
characters works. To start over, quit and run the command again (it makes a
fresh copy).

**First run or not:** `setup-*` scenarios have no `settings.json`, so they
start like a first run (the window opens at Setup). The other scenarios ship
`{"setup_complete": true}`, so they start in the tray only, like an
installed machine: click the tray icon to open the window.

**Settings actions** work in every scenario: the daily check toggle
(`timer-on`/`timer-off`), Restore RPM Fusion driver (`restore`) and, in
`setup-already-fortnite` after Continue, Remove fortnite-on-linux
(`remove-old-tool`). Their effects only change the keys in
`after-<action>/status.patch.json`. The log of a fake run goes into the
working copy (`guardian.log`), not `~/.local/state`.

### Real backend

The app finds `nv-guardian-cli` via `--backend`, then `/usr/bin` (the RPM),
`/usr/sbin`, `/usr/local/sbin` (`make install`), `PATH`, then this checkout's `backend/` (with a warning).
`status --json` and `check --json` run without root; the popup data comes
from the world-readable `available.json` written by the daily
`nv-guardian-check.timer`.

Privileged actions only go through
`pkexec /usr/libexec/nv-guardian/helper <action>`. The helper
(`helper/nv-guardian-helper`) takes exactly one action from a fixed list
(`update`, `setup`, `mok-cleanup`, `kargs`, `adopt`,
`adopt-no-timer`, `timer-on`, `timer-off`, `restore` (password on stdin),
`restore-nouveau`, `remove-key`, `purge`, `purge-put-back`, `remove-packages`,
`remove-old-tool`, `fedora-updates`, `reboot`, `reboot-wait-10` to `reboot-wait-30`
(restart, with that many seconds for the blue screen);
`self-update` is reserved and refused) and runs one fixed
`nv-guardian-cli` command line with a clean environment. It only trusts a
root-owned, non-writable `nv-guardian-cli` in `/usr/bin`, `/usr/sbin` or
`/usr/local/sbin`, in that order.

**Check for updates** has a helper of its own,
`pkexec /usr/libexec/nv-guardian/check-helper`
(`helper/nv-guardian-check-helper`), and its own polkit action: no password
for the user at the computer (`allow_active=yes`), a password for everyone
else. It ignores arguments, environment and stdin, and can only run
`nv-guardian-cli check-update --json`, which never installs anything. pkexec
picks the polkit action by program path, so it can't be an action of the main
helper. If the daily check is running, the button's check waits up to a minute
for it; after that NV Guardian says one is already underway. Installing or updating
waits too, for up to 30 minutes.

To use the real helpers:

```bash
sudo make -C backend install   # nv-guardian-cli → /usr/local/sbin, check timer
sudo make install-helper       # both helpers + polkit policy
```

Without `make install-helper`, the app falls back to this checkout's helper
(it logs a warning, and pkexec asks for the password every time, also for update
checks). If nv-guardian-cli isn't installed either, that dev helper runs the one in
`backend/` (the check helper never does, so checking fails then)
as root with a warning. That's fine for testing on your own machine, but it
means a user-writable file runs as root. `sudo make uninstall-helper`
removes the helpers and policy.

## Packaging

One noarch RPM, `nv-guardian`, built for Fedora 45 x86_64 with mock. It
contains the app and nv-guardian-cli:

```bash
sudo dnf install mock && sudo usermod -aG mock $USER   # once; log out and in again
make rpm            # dist/nv-guardian-<version>.noarch.rpm
make rpm-local      # quicker rpmbuild on this machine (no mock)
```

`make rpm` builds from the last commit (`git archive HEAD`), so
commit first; it warns about uncommitted changes. There's one
version number: `nv_guardian/__init__.py`, the `nv-guardian-cli` script and
`nv-guardian.spec` must agree, and a test checks that.
Both test suites run in `%check`. An RPM you build yourself is unsigned.

| From | Installs |
|---|---|
| the app | The Python package; `/usr/bin/nv-guardian`; the root helpers `helper` and `check-helper` in `/usr/libexec/nv-guardian/` and their polkit policy; the two app menu entries (**NV Guardian**, **Uninstall NV Guardian**); the icon in `/usr/share/icons/hicolor/<size>/apps/nv-guardian.png`; AppStream metadata (`io.github.CrowOfTheNorth.NVGuardian`) |
| `backend/` | `/usr/bin/nv-guardian-cli`, the daily check timer (off until setup turns it on), `nv-guardian-flatpak.service` (off; on only while an update left Flatpak work) |

The autostart entry (Settings) is written per user when the setting is on; in
an installed copy it runs `/usr/bin/nv-guardian` with the theme
icon, never a path into a checkout. `docs/VM_TEST.md` walks through testing the
RPM in a virtual machine.

**Names and SELinux:** nothing in `/usr/bin` may start with `nvidia`. Fedora's
policy labels `/usr/bin/nvidia.*` as the X server's program (`xserver_exec_t`).
The launcher once had such a name, so the app, its
helper and dnf all ran as the X server, which may not start package scripts, and
the driver install failed. So:

- the build fails if any installed file would get a special label
  (`tools/check_labels.sh`, with the policy's own rules);
- the app shows an error and stops if it isn't running as `unconfined_t`
  (`nv_guardian/selinux.py`), and both root helpers refuse to work (exit 4).

**What Discover shows:** for a downloaded `.rpm`, Discover takes the title from
the file name up to the first dot ("nv-guardian-1") and always uses a generic
icon. Nothing in the package can change that page. After
installing, the name and developer come from the AppStream metadata (Discover
needs its `<pkgname>`). The icon stays generic because of a Discover bug that KDE
has already fixed for a later version (Discover commit `995b5a98`, needs
KIconThemes 6.33). The **Launch**
button opens the first `.desktop` file in the package, which is why the
uninstall entry is called `uninstall-nv-guardian.desktop`.

## Tests

```bash
/usr/bin/python3 -m pytest -q      # the app
make -C backend lint test          # the backend
make test                          # both
```

Qt tests run offscreen (`QT_QPA_PLATFORM=offscreen` is set in `tests/conftest.py`),
so no window appears.

The tests never read the machine they run on (`fake_machine` in
`tests/conftest.py`). Each test gets an empty home folder and an empty `PATH`
(no real `rpm`, `lspci`, `notify-send`, `nv-guardian-cli`), and every system path
the app reads (`/sys/module/nvidia/version`, `/etc/os-release`, the installed
icon and helper, …) points into an empty fake machine. `tests/test_hermetic.py`
fails if the app gains a system path the fixture doesn't cover. The same
suite runs in the RPM's `%check` under mock.

## Layout

| Path | Purpose | Origin in the archive |
|---|---|---|
| `nv_guardian/__main__.py`, `app.py` | Entry point, CLI flags, wiring | replaces `agent/app.py`, `daemon/app.py` (stubs) |
| `nv_guardian/controller.py` | Snapshot → tray / popup / windows; runs helper actions; watches `available.json` | `agent/controller.py` (rewritten) |
| `nv_guardian/backend.py` | Finds nv-guardian-cli and the helper; real vs. fake backend; `@@PROGRESS` parser | new |
| `nv_guardian/snapshot.py` | Tray-state rules, plain-language problem texts, popup text | new |
| `nv_guardian/settings.py` | Settings file, skip/snooze rules, autostart file | new |
| `nv_guardian/fake_helper.py` | Replays fixture output for `--fake-backend` | new (replaces `NG_USE_MOCK*`) |
| `nv_guardian/driver_info.py` | GPU + loaded driver detection (`/sys/module/nvidia/version`, `nvidia-smi`, `lspci`) | `daemon/driver_checker.py` (`get_installed_info`) |
| `nv_guardian/gpu_temp.py` | GPU temperature: NVML (ctypes), `nvidia-smi` fallback, power-down rules, thresholds, alarm | new |
| `nv_guardian/sounds.py` | Short sounds of the desktop's theme, copies of the user's own | new |
| `nv_guardian/ui/temperature.py`, `temperature_page.py`, `temp_icon.py`, `sound_player.py` | Reads and shows it; its page; the number on the icon; `pw-play` | new |
| `nv_guardian/versions.py` | Version compare; `bump_version` keeps zero padding | `shared/versions.py` + `visual_test.py` helper (fixed) |
| `nv_guardian/events.py` | In-process event bus | `shared/event_bus.py` |
| `nv_guardian/models.py`, `state.py`, `constants.py` | JSON contracts (`available.json`, `status`, `check`), state, constants | `shared/models.py`, `daemon/state.py`, `shared/constants.py` |
| `nv_guardian/ui/tray.py` | Tray icon + menu | `QtTrayManager` in `dev/visual_test.py` |
| `nv_guardian/ui/resources.py` | Assets + per-state badge icons | new |
| `nv_guardian/ui/main_window.py` | The one window: sidebar, page stack, layout helpers, saved geometry | replaces the separate windows and dialogs |
| `nv_guardian/ui/notifications.py` | Update popup (`notify-send` actions; Details / no notify-send → Driver update page) | `agent/notifications.py`, `QtNotificationManager` |
| `nv_guardian/ui/update_page.py` | Driver update page, async release notes | `QtUpdateWindow` (fake steps, `.run` download and scraping removed) |
| `nv_guardian/ui/processes.py` | `QProcess` runners (helper actions; status/check for the tray, status/check/kargs/lspci for setup) | new |
| `nv_guardian/setup_stage.py` | Which setup step this computer is on, from real state only | new |
| `nv_guardian/probe.py` | GPU generation from `lspci -nn`, Atomic Fedora | new |
| `nv_guardian/ui/setup_assistant.py` | The setup assistant (Setup page) | new (replaces the archive's wizard ideas) |
| `nv_guardian/ui/progress.py` | Step list + progress bar shared by the Driver update and Setup pages | split out of the update window |
| `nv_guardian/ui/qr.py` | QR code for the phone (optional `python3-qrcode`) | new |
| `nv_guardian/assets/mok/*.svg`, `tools/make_mok_screens.py` | Drawn mockups of the blue key screen, and their generator | new |
| `tools/make_setup_fixtures.py` | Writes the `tests/fixtures/setup-*` scenarios | new |
| `nv_guardian/ui/home_page.py` | Home page | replaces the `VisualTestWindow` debug panel |
| `nv_guardian/ui/pages.py` | Game compatibility and Settings pages | new |
| `nv_guardian/ui/theme.py` | The dark look, and "Use my system colors" | new |
| `nv_guardian/uninstall.py`, `ui/uninstall_page.py` | Uninstall steps (order, user files) and the Uninstall page | new |
| `nv_guardian/ui/about_page.py`, `links.py` | About page; every web address, from one `GITHUB_ACCOUNT` constant | new |
| `nv_guardian/ui/single_instance.py` | One instance per user; `--show` / `--uninstall` hand-over | new |
| `data/*.desktop` | The two app menu entries | new |
| `data/io.github.CrowOfTheNorth.NVGuardian.metainfo.xml` | AppStream metadata for Discover | new |
| `nv-guardian.spec`, `Makefile` (`rpm`, `rpm-local`) | RPM packaging | replaces the old packaging skeleton |
| `docs/VM_TEST.md` | Testing the RPMs in a virt-manager VM | new |
| `nv_guardian/icons.py`, `assets/nv-guardian-<size>.png` | The app's icon in 16–512 px, used for tray, windows, notifications and the autostart entry. `nv-guardian-source.png` is the 1254 px master: kept in the repo, never loaded, not packaged | new (the archive's NVIDIA-logo `tray-icon.png` was removed) |
| `helper/` | Root helper, password-free check helper, polkit policy (`make install-helper`) | rewrite of the skeleton policy |
| `tests/` | pytest suite | new |

Not carried over from the prototype: `upstream_resolver.py`,
`check_upstream_driver.py`, `.run` download/SHA256 code, `nvidia-driver-switcher.sh`,
D-Bus scaffolding, `docs/roadmap.md`, the stale backup file, the old packaging skeleton.

## Decisions made in Phase 0

- ~~The update window has one size everywhere, 900×640.~~ Replaced: there is one main window (about 940×720) and the update is a page in it.
- The archive's "Check for Update" menu item was dropped: it never checked anything. Phase 2 adds a real one.
- The `NG_USE_MOCK*` environment variables were dropped. Phase 2's `--fake-backend` fixtures replace them.

## Decisions made in Phase 2

- The popup is a real Plasma notification with buttons (`notify-send --action`,
  run in a `QProcess`). Notifications only have flat buttons, so "Remind me" in
  the popup uses the default snooze from Settings; **Details** opens the
  Driver update page, which has the 1 day / 3 days / 1 week choice. Without
  `notify-send`, that page opens directly. (Before the one-window change this
  was a separate dialog.)
- An update is the (driver, kernel) pair: skipping 625.12.04 on kernel 7.4.2
  doesn't hide 625.12.04 on a newer kernel (that one carries kernel security fixes).
- A dismissed popup (closed without a choice) doesn't come back in the same
  session; "Check for updates now" shows it again. Snooze and skip are saved.
- Tray priority: working > reboot required > setup problems > update > failed check > up to date.
  A skipped update shows the plain icon; the menu still offers "Install driver update…".
- Release notes: NVIDIA's GitHub release for each driver contains only a link to
  its driver details page, so the window shows that link. No text is scraped.
- `nv-guardian-cli`'s `@@PROGRESS` texts were changed to plain words, because they appear in the step list.
- Quit is refused while a driver operation is running.

## Decisions made in Phase 3

- **A `QDialog` that shows one page at a time, not `QWizard`.** The step is
  recomputed from real state on every open and after every action
  (`setup_stage.derive_stage`), so there's no fixed page order or "Back"
  history to keep in sync with the machine. That makes resuming after a
  restart and "jump to the first missing step" the same code path.
- **"Reboot to finish" vs. "it didn't take"** comes from nv-guardian-cli, not
  from Guardian's memory: `setup`, `mok-cleanup`, `kargs --apply` and `fedora-updates` record the
  boot they ran in (`/var/lib/nv-guardian/requests`), and `status --json`
  reports it as `requested_in_boot` next to the current `boot_id`.
- The only things the assistant remembers are `switched_here` (the user saw
  "What will happen", which changes the final screen's wording) and
  `setup_complete` (the final screen was confirmed). After that the assistant
  doesn't open by itself.
- Before any restart from the assistant, autostart is turned on so the
  assistant comes back to show the next step. The final screen's checkbox
  decides whether it stays on.
- The blue-screen guide quotes the exact menu words (“Enroll MOK”,
  “Delete MOK”), because that's what the user must pick. That's the only
  place they appear; the wording test allows them only inside “quotes”.
- The illustrations are drawn mockups generated by `tools/make_mok_screens.py`,
  not screenshots.
- The "What will happen" and install screens name the driver in use now (RPM
  Fusion, another NVIDIA driver or nouveau) and point to **Uninstall NV
  Guardian** for going back.
- `adopt` and `adopt-no-timer` were added to the helper's allowlist. The daily-check
  checkbox picks between them, so the helper still takes exactly one argument.

## Decisions made for the one-window layout (before Phase 4)

- `MainWindow` owns a `QStackedWidget`; each page is a plain widget wrapped
  by `page_column` (scrollable, max ~680 px wide, top-aligned, stretch below),
  so nothing is stretched to fill the height.
- The sidebar only *asks* for a page (`page_requested`); the controller fills
  it with fresh data, then shows it. Tray, popup and buttons use the same path.
- The snooze choice moved into the Driver update page, and "Show these steps
  on my phone" became an inline panel on the Setup page ("Back to the
  pictures"), so no separate window is needed for either.
- Closing the window hides it (the app keeps running in the tray); its size
  and position are saved in the settings file (`window_geometry`).
- Icon files are named `nv-guardian-<size>.png` and `nv-guardian-source.png`
  (renamed with `git mv`, history follows them).
- Approved, not built yet: the helper's `self-update` action
  will be the one exception to "exactly one argument". It will accept only a
  path inside Guardian's own private download directory, and validate it.


## Decisions made in Phase 4A

- **Settings apply at once.** Checkboxes and the snooze list save on the
  user's own change (`clicked`/`activated`, so refilling the page never
  saves). Save errors appear at the top of the page.
- **Daily check = `nv-guardian-cli timer on|off`** through two new helper
  actions (`timer-on`, `timer-off`): fixed argv, one argument, like the rest.
  The checkbox is never set by us; it follows `status --json`
  (`check_timer`). If the daily check isn't installed, the box is disabled
  and says so.
- **Restore** runs `nv-guardian-cli restore --password-stdin --yes --progress` (the akmods key used to be queued with an interactive
  `mokutil` prompt, which can't work under pkexec). The page asks for the
  one-time password every time, because whether the key must be queued is
  only known inside the run; the blue-screen steps are shown only when the
  output says the key was queued. Shown only while the Universal Blue driver
  is installed or managed. Settings and the uninstall use the same helper action,
  the same preview (`ui/preview_card.py`) and the same words for a failure
  (`restore_failed_text` in `uninstall.py`).
- **fortnite-on-linux cleanup** = `nv-guardian-cli remove-fortnite-on-linux
  --yes` (helper action `remove-old-tool`). It refuses unless nv-guardian-cli
  manages the driver, the old override is gone and the old timer is off;
  each of the three files (script, `.service`, `.timer`) must be recognisably
  the old tool's; it's all or nothing (files put back with owner and mode if
  `daemon-reload` fails). The override backup and `/var/lib/fortnite-on-linux`
  stay. Offered after a successful adopt from fortnite-on-linux, and in
  Settings while it's still installed.
- **Tray-only starts** depend only on `setup_complete` in the settings, so a
  confirmed install never pops the window up at login, even if something
  later needs attention (the tray icon and popups say so instead).
- **Colours:** NV Guardian has its own dark look, in the banner's colours, whatever
  the desktop uses (`nv_guardian/ui/theme.py`: Qt's Fusion style, a complete palette
  and a small stylesheet). **Use my system colors** in Settings switches to the
  desktop's style and colours at once; only dimmed text and links are adjusted there,
  if they're too faint. `tests/test_theme.py` checks WCAG AA contrast (4.5:1) for the
  palette, the stylesheet and the pages as drawn. KWin draws the title bar and border in
  the same colours, from `assets/theme/NVGuardian.colors`: the app names it in its
  `KDE_COLOR_SCHEME_PATH` property, as KColorSchemeManager does. Breeze and Oxygen honour
  that; Oxygen's glow around the active window keeps the system's accent colour, and other
  window decorations may ignore the file. Plasma draws the tray menu and the
  notifications, so they always have the desktop's colours. The tray badges, the drawn
  blue-screen pictures and the QR code are the same in both looks.
- **Check names:** "Kernel lockdown", "Kernel replacement blocked" and "Linux
  security features" became "Core system protected from tampering", "Running
  system can't be swapped out" and "Security monitoring for anti-cheat"; the
  technical names (kernel lockdown, kexec_load_disabled, BPF LSM, …) are in
  the details, with the check id.

## Decisions made in Phase 4B part 1

- **Flatpak sync lives in nv-guardian-cli** (`flatpak-sync`, ported from the
  MIT-licensed nvidia-flatpak-sync). `update` prepares it; a oneshot
  `nv-guardian-flatpak.service` finishes it after the reboot, for the
  driver that actually loaded. Only `GL`/`GL32` runtimes whose id matches
  `org.freedesktop.Platform.GL(32).nvidia-<version>` are touched, never
  `VAAPI.nvidia` or anything else; an old one is removed only once the new
  one of the same kind is installed.
- **Package protection:** while the Universal Blue driver is installed,
  `/etc/dnf/protected.d/nv-guardian.conf` makes dnf (and Discover) refuse to
  remove `nv-guardian`. `restore` deletes it as its very last step, so the
  uninstall can only remove the package after the driver is back.
- **Uninstall order:** driver (`restore` / `restore-nouveau`) → key
  (`remove-key`, optional) → `purge` (or `purge-put-back`) → the user's files
  (in the app: settings, autostart, logs, cache) → `remove-packages` (in the
  helper: `dnf remove nv-guardian`, then `rpm -q` to check it's really gone;
  skipped when it isn't installed as an RPM). The one-time password is
  asked once and kept in memory only until the last step that needs it.
  "Restart to finish" asks logind directly (`systemctl reboot`), because the
  helper may be gone by then.
- **Links:** `nv_guardian/links.py` holds `GITHUB_ACCOUNT`
  (`CrowOfTheNorth`) and `REPO_NAME` (`nv-guardian`); every URL is built from
  them. A test makes sure no other module contains a github.com address of ours.
- **Support** appears only on the About page and as one small link at the
  bottom of Settings; never in popups, the tray, setup or the uninstall.

## Decisions made in Phase 4B part 2a

- **Names:** everything installed is `nv-guardian` since release 7 (see "Names and
  SELinux"). The Python module stays `nv_guardian`; its files get a plain label.
- **One RPM.** The first test build had nv-guardian-cli as a package of its own;
  it's now built into `nv-guardian`, which obsoletes the old one.
- **Scriptlets** only handle nv-guardian-cli's systemd units, with a preset (timer
  disabled, Flatpak service enabled). Removing the package never touches the
  driver, keys or dnf.conf; on a full erase it only deletes its own
  `protected.d` file (which `restore` normally removed already) and warns if
  it still manages the driver.
- **The uninstall password** is asked for when "remove the key" is ticked, and
  when going back to RPM Fusion, whose own key may have to be trusted on the
  blue screen. Otherwise the fields are hidden.
- **Without an NVIDIA card** the uninstall suggests nouveau, and the summary
  leaves out drivers and Flatpak runtimes that aren't installed.
- **Installs that stop before changing anything** (nv-guardian-cli's exit codes
  40–42) get a plain sentence, with the raw output only under "Show details".
  After "isn't available right now", NV Guardian turns on its autostart (during
  setup), looks again every 3 hours with `can-install` (no password) and sends
  one notification when the driver can be installed.
- **A way back:** an update needs a verified copy of the current driver. Without one the
  Driver update page asks first, and **Not now** is the default. After a power cut the old
  driver is put back at the next start, and Home says so once; if that didn't work, Home
  and the tray offer the repair.
- **Can't verify:** if an update check can't confirm that the driver image is
  genuine (Universal Blue may have changed its key), the tray and the Driver
  update page say so and that NV Guardian may need an update. No popup; the
  reason is under "Show details". Nothing is offered until a check succeeds.
- **negativo17's key:** dnf imports it to check one package. nv-guardian-cli removes
  it again after each install or update, and on uninstall, but only if it
  wasn't there before. Its repo cache goes too.
- **No cosign dependency:** Fedora 45 doesn't package it. `skopeo` checks the
  same signature against Universal Blue's key and is required by the RPM.
- **TEST_NO_GPU=1** (in `/etc/nv-guardian.conf`) lets setup run in a VM:
  nv-guardian-cli warns instead of stopping, reports `test_no_gpu` in
  `status --json`, and NV Guardian shows a red **TEST MODE** tag in the
  sidebar for as long as it is on. The driver can't load without a card, so
  setup accepts that there and goes on to its last screen. Home, the tray and
  Game compatibility say that it's a test computer and that the driver isn't
  running, never "ready".
- **Restart or problem?** Setup asks for a restart only while nv-guardian-cli
  reports one as pending. If the driver still isn't running afterwards, it
  shows what may be wrong instead of asking again.

## An update without the app (1.1.0)

- **Root never depends on the app once it changes something.** Until step 6, `update` stops
  when its output can't be written, and nothing has changed. From then on the output goes through
  `tee -p`, which drops a reader that's gone, and into `/var/lib/nv-guardian/update.log`
  (`keep_output`). Copy diagnostics includes that log if this app didn't see the update itself.
- **`last-run`** in the state folder says how the update ended (`last_run` in `status --json`).
  The app saves `update_started` in its settings before an update and clears it when it sees the
  end. If it's still there at the next start and the status has a run that began later, Home and a
  notification say how that one ended. A `recovery` that hasn't been read comes first.
- **Closing the window** (`ui/tray_watch.py`): with a tray it only hides. Without one, it's refused
  while an action runs. The tray is looked for every 2 seconds for 2 minutes after the start; until
  then the app also stays if its window is closed. On Plasma, Qt notices a tray that comes late.
  With Qt's generic and GNOME themes, an icon object made before the tray never shows up; a new
  one does (tried with PySide6 6.11.2).

## The same driver version for a new kernel (1.1.1)

- **A package's version doesn't say which kernel it's for.** Universal Blue's `kmod-nvidia` is, for
  example, `3:620.85.02-2.fc45` for 7.3.7 and for 7.3.8; only the file's name differs. dnf's `install`
  skips it as "already installed". `installed_build` compares the header checksums, and
  `dnf_install_driver` reinstalls another build of an installed version.
- `verify_local_packages` stops before any change if dnf's plan leaves out a package that isn't installed yet.

## GPU temperature (1.1.0)

- **Reading:** `libnvidia-ml.so.1` through ctypes, started once and closed on exit; one-shot `nvidia-smi`
  runs only if that fails. Nothing is read unless the setting is on or the page is open, and nothing is
  asked at all while the `nvidia` module isn't loaded, because both would try to load it.
- **Thresholds:** yellow, red and too hot are 13, 5 and 2 degrees below the card's highest operating
  temperature. First choice is what the card says is left until then (`nvmlDeviceGetMarginTemperature`,
  nvidia-smi's "T.Limit"); then `nvmlDeviceGetTemperatureThreshold` (highest operating, or slowdown); then
  fixed 75/85/90. An RTX 5080 has the first two, and both say 88: 75/83/86. The user's own temperatures
  come before all of these; in the settings, 0 means "the card's".
  Choosing another card forgets changed ones. Colors go back 2 degrees below their threshold.
- **Laptops:** a suspended card (`runtime_status`) is never touched. An awake one needs more: in driver
  620.85.02 every call takes a power reference (`rmapiPrologue`, `_rmapiRefGpuAccessNeeded` in
  `src/nvidia/src/kernel/rmapi/rmapi.c`), and the card powers down only after two checks 5 seconds apart
  without one (`timerCallbackForIdlePreConditions`, `GC6_PRECONDITION_CHECK_TIME` in `dynamic-power.c`).
  Polling every 5 seconds would keep it on forever. So if a card can power down, has no load and isn't
  warm, it's left alone for 20 seconds after each read. With coarse-grained power management an open NVML
  is enough to keep it on, so NVML is closed for that time. The references are taken on all cards at
  once, so on a PC with two, reading one can keep the other awake. Not tried on a real laptop.
- **Sound:** `pw-play` with `state.restore-props=false`. Without it, WirePlumber applies what it remembers
  for notifications (muted, for some users) and saves our volume for all of them. Cut off after 5 seconds.
- **Test alert:** the simulated temperature is only in memory and takes the reading's place; the card
  isn't read meanwhile. It has its own alarm, so it doesn't use up a real one. `MainWindow.page_shown` and
  `closed` end it, minimizing doesn't.
- **Icon:** a new one is made only if the number, color, blink half or status dot changed.
