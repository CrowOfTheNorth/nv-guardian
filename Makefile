# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
# Development install of the two root helpers and their polkit policy (the RPM
# installs these itself), plus the RPM build targets. Run `sudo make
# install-helper` yourself; nothing here runs as part of the tests.
PREFIX      ?= /usr
LIBEXECDIR  ?= $(PREFIX)/libexec/nv-guardian
POLKITDIR   ?= $(PREFIX)/share/polkit-1/actions
POLICY      := io.github.crowofthenorth.nvguardian.policy
PYTHON      ?= /usr/bin/python3

.PHONY: test install-helper uninstall-helper tarball srpm rpm rpm-local clean

# The app's tests, then the backend's.
test:
	$(PYTHON) -m pytest -q
	$(MAKE) -C backend lint test

# The policy's exec.path annotations name $(LIBEXECDIR)/helper and check-helper,
# so only the installed copies get the Guardian message, a "remembered" password
# (auth_admin_keep) and update checks without a password.
install-helper:
	install -D -m 0755 helper/nv-guardian-helper $(DESTDIR)$(LIBEXECDIR)/helper
	install -D -m 0755 helper/nv-guardian-check-helper $(DESTDIR)$(LIBEXECDIR)/check-helper
	install -D -m 0644 helper/$(POLICY) $(DESTDIR)$(POLKITDIR)/$(POLICY)

uninstall-helper:
	rm -f $(DESTDIR)$(LIBEXECDIR)/helper $(DESTDIR)$(LIBEXECDIR)/check-helper $(DESTDIR)$(POLKITDIR)/$(POLICY)
	-rmdir $(DESTDIR)$(LIBEXECDIR)

# ---- RPM (Fedora 45, x86_64) ---------------------------------------------------
# "make rpm" builds nv-guardian with mock into dist/: the app and the backend, from
# the last commit (git archive HEAD), never from uncommitted files.
# Needs mock: sudo dnf install mock; sudo usermod -aG mock $$USER; log in again.
PYVERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' nv_guardian/__init__.py)
SPEC_PYVERSION := $(shell sed -n 's/^%global pyversion *//p' nv-guardian.spec)
CLI_VERSION := $(shell sed -n 's/^readonly PROG_VERSION="\([^"]*\)".*/\1/p' backend/nv-guardian-cli)
MOCK_ROOT ?= fedora-45-x86_64
DIST ?= $(CURDIR)/dist
TARBALL_REF ?= HEAD

tarball:
	@test "$(PYVERSION)" = "$(SPEC_PYVERSION)" || { echo "nv_guardian is $(PYVERSION) but nv-guardian.spec says $(SPEC_PYVERSION)"; exit 1; }
	@test "$(PYVERSION)" = "$(CLI_VERSION)" || { echo "nv_guardian is $(PYVERSION) but nv-guardian-cli says $(CLI_VERSION)"; exit 1; }
	@git diff --quiet HEAD || echo "warning: uncommitted changes are NOT in the RPM (it builds from $(TARBALL_REF))"
	mkdir -p $(DIST)
	rm -f $(DIST)/*.rpm $(DIST)/*.tar.gz
	git archive --format=tar.gz --prefix=nv-guardian-$(PYVERSION)/ -o $(DIST)/nv-guardian-$(PYVERSION).tar.gz $(TARBALL_REF)

srpm: tarball
	mock -r $(MOCK_ROOT) --buildsrpm --spec nv-guardian.spec --sources $(DIST) --resultdir $(DIST)

rpm: srpm
	mock -r $(MOCK_ROOT) --rebuild $(DIST)/nv-guardian-*.src.rpm --resultdir $(DIST)
	@echo; echo "Built:"; ls -1 $(DIST)/*.noarch.rpm

# Quicker build without mock (uses this machine's packages).
rpm-local: tarball
	rpmbuild -ba nv-guardian.spec --define "_topdir $(DIST)/rpmbuild" \
	  --define "_sourcedir $(DIST)" --define "_rpmdir $(DIST)" --define "_srcrpmdir $(DIST)" \
	  --define "_build_name_fmt %%{NAME}-%%{VERSION}-%%{RELEASE}.%%{ARCH}.rpm"
	@echo; echo "Built:"; ls -1 $(DIST)/*.noarch.rpm

clean:
	rm -rf $(DIST)
