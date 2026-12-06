PREFIX ?= /usr/local
UNITDIR ?= /etc/systemd/system

.PHONY: install uninstall lint

install:
	install -Dm0755 signed-nvidia $(DESTDIR)$(PREFIX)/sbin/signed-nvidia
	install -Dm0644 systemd/signed-nvidia-update.service $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service
	install -Dm0644 systemd/signed-nvidia-update.timer $(DESTDIR)$(UNITDIR)/signed-nvidia-update.timer
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Installed. Next: sudo signed-nvidia check"

uninstall:
	-systemctl disable --now signed-nvidia-update.timer
	rm -f $(DESTDIR)$(PREFIX)/sbin/signed-nvidia
	rm -f $(DESTDIR)$(UNITDIR)/signed-nvidia-update.service $(DESTDIR)$(UNITDIR)/signed-nvidia-update.timer
	@if [ -z "$(DESTDIR)" ]; then systemctl daemon-reload; fi
	@echo "Removed the tool. Your driver and the dnf hold are untouched; run 'sudo signed-nvidia restore' first if you want RPM Fusion back."

lint:
	shellcheck signed-nvidia
	bash -n signed-nvidia
