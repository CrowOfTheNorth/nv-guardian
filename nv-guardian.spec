# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

# The test suite runs offscreen (no display needed); --without tests skips it.
%bcond tests 1

# Never a name starting with "nvidia" in /usr/bin: SELinux would run it as the X server.
%global app_id nv-guardian
%global metainfo_id io.github.CrowOfTheNorth.NVGuardian

Name:           nv-guardian
Version:        1.1.2
Release:        1%{?dist}
Summary:        Keep the signed NVIDIA driver up to date for anti-cheat games
License:        GPL-3.0-or-later
URL:            https://github.com/CrowOfTheNorth/nv-guardian
Vendor:         CrowOfTheNorth
Packager:       CrowOfTheNorth <https://github.com/CrowOfTheNorth>
Source0:        %{name}-%{version}.tar.gz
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
%autosetup -n %{name}-%{version}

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
# 1.0.0 turned this on at install, and a preset only counts then. Now it's only on
# while there's work for it.
if [ "$1" -gt 1 ] && [ ! -e /var/lib/nv-guardian/flatpak-pending ]; then
  systemctl --no-reload disable nv-guardian-flatpak.service >/dev/null 2>&1 || :
fi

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
* Tue Dec 15 2026 CrowOfTheNorth - 1.1.2-1
- Fixed: on many Intel computers, Setup asked for a BIOS setting (IOMMU) that was
  already on, and didn't go on. Fedora leaves it off; Setup now turns it on.

* Tue Dec 08 2026 CrowOfTheNorth - 1.1.1-1
- Fixed: an update to a new kernel with the same driver version failed and was
  undone. dnf took the driver module for the new kernel for the installed one.
- An update stops before any change if dnf would leave out one of its packages.

* Tue Dec 08 2026 CrowOfTheNorth - 1.1.0-1
- New: the GPU temperature on the tray icon (off by default; Settings, GPU
  temperature). White, yellow or red by the card's own limit.
- New: an optional alert when the card is too hot: a blinking number and a sound,
  which can be tried out with a simulated temperature.
- New: "Show GPU temperature" in the tray icon's menu.
- Fixed: a driver update that has begun to install is finished even if NV Guardian
  is closed or killed; its output is kept in /var/lib/nv-guardian/update.log.
- Fixed: the next time NV Guardian opens, it says how that update ended.
- Fixed: without a system tray, the window can't be closed during a driver operation.
- Fixed: the tray icon also appears if the desktop's tray starts after NV Guardian.
- Fixed: nv-guardian-flatpak.service is only on while there is Flatpak work to finish.
- Fixed: the uninstall stops the daily check, which could leave an empty
  /var/lib/nv-guardian behind.
- Fixed: the uninstall preview also works if dnf's files aren't readable for users.

* Mon Dec 07 2026 CrowOfTheNorth - 1.0.0-1
- First public release.
