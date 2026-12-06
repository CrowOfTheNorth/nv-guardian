# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

PREFIX ?= /usr/local
UNITDIR ?= /etc/systemd/system

.PHONY: install install-auto-update uninstall lint test

# Installs the tool and the daily *check* timer (never installs drivers).
# Enable the timer with: sudo signed-nvidia timer on
install:
	install -Dm0755 signed-nvidia $(DESTDIR)$(PREFIX)/sbin/signed-nvidia
	install -Dm0644 systemd/signed-nvidia-check.service $(DESTDIR)$(UNITDIR)/signed-nvidia-check.service
	install -Dm0644 systemd/signed-nvidia-check.timer $(DESTDIR)$(UNITDIR)/signed-nvidia-check.timer
	install -Dm0644 systemd/signed-nvidia-flatpak.service $(DESTDIR)$(UNITDIR)/signed-nvidia-flatpak.service
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; systemctl enable signed-nvidia-flatpak.service; fi
	@echo "Installed. Next: signed-nvidia check"

# Optional: unattended installs. Not installed by default.
install-auto-update:
	install -Dm0644 systemd/signed-nvidia-update.service $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service
	install -Dm0644 systemd/signed-nvidia-update.timer $(DESTDIR)$(UNITDIR)/signed-nvidia-update.timer
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Installed. Enable with: sudo systemctl enable --now signed-nvidia-update.timer"

uninstall:
	-systemctl disable --now signed-nvidia-check.timer signed-nvidia-update.timer signed-nvidia-flatpak.service
	rm -f $(DESTDIR)$(PREFIX)/sbin/signed-nvidia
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
