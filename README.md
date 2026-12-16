# NV Guardian

![NV Guardian: anti-cheat-ready NVIDIA drivers for Fedora KDE](docs/img/nv-guardian-banner.png)

NV Guardian is a tray app for Fedora KDE. It installs an NVIDIA driver that anti-cheat games
such as Fortnite accept, and keeps it up to date, with Secure Boot on.

**Version 1.1.2**

## What it does

Easy Anti-Cheat on Linux only accepts NVIDIA drivers signed with a key it knows. The usual
Fedora setup signs the driver with a key made on your own PC, so those games refuse to start.
[Universal Blue](https://universal-blue.org/) publishes a driver signed with a key that is
accepted. NV Guardian brings that driver to regular Fedora:

- **Guided setup:** checks your PC, then takes you through every step, including the blue
  security screen at startup. It takes 2–3 restarts and about 15 minutes, or longer if Fedora
  needs updates first. It installs the driver together with the exact Fedora kernel it was
  built for, unless you already have that kernel.
- **Driver updates:** checks for new drivers and tells you. Nothing is installed until you
  click **Update now**.
- **A way back:** it keeps a copy of your current driver during an update, so it can put it back
  if the update fails or the power goes out.
- **Game compatibility check:** shows in plain words what's ready for anti-cheat and what isn't.
- **Flatpak games:** keeps the graphics files that Flatpak apps such as Steam or Heroic use
  matched to your driver.
- **GPU temperature (optional):** shows your graphics card's temperature on the tray icon, and
  can blink or play a sound when the card gets too hot. Turn it on under **Settings** → **GPU
  temperature**.
- **Guided uninstall:** puts RPM Fusion's NVIDIA driver or Fedora's basic Nouveau driver back.

![The Home page](docs/img/screenshot-home.png)

![The Game compatibility page](docs/img/screenshot-game-compatibility.png)

![The Settings page, with the GPU temperature section](docs/img/screenshot-settings.png)

## What you need

- **Graphics card:** GeForce GTX 16 series, RTX 20 series or newer. Older cards aren't supported.
- **System:** Fedora 45 KDE on a 64-bit Intel or AMD PC. Not for Atomic editions such as Kinoite.
  **Fedora 44 users:** upgrade to Fedora 45 first.
- **BIOS/UEFI settings:** Secure Boot, TPM 2.0 and IOMMU turned on. Setup checks them and tells
  you what to change.

## Install

**1. Install all Fedora updates and restart.** Open a terminal and run:

```bash
sudo dnf upgrade --refresh
sudo systemctl reboot
```

Don't skip this step. If Fedora isn't up to date, installing NV Guardian updates only part of the
desktop, and you may be left with a black screen after the next restart.

**2. Install NV Guardian:**

```bash
sudo dnf copr enable thecrow/nv-guardian
sudo dnf install nv-guardian
```

**3. Open NV Guardian** from your app menu and follow the setup. Installing the package
doesn't change your driver; that only happens in setup, after you agree.

New versions of NV Guardian arrive with your normal Fedora updates.

![The Setup page](docs/img/screenshot-setup.png)

## Updating the driver

When a new driver is ready, a popup offers **Update now**, **Remind me** and **Skip this
version**. The driver and Fedora's kernel have to match, so NV Guardian updates them together
and holds both back from normal Fedora updates. New kernels therefore arrive a little later,
once Universal Blue has built a driver for them.

Fedora often moves to a newer kernel before Universal Blue has built a driver for it, and the
older kernel then disappears from Fedora's normal download servers. NV Guardian can still get
the exact kernel the driver needs: it looks in Fedora's repos first, then in Fedora's archive of
past updates, then in Koji, Fedora's build system. It checks every kernel package against
Fedora's signing key before installing it, so the kernel is Fedora's own, not a third-party
build. If none of them has that kernel, nothing is changed.

![The Driver update page](docs/img/screenshot-driver-update.png)

## Uninstall

Open **Uninstall NV Guardian** from your app menu. It puts another driver back first and then
removes the app. While the signed driver is installed, `dnf remove` and Discover refuse to
remove NV Guardian, so you don't end up without a working driver.

## Good to know

- **This is a new project.** It has been tested on one real PC and in virtual machines. Back up
  anything important first, and please
  [report problems](https://github.com/CrowOfTheNorth/nv-guardian/issues). **Copy diagnostics**
  in Settings collects the details; read them through before you post them.
- **One extra kernel after the first install.** It may stay until the next driver update, which
  removes it. Until then, dnf may warn "Exceeded installonly_limit". That's harmless.
- **Coming from deandark's FortniteOnLinux?** Setup takes over from it and keeps your driver and
  key. This is built in, but not yet tested end to end.
- **Not affiliated with NVIDIA or Universal Blue.** NV Guardian is an independent community
  project, and neither of them supports it.

## Support the project

NV Guardian is free. If it helps you, you can support its development on
[GitHub Sponsors](https://github.com/sponsors/CrowOfTheNorth).

NV Guardian relies on Universal Blue's signed drivers. Consider
[supporting them](https://universal-blue.org/) too.

![The About page, with the support links and credits](docs/img/screenshot-about.png)

## Credits

- [Universal Blue](https://universal-blue.org/): builds and signs the NVIDIA driver
- [negativo17](https://negativo17.org/): NVIDIA driver packaging (nvidia-driver-selinux)
- AmilieFOSS and deandark ([FortniteOnLinux](https://deandark.me/FortniteOnLinux/)): the first
  scripts that used Universal Blue's signed driver on Fedora
- [nvidia-flatpak-sync](https://github.com/CrowOfTheNorth/nvidia-flatpak-sync): keeps Flatpak's
  NVIDIA runtimes in step with the driver (MIT)

## For developers

[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) covers the app, the tests and the packaging,
[backend/README.md](backend/README.md) the command-line tool `nv-guardian-cli`.

## License

GPL-3.0-or-later; see [LICENSE](LICENSE). Copyright (C) 2026 CrowOfTheNorth. The Flatpak part is
based on nvidia-flatpak-sync, which is MIT-licensed.
