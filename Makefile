# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later
# Development install of the root helper and its polkit policy.
# The RPM (Phase 4) will replace this. Run `sudo make install-helper` yourself;
# nothing here runs as part of the tests.
PREFIX      ?= /usr
LIBEXECDIR  ?= $(PREFIX)/libexec/nvidia-guardian
POLKITDIR   ?= $(PREFIX)/share/polkit-1/actions
POLICY      := org.katahdin.nvidia-guardian.policy
PYTHON      ?= /usr/bin/python3

.PHONY: test install-helper uninstall-helper

test:
	$(PYTHON) -m pytest

# The policy's exec.path annotation names $(LIBEXECDIR)/helper, so pkexec shows
# the Guardian message and "remembers" the password (auth_admin_keep) only for
# the installed copy.
install-helper:
	install -D -m 0755 helper/nvidia-guardian-helper $(DESTDIR)$(LIBEXECDIR)/helper
	install -D -m 0644 helper/$(POLICY) $(DESTDIR)$(POLKITDIR)/$(POLICY)

uninstall-helper:
	rm -f $(DESTDIR)$(LIBEXECDIR)/helper $(DESTDIR)$(POLKITDIR)/$(POLICY)
	-rmdir $(DESTDIR)$(LIBEXECDIR)
