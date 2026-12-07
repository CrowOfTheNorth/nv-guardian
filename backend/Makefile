# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

PREFIX ?= /usr/local
SBINDIR ?= $(PREFIX)/sbin
UNITDIR ?= /etc/systemd/system

VERSION := $(shell sed -n 's/^readonly PROG_VERSION="\(.*\)"/\1/p' signed-nvidia)
DIST ?= $(CURDIR)/dist
TARBALL := $(DIST)/signed-nvidia-$(VERSION).tar.gz
TARBALL_REF ?= HEAD

# The units name the installed script: /usr/local/sbin for "make install",
# the RPM's %{_sbindir} (/usr/bin on Fedora 45) for the package.
UNIT_SED := sed 's|/usr/local/sbin/signed-nvidia|$(SBINDIR)/signed-nvidia|'

.PHONY: install install-auto-update uninstall lint test tarball version clean

# Installs the tool and the daily *check* timer (never installs drivers).
# Enable the timer with: sudo signed-nvidia timer on
install:
	install -Dm0755 signed-nvidia $(DESTDIR)$(SBINDIR)/signed-nvidia
	install -d $(DESTDIR)$(UNITDIR)
	$(UNIT_SED) systemd/signed-nvidia-check.service > $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service
	install -m0644 systemd/signed-nvidia-check.timer $(DESTDIR)$(UNITDIR)/signed-nvidia-check.timer
	$(UNIT_SED) systemd/signed-nvidia-flatpak.service > $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service
	$(UNIT_SED) systemd/signed-nvidia-recover.service > $(DESTDIR)$(UNITDIR)/signed-nvidia-recover.service
	chmod 0644 $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service $(DESTDIR)$(UNITDIR)/signed-nvidia-recover.service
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
	-systemctl disable --now signed-nvidia-check.timer signed-nvidia-update.timer signed-nvidia-flatpak.service signed-nvidia-recover.service
	rm -f $(DESTDIR)$(SBINDIR)/signed-nvidia
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service $(DESTDIR)$(UNITDIR)/signed-nvidia-check.timer
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service $(DESTDIR)$(UNITDIR)/signed-nvidia-update.timer
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service $(DESTDIR)$(UNITDIR)/signed-nvidia-recover.service
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Removed the tool. Your driver and the dnf hold are untouched; run 'sudo signed-nvidia restore' first if you want RPM Fusion back."

lint:
	shellcheck signed-nvidia tests/run.sh tests/harness.sh
	bash -n signed-nvidia

# Offline: no root, no network, no system changes.
test:
	bash tests/run.sh

# ---- Source tarball for NV Guardian's RPM --------------------------------------
# signed-nvidia has no package of its own: nv-guardian.spec (in the nv-guardian
# repo) builds it in. Made from the last commit, never from uncommitted files.
tarball:
	@git diff --quiet HEAD || echo "warning: uncommitted signed-nvidia changes are NOT in the tarball (it's made from $(TARBALL_REF))"
	mkdir -p $(DIST)
	git archive --format=tar.gz --prefix=signed-nvidia-$(VERSION)/ -o $(TARBALL) $(TARBALL_REF)

version:
	@echo $(VERSION)

clean:
	rm -rf $(DIST)
