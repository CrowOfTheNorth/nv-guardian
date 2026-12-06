# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

# The test suite runs offscreen (no display needed); --without tests skips it.
%bcond tests 1

# nvidia_guardian.__version__ is 0.2.0.dev0; RPM spells a pre-release ~dev0.
%global pyversion 0.2.0.dev0
%global app_id nvidia-guardian
%global metainfo_id io.github.CrowOfTheNorth.NVGuardian

Name:           nv-guardian
Version:        0.2.0~dev0
Release:        1%{?dist}
Summary:        Keep the signed NVIDIA driver up to date for anti-cheat games
License:        GPL-3.0-or-later
URL:            https://github.com/CrowOfTheNorth/nv-guardian
Source0:        %{name}-%{pyversion}.tar.gz
BuildArch:      noarch

BuildRequires:  python3-devel
BuildRequires:  desktop-file-utils
BuildRequires:  appstream
%if %{with tests}
BuildRequires:  python3-pytest
BuildRequires:  python3-pyside6
BuildRequires:  python3-qrcode
BuildRequires:  qt6-qtsvg
%endif

# The backend does every privileged step; the app is only its front end.
Requires:       signed-nvidia >= 0.4.0
Requires:       python3-pyside6
Requires:       python3-qrcode
# SVG pictures of the blue key screen.
Requires:       qt6-qtsvg
# pkexec and the password prompt for the root helper.
Requires:       polkit
# notify-send: popups with buttons, and every other notification.
Requires:       libnotify
# lspci: which graphics card this is.
Requires:       pciutils
# rpm -q: which NV Guardian packages are installed (uninstall).
Requires:       rpm
# systemctl reboot after uninstalling.
Requires:       systemd
Requires:       hicolor-icon-theme

%description
NV Guardian sets up and updates the NVIDIA driver built and signed by
Universal Blue, so Secure Boot stays on and anti-cheat games such as Fortnite
can start on Fedora KDE. It sits in the system tray, checks for new drivers,
asks before installing anything and walks you through setup.

Open NV Guardian from your app menu. To remove it completely and put another
driver back, use "Uninstall NV Guardian" in the app menu.

%prep
%autosetup -n %{name}-%{pyversion}

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files nvidia_guardian

# Root helper and its polkit policy (the policy names this exact path).
install -Dpm0755 helper/nvidia-guardian-helper %{buildroot}%{_libexecdir}/%{app_id}/helper
install -Dpm0644 helper/org.katahdin.nvidia-guardian.policy \
  %{buildroot}%{_datadir}/polkit-1/actions/org.katahdin.nvidia-guardian.policy

# App menu entries: "NV Guardian" and "Uninstall NV Guardian".
desktop-file-install --dir=%{buildroot}%{_datadir}/applications data/%{app_id}.desktop
desktop-file-install --dir=%{buildroot}%{_datadir}/applications data/%{app_id}-uninstall.desktop
install -Dpm0644 data/%{metainfo_id}.metainfo.xml \
  %{buildroot}%{_metainfodir}/%{metainfo_id}.metainfo.xml

# The icon in the hicolor theme, named after the app id.
for size in 16 22 24 32 48 64 128 256 512; do
  install -Dpm0644 nvidia_guardian/assets/nv-guardian-${size}.png \
    %{buildroot}%{_datadir}/icons/hicolor/${size}x${size}/apps/%{app_id}.png
done

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}.desktop
desktop-file-validate %{buildroot}%{_datadir}/applications/%{app_id}-uninstall.desktop
appstreamcli validate --no-net %{buildroot}%{_metainfodir}/%{metainfo_id}.metainfo.xml
%pyproject_check_import
%if %{with tests}
export QT_QPA_PLATFORM=offscreen
%pytest -q
%endif

# No scriptlets: installing or removing NV Guardian never touches the driver,
# the keys or the update hold (signed-nvidia keeps those). The autostart
# entry is written per user by the app itself (Settings / setup).

%files -f %{pyproject_files}
%license LICENSE
%doc README.md
%{_bindir}/%{app_id}
%{_libexecdir}/%{app_id}/
%{_datadir}/polkit-1/actions/org.katahdin.nvidia-guardian.policy
%{_datadir}/applications/%{app_id}.desktop
%{_datadir}/applications/%{app_id}-uninstall.desktop
%{_metainfodir}/%{metainfo_id}.metainfo.xml
%{_datadir}/icons/hicolor/*/apps/%{app_id}.png

%changelog
* Sun Dec 06 2026 CrowOfTheNorth - 0.2.0~dev0-1
- First RPM: the app, the root helper and polkit policy, both app menu
  entries, icons and AppStream metadata.
