# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

# The test suite runs offscreen (no display needed); --without tests skips it.
%bcond tests 1

# nv_guardian.__version__ is 0.2.0.dev0; RPM spells a pre-release ~dev0.
%global pyversion 0.2.0.dev0
# Never a name starting with "nvidia" in /usr/bin: SELinux would run it as the X server.
%global app_id nv-guardian
%global metainfo_id io.github.CrowOfTheNorth.NVGuardian

Name:           nv-guardian
Version:        0.2.0~dev0
Release:        17%{?dist}
Summary:        Keep the signed NVIDIA driver up to date for anti-cheat games
License:        GPL-3.0-or-later
URL:            https://github.com/CrowOfTheNorth/nv-guardian
Vendor:         CrowOfTheNorth
Packager:       CrowOfTheNorth <https://github.com/CrowOfTheNorth>
Source0:        %{name}-%{pyversion}.tar.gz
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  desktop-file-utils
BuildRequires:  appstream
BuildRequires:  make
BuildRequires:  systemd-rpm-macros
# tools/check_labels.sh: the SELinux label every installed file will get.
BuildRequires:  libselinux-utils
BuildRequires:  selinux-policy-targeted
%if %{with tests}
BuildRequires:  python3-pytest
BuildRequires:  python3-pyside6
BuildRequires:  python3-qrcode
BuildRequires:  qt6-qtsvg
# nv-guardian-cli's tests: the only real programs they use (REAL_TOOLS in
# its tests/run.sh), plus dnf5.
BuildRequires:  bash
BuildRequires:  coreutils
BuildRequires:  diffutils
BuildRequires:  dnf5
BuildRequires:  findutils
BuildRequires:  gawk
BuildRequires:  grep
BuildRequires:  jq
BuildRequires:  openssl
BuildRequires:  sed
BuildRequires:  util-linux-core
%endif

# ---- the app ----
Requires:       python3-pyside6
Requires:       python3-qrcode
# SVG pictures of the blue key screen.
Requires:       qt6-qtsvg
# pkexec and the password prompt for the root helper.
Requires:       polkit
# notify-send: popups with buttons, and every other notification.
Requires:       libnotify
Requires:       hicolor-icon-theme
# ---- nv-guardian-cli (the backend, built in) ----
Requires:       bash
Requires:       coreutils
Requires:       util-linux-core
Requires:       grep
Requires:       sed
Requires:       gawk
Requires:       findutils
Requires:       diffutils
Requires:       rpm
Requires:       cpio
Requires:       dnf5
Requires:       grubby
Requires:       mokutil
Requires:       kmod
Requires:       dracut
Requires:       curl
Requires:       openssl
# lspci: which graphics card this is (the app uses it too).
Requires:       pciutils
# Downloads the driver image and checks Universal Blue's signature on it
# (Fedora doesn't package cosign; skopeo verifies the same signatures).
Requires:       skopeo
Requires:       tar
Requires:       gzip
Requires:       zstd
# Fedora's release key, to check the kernel packages.
Requires:       fedora-gpg-keys
Requires:       sudo
Requires:       systemd
%{?systemd_requires}

%description
NV Guardian sets up and updates the NVIDIA driver built and signed by
Universal Blue, so Secure Boot stays on and anti-cheat games such as Fortnite
can start on Fedora KDE. It sits in the system tray, checks for new drivers,
asks before installing anything and walks you through setup. It includes
nv-guardian-cli, the command-line tool that does the work. Installing this
package changes nothing on its own; the driver switch only happens in setup.

Open NV Guardian from your app menu. To remove it completely and put another
driver back, use "Uninstall NV Guardian" in the app menu. While the signed
driver is installed, dnf and Discover refuse to remove this package.

%prep
%autosetup -n %{name}-%{pyversion}

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files nv_guardian

# nv-guardian-cli: the script, the daily check timer, the Flatpak oneshot.
%make_install -C backend PREFIX=%{_prefix} SBINDIR=%{_sbindir} UNITDIR=%{_unitdir}
install -Dpm0644 backend/packaging/80-nv-guardian.preset \
  %{buildroot}%{_presetdir}/80-nv-guardian.preset
cp -p backend/README.md README.nv-guardian-cli.md

# The root helpers and their polkit policy (the policy names these exact paths).
install -Dpm0755 helper/nv-guardian-helper %{buildroot}%{_libexecdir}/%{app_id}/helper
install -Dpm0755 helper/nv-guardian-check-helper %{buildroot}%{_libexecdir}/%{app_id}/check-helper
install -Dpm0644 helper/io.github.crowofthenorth.nvguardian.policy \
  %{buildroot}%{_datadir}/polkit-1/actions/io.github.crowofthenorth.nvguardian.policy

