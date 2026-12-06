# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

# The offline tests need nothing but bash, jq and openssl; build with
# --without tests to skip them.
%bcond tests 1

Name:           signed-nvidia
Version:        0.4.0
Release:        1%{?dist}
Summary:        Universal Blue-signed NVIDIA driver for Fedora (Secure Boot, anti-cheat games)
License:        GPL-3.0-or-later
URL:            https://github.com/CrowOfTheNorth/signed-nvidia
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

BuildRequires:  make
BuildRequires:  systemd-rpm-macros
%if %{with tests}
# tests/run.sh runs offline on a fake machine; these are the only real
# programs it lets the script use (REAL_TOOLS).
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

Requires:       bash
Requires:       coreutils
Requires:       util-linux-core
Requires:       grep
Requires:       sed
Requires:       gawk
Requires:       findutils
Requires:       rpm
Requires:       cpio
Requires:       dnf5
Requires:       grubby
Requires:       mokutil
Requires:       kmod
Requires:       dracut
Requires:       curl
Requires:       openssl
Requires:       pciutils
Requires:       podman
Requires:       skopeo
Requires:       sudo
Requires:       systemd
%{?systemd_requires}

%description
signed-nvidia runs NVIDIA's open kernel driver as built and signed by
Universal Blue on stock Fedora, so Secure Boot stays on and Easy Anti-Cheat
games (Fortnite and others) can start. It keeps the Fedora kernel matched to
the driver, holds kernel and driver updates until a matching signed driver
exists, keeps the Flatpak NVIDIA graphics runtime in step, and can put the
RPM Fusion or nouveau driver back.

Installing this package changes nothing on its own: the driver switch only
happens when you run setup (normally through NV Guardian).

%prep
%autosetup

%build
# Nothing to build: one shell script and systemd units.

%install
%make_install PREFIX=%{_prefix} SBINDIR=%{_sbindir} UNITDIR=%{_unitdir}
install -Dpm0644 packaging/80-signed-nvidia.preset %{buildroot}%{_presetdir}/80-signed-nvidia.preset

%if %{with tests}
%check
make test
%endif

%post
%systemd_post signed-nvidia-check.timer signed-nvidia-flatpak.service

%preun
if [ "$1" -eq 0 ] && [ -e /var/lib/signed-nvidia/state ]; then
  cat >&2 <<'MSG'
signed-nvidia is being removed while it still manages your NVIDIA driver.
The hold on kernel and driver updates in /etc/dnf/dnf.conf stays in place,
so a kernel update can't arrive without a matching signed driver.
To finish properly, reinstall NV Guardian and use "Uninstall NV Guardian",
or reinstall signed-nvidia and run: sudo signed-nvidia restore
MSG
fi
%systemd_preun signed-nvidia-check.timer signed-nvidia-check.service signed-nvidia-flatpak.service

%postun
%systemd_postun signed-nvidia-check.timer signed-nvidia-flatpak.service
# The protection only names this package; once it's gone, so is the reason
# for it. Never touches the driver, the keys or the dnf.conf hold.
if [ "$1" -eq 0 ]; then
  rm -f /etc/dnf/protected.d/signed-nvidia.conf
fi

%files
%license LICENSE
%doc README.md
%{_sbindir}/signed-nvidia
%{_unitdir}/signed-nvidia-check.service
%{_unitdir}/signed-nvidia-check.timer
%{_unitdir}/signed-nvidia-flatpak.service
%{_presetdir}/80-signed-nvidia.preset

%changelog
* Sun Dec 06 2026 CrowOfTheNorth - 0.4.0-1
- First RPM: the script, the daily check timer and the Flatpak oneshot.
