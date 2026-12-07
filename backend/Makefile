# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

PREFIX ?= /usr/local
SBINDIR ?= $(PREFIX)/sbin
UNITDIR ?= /etc/systemd/system

# The units name the installed script: /usr/local/sbin for "make install",
# the RPM's %{_sbindir} (/usr/bin on Fedora 45) for the package.
UNIT_SED := sed 's|/usr/local/sbin/nv-guardian-cli|$(SBINDIR)/nv-guardian-cli|'

.PHONY: install install-auto-update uninstall lint test

# Installs the tool and the daily *check* timer (never installs drivers).
# Enable the timer with: sudo nv-guardian-cli timer on
install:
	install -Dm0755 nv-guardian-cli $(DESTDIR)$(SBINDIR)/nv-guardian-cli
	install -d $(DESTDIR)$(UNITDIR)
	$(UNIT_SED) systemd/nv-guardian-check.service > $(DESTDIR)$(UNITDIR)/nv-guardian-check.service
	install -m0644 systemd/nv-guardian-check.timer $(DESTDIR)$(UNITDIR)/nv-guardian-check.timer
	$(UNIT_SED) systemd/nv-guardian-flatpak.service > $(DESTDIR)$(UNITDIR)/nv-guardian-flatpak.service
	$(UNIT_SED) systemd/nv-guardian-recover.service > $(DESTDIR)$(UNITDIR)/nv-guardian-recover.service
	chmod 0644 $(DESTDIR)$(UNITDIR)/nv-guardian-check.service $(DESTDIR)$(UNITDIR)/nv-guardian-flatpak.service $(DESTDIR)$(UNITDIR)/nv-guardian-recover.service
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; systemctl enable nv-guardian-flatpak.service; fi
	@echo "Installed. Next: nv-guardian-cli check"

# Optional: unattended installs. Not installed by default.
install-auto-update:
	install -d $(DESTDIR)$(UNITDIR)
	$(UNIT_SED) systemd/nv-guardian-update.service > $(DESTDIR)$(UNITDIR)/nv-guardian-update.service
	chmod 0644 $(DESTDIR)$(UNITDIR)/nv-guardian-update.service
	install -Dm0644 systemd/nv-guardian-update.timer $(DESTDIR)$(UNITDIR)/nv-guardian-update.timer
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Installed. Enable with: sudo systemctl enable --now nv-guardian-update.timer"

uninstall:
	-systemctl disable --now nv-guardian-check.timer nv-guardian-update.timer nv-guardian-flatpak.service nv-guardian-recover.service
	rm -f $(DESTDIR)$(SBINDIR)/nv-guardian-cli
	rm -f $(DESTDIR)$(UNITDIR)/nv-guardian-check.service $(DESTDIR)$(UNITDIR)/nv-guardian-check.timer
	rm -f $(DESTDIR)$(UNITDIR)/nv-guardian-update.service $(DESTDIR)$(UNITDIR)/nv-guardian-update.timer
	rm -f $(DESTDIR)$(UNITDIR)/nv-guardian-flatpak.service $(DESTDIR)$(UNITDIR)/nv-guardian-recover.service
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Removed the tool. Your driver and the dnf hold are untouched; run 'sudo nv-guardian-cli restore' first if you want RPM Fusion back."

lint:
	shellcheck nv-guardian-cli tests/run.sh tests/harness.sh
	bash -n nv-guardian-cli

# Offline: no root, no network, no system changes.
test:
	bash tests/run.sh