# App menu entries: "NV Guardian" and "Uninstall NV Guardian". Discover's
# Launch button opens the first .desktop file in the package, so the
# uninstall entry's name must sort after the app's.
desktop-file-install --dir=%{buildroot}%{_datadir}/applications data/%{app_id}.desktop
desktop-file-install --dir=%{buildroot}%{_datadir}/applications data/uninstall-%{app_id}.desktop
install -Dpm0644 data/%{metainfo_id}.metainfo.xml \
  %{buildroot}%{_metainfodir}/%{metainfo_id}.metainfo.xml

# The icon in the hicolor theme, named after the app id.
for size in 16 22 24 32 48 64 128 256 512; do
  install -Dpm0644 nv_guardian/assets/nv-guardian-${size}.png \
    %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/%{app_id}.png
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.desktop
desktop-file-validate %{buildroot}%{_datadir}/applications/uninstall-%{app_id}.desktop
appstreamcli validate --no-net %{buildroot}%{_metainfodir}/%{metainfo_id}.metainfo.xml
%pyproject_check_import
# Every installed file must get a plain SELinux label.
bash tools/check_labels.sh %{buildroot}
%if %{with tests}
export QT_QPA_PLATFORM=offscreen
%pytest -q tests
make -C backend test
%endif

# The scriptlets only handle systemd units. Installing or removing the package
# never touches the driver, the keys or the dnf.conf hold; that's setup's and
# the guided uninstall's job. The autostart entry is written per user by the
# app itself (Settings / setup).
%post
%systemd_post nv-guardian-check.timer nv-guardian-flatpak.service nv-guardian-recover.service

%preun
# Only reached by a forced removal: dnf refuses while protected.d names us.
if [ "$1" -eq 0 ] && [ -e /var/lib/nv-guardian/state ]; then
  cat >&2 <<'MSG' || :
NV Guardian is being removed while it still manages your NVIDIA driver.
The hold on kernel and driver updates in /etc/dnf/dnf.conf stays in place,
so a kernel update can't arrive without a matching signed driver.
To finish properly, install NV Guardian again and use "Uninstall NV Guardian".
MSG
fi
%systemd_preun nv-guardian-check.timer nv-guardian-check.service nv-guardian-flatpak.service nv-guardian-recover.service

%postun
%systemd_postun nv-guardian-check.timer nv-guardian-flatpak.service nv-guardian-recover.service
# The protection only names this package; once it's gone, so is its reason.
if [ "$1" -eq 0 ]; then
  rm -f /etc/dnf/protected.d/nv-guardian.conf || :
fi

%files -f %{pyproject_files}
%license LICENSE
%doc README.md README.nv-guardian-cli.md
%{_bindir}/%{app_id}
%{_libexecdir}/%{app_id}/
%{_datadir}/polkit-1/actions/io.github.crowofthenorth.nvguardian.policy
%{_datadir}/applications/%{app_id}.desktop
%{_datadir}/applications/uninstall-%{app_id}.desktop
%{_metainfodir}/%{metainfo_id}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{app_id}.png
%{_sbindir}/nv-guardian-cli
%{_unitdir}/nv-guardian-check.service
%{_unitdir}/nv-guardian-check.timer
%{_unitdir}/nv-guardian-flatpak.service
%{_unitdir}/nv-guardian-recover.service
%{_presetdir}/80-nv-guardian.preset

%changelog
* Mon Dec 07 2026 CrowOfTheNorth - 0.2.0~dev0-17
- The progress bar moves while Fedora's updates are being installed.
- The page for Fedora's updates no longer has a button for Discover.
- The system check also recognizes very old NVIDIA cards, and says plainly that
  they aren't supported.
- The help for the MOK Manager timeout is easier to read, and says when it applies.
- Requires diffutils, which nv-guardian-cli uses.

* Mon Dec 07 2026 CrowOfTheNorth - 0.2.0~dev0-16
- Setup can install the Fedora updates that the driver needs, shows how many there
  are and their size, and then asks for the restart.
- The restart page for the security key can give the blue screen more time, from 10
  to 30 seconds.
- Uninstall keeps boot arguments that you added yourself, unless they turn off
  Fedora's basic graphics driver.
- The details follow new output. The page about older tools first lists what will
  be removed.
- No more "already installed" messages right after installing a Flatpak runtime.

* Mon Dec 07 2026 CrowOfTheNorth - 0.2.0~dev0-15
- Setup goes on to "Restart to finish" after the startup settings and the driver
  install, also on computers with a strict umask, and always opens again.
- Flatpak graphics runtimes are installed for the apps that need them, also if
  there were none before.
- A fresh setup always ends with the daily check and the start at sign-in turned
  on, and with a first update check.
- Takes over from fortnite-on-linux more carefully: its timer goes off at once,
  and an update that it's installing is finished first.
