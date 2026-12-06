# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

PREFIX ?= /usr/local
SBINDIR ?= $(PREFIX)/sbin
UNITDIR ?= /etc/systemd/system

VERSION := $(shell sed -n 's/^readonly PROG_VERSION="\(.*\)"/\1/p' signed-nvidia)
SPEC_VERSION := $(shell sed -n 's/^Version: *//p' signed-nvidia.spec)
MOCK_ROOT ?= fedora-45-x86_64
DIST ?= $(CURDIR)/dist
TARBALL := $(DIST)/signed-nvidia-$(VERSION).tar.gz
TARBALL_REF ?= HEAD

# The units name the installed script: /usr/local/sbin for "make install",
# the RPM's %{_sbindir} (/usr/bin on Fedora 45) for the package.
UNIT_SED := sed 's|/usr/local/sbin/signed-nvidia|$(SBINDIR)/signed-nvidia|'

.PHONY: install install-auto-update uninstall lint test tarball srpm rpm rpm-local clean

# Installs the tool and the daily *check* timer (never installs drivers).
# Enable the timer with: sudo signed-nvidia timer on
install:
	install -Dm0755 signed-nvidia $(DESTDIR)$(SBINDIR)/signed-nvidia
	install -d $(DESTDIR)$(UNITDIR)
	$(UNIT_SED) systemd/signed-nvidia-check.service > $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service
	install -m0644 systemd/signed-nvidia-check.timer $(DESTDIR)$(UNITDIR)/signed-nvidia-check.timer
	$(UNIT_SED) systemd/signed-nvidia-flatpak.service > $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service
	chmod 0644 $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; systemctl enable signed-nvidia-flatpak.service; fi
	@echo "Installed. Next: signed-nvidia check"

# Optional: unattended installs. Not installed by default.
install-auto-update:
	install -d $(DESTDIR)$(UNITDIR)
	$(UNIT_SED) systemd/signed-nvidia-update.service > $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service
	chmod 0644 $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service
	install -Dm0644 systemd/signed-nvidia-update.timer $(DESTDIR)$(UNITDIR)/signed-nvidia-update.timer
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Installed. Enable with: sudo systemctl enable --now signed-nvidia-update.timer"

uninstall:
	-systemctl disable --now signed-nvidia-check.timer signed-nvidia-update.timer signed-nvidia-flatpak.service
	rm -f $(DESTDIR)$(SBINDIR)/signed-nvidia
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service $(DESTDIR)$(UNITDIR)/signed-nvidia-check.timer
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service $(DESTDIR)$(UNITDIR)/signed-nvidia-update.timer
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Removed the tool. Your driver and the dnf hold are untouched; run 'sudo signed-nvidia restore' first if you want RPM Fusion back."

lint:
	shellcheck signed-nvidia tests/run.sh tests/harness.sh
	bash -n signed-nvidia

# Offline: no root, no network, no system changes.
test:
	bash tests/run.sh

# ---- RPM (Fedora 45, x86_64) -------------------------------------------------
# Built from the last commit (git archive HEAD), never from uncommitted files.
# Needs mock (sudo dnf install mock; sudo usermod -aG mock $$USER; log in again).
tarball:
	@test "$(VERSION)" = "$(SPEC_VERSION)" || { echo "signed-nvidia is $(VERSION) but signed-nvidia.spec says $(SPEC_VERSION)"; exit 1; }
	@git diff --quiet HEAD || echo "warning: uncommitted changes are NOT in the RPM (it builds from HEAD)"
	mkdir -p $(DIST)
	git archive --format=tar.gz --prefix=signed-nvidia-$(VERSION)/ -o $(TARBALL) $(TARBALL_REF)

srpm: tarball
	mock -r $(MOCK_ROOT) --buildsrpm --spec signed-nvidia.spec --sources $(DIST) --resultdir $(DIST)

rpm: srpm
	mock -r $(MOCK_ROOT) --rebuild $(DIST)/signed-nvidia-$(VERSION)-1.*.src.rpm --resultdir $(DIST)
	@ls -1 $(DIST)/*.noarch.rpm

# Quick check without mock (builds with this machine's packages, not a clean
# Fedora 45 root): rpmbuild in $(DIST)/rpmbuild.
rpm-local: tarball
	rpmbuild -ba signed-nvidia.spec --define "_topdir $(DIST)/rpmbuild" \
	  --define "_sourcedir $(DIST)" --define "_rpmdir $(DIST)" \
	  --define "_srcrpmdir $(DIST)" --define "_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm"

clean:
	rm -rf $(DIST)
