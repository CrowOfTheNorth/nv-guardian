# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
# Development install of the two root helpers and their polkit policy (the RPM
# installs these itself), plus the RPM build targets. Run `sudo make
# install-helper` yourself; nothing here runs as part of the tests.
PREFIX      ?= /usr
LIBEXECDIR  ?= $(PREFIX)/libexec/nvidia-guardian
POLKITDIR   ?= $(PREFIX)/share/polkit-1/actions
POLICY      := org.katahdin.nvidia-guardian.policy
PYTHON      ?= /usr/bin/python3

.PHONY: test install-helper uninstall-helper tarball srpm rpm rpm-local clean

test:
	$(PYTHON) -m pytest

# The policy's exec.path annotations name $(LIBEXECDIR)/helper and check-helper,
# so only the installed copies get the Guardian message, a "remembered" password
# (auth_admin_keep) and update checks without a password.
install-helper:
	install -D -m 0755 helper/nvidia-guardian-helper $(DESTDIR)$(LIBEXECDIR)/helper
	install -D -m 0755 helper/nvidia-guardian-check-helper $(DESTDIR)$(LIBEXECDIR)/check-helper
	install -D -m 0644 helper/$(POLICY) $(DESTDIR)$(POLKITDIR)/$(POLICY)

uninstall-helper:
	rm -f $(DESTDIR)$(LIBEXECDIR)/helper $(DESTDIR)$(LIBEXECDIR)/check-helper $(DESTDIR)$(POLKITDIR)/$(POLICY)
	-rmdir $(DESTDIR)$(LIBEXECDIR)

# ---- RPM (Fedora 45, x86_64) ---------------------------------------------------
# "make rpm" builds one package, nv-guardian, with mock into dist/: this checkout
# with ../signed-nvidia built in. Both sources come from their last commit (git
# archive HEAD), never from uncommitted files.
# Needs mock: sudo dnf install mock; sudo usermod -aG mock $$USER; log in again.
PYVERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' nvidia_guardian/__init__.py)
SPEC_PYVERSION := $(shell sed -n 's/^%global pyversion *//p' nv-guardian.spec)
SPEC_SN_VERSION := $(shell sed -n 's/^%global sn_version *//p' nv-guardian.spec)
MOCK_ROOT ?= fedora-45-x86_64
DIST ?= $(CURDIR)/dist
SIGNED_NVIDIA ?= ../signed-nvidia
TARBALL_REF ?= HEAD
SIGNED_NVIDIA_REF ?= HEAD

tarball:
	@test "$(PYVERSION)" = "$(SPEC_PYVERSION)" || { echo "nvidia_guardian is $(PYVERSION) but nv-guardian.spec says $(SPEC_PYVERSION)"; exit 1; }
	@v=$$($(MAKE) -s --no-print-directory -C $(SIGNED_NVIDIA) version); test "$$v" = "$(SPEC_SN_VERSION)" || { echo "signed-nvidia is $$v but nv-guardian.spec says $(SPEC_SN_VERSION)"; exit 1; }
	@git diff --quiet HEAD || echo "warning: uncommitted changes are NOT in the RPM (it builds from $(TARBALL_REF))"
	mkdir -p $(DIST)
	rm -f $(DIST)/*.rpm $(DIST)/*.tar.gz
	git archive --format=tar.gz --prefix=nv-guardian-$(PYVERSION)/ -o $(DIST)/nv-guardian-$(PYVERSION).tar.gz $(TARBALL_REF)
	$(MAKE) -C $(SIGNED_NVIDIA) tarball DIST=$(DIST) TARBALL_REF=$(SIGNED_NVIDIA_REF)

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