- Home says when the NVIDIA driver isn't installed. Game compatibility shows when
  it checked. Going back to RPM Fusion is offered only if its driver was replaced.

* Mon Dec 07 2026 CrowOfTheNorth - 0.2.0~dev0-14
- Uninstall always starts at the choice of driver, selects only what it
  recommends, and greys out RPM Fusion's driver while its source is turned off.
- After a restart that Setup asked for, the window opens again.
- Home has a button for the setup problems it lists.
- "Repair now" in the notification starts the repair. Clearer texts for an update
  that was interrupted.

* Mon Dec 07 2026 CrowOfTheNorth - 0.2.0~dev0-13
- An update that was cut off is always noticed, also if the recovery at startup
  failed or was cut off too. The app then offers the repair.
- Fedora's basic graphics driver may also start if only a part of the NVIDIA
  driver is left.
- No more request to restart when the previous driver already runs.
- Notifications have their buttons again, and none pops up for an update that's
  already on the screen.
- An update no longer stops now and then at "Checking the download".

* Mon Dec 07 2026 CrowOfTheNorth - 0.2.0~dev0-12
- One project, one name: the backend is now nv-guardian-cli, and its files,
  services and settings are called nv-guardian too.
- A dark look, title bar included. Settings can switch to the system's colors.
- If a failed update can't put the NVIDIA driver back, Fedora's basic graphics
  driver may start until the next update. The app says so.
- A repair has its own titles and steps, and a damaged copy of the previous
  driver is downloaded again.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-11
- A driver update that fails puts the previous driver back, from a verified copy.
  After a power cut that happens at the next start (signed-nvidia-recover.service).
- Without such a copy, the update stops and asks first.
- Too little disk space stops an install or update before the first download.
- Removing the old security key is refused while something still needs it.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-10
- Going back to RPM Fusion's driver works: checked first, built first, then
  switched in one transaction. The signed driver and the hold stay until then.
- Settings shows what else would be removed, like the uninstall.
- Going back to nouveau releases the hold last, after checking the result.
- Installing over RPM Fusion's driver no longer fails when both have a module
  for the same kernel.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-9
- Uninstall: before anything changes, the summary lists the other programs that
  would be removed because they need the NVIDIA driver.
- Test mode without an NVIDIA card: Home says that it's a test computer and that
  the driver isn't running, instead of "ready" and "up to date".
- "NV Guardian is in your system tray" only appears once the window is closed.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-8
- Setup no longer asks for another restart when the driver isn't running after
  one; it says that the driver didn't start, with likely causes.
- Test mode without an NVIDIA card: setup continues to the last step.
- The Flatpak request left by a driver install is cleared after the restart when
  there are no NVIDIA runtimes, and waits for a running update check.
- "Install Fedora's updates first" isn't shown as a failure and can open Discover.
- Setup says "installed", not "updated", and only notifies if its window isn't
  open. The "Removing the old driver" step is marked as skipped if there's none.
- Uninstall: no false warning that nouveau is still blacklisted. A real one names
  the file and its package, and the rebuilt startup images are checked too.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-7
- The command is now nv-guardian, and all installed files use that name.
  SELinux ran /usr/bin/nvidia-guardian as the X server, so no package script
  could run and installing the driver failed. Settings and autostart move along.
- The app and its root helpers refuse to run in an unexpected SELinux context,
  and the build checks the label of every file.
- A failed first install is undone: packages, startup files, kernel arguments
  and module settings go back to how they were.
- Ask for Fedora's updates first instead of updating system packages along with
  the driver, and leave out recommended packages.
- Kernel downloads are retried and resumed, and finished ones are kept.
- Failed package scripts count as a failed install.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-6
- Remove negativo17's signing key (only if it wasn't there before) and our repo
  cache after each install or update, and on uninstall.
- Say so when an update check can't confirm that new drivers are genuine.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-5
- Show "Checking for updates…" while a check runs.
- Installing or updating waits for a running check instead of failing.
- AppStream: name the package, so Discover shows the installed app properly.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-4
- "Check for updates" no longer asks for a password (a separate helper that can
  only check). Everything that changes the driver still does.
- Checks that overlap wait for each other.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-3
- Get the driver's exact kernel from Fedora's updates archive or Koji when the
  repos no longer have it; only packages signed by Fedora are used.
- Refuse driver images without Universal Blue's signature.
- Check everything before changing anything, and hold updates only once the
  driver is installed.
- Setup: the system check waits for Continue.

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-2
- One package: signed-nvidia is built in, and dnf protects nv-guardian while
  the Universal Blue driver is installed.
- Fixes from the first virtual machine test (uninstall, security key, setup).

* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-1
- First RPM: the app, the root helper and polkit policy, both app menu
  entries, icons and AppStream metadata.
