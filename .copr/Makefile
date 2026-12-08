# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later
# COPR runs this ("make_srpm") in a throwaway Fedora system, as root and with network, to make
# the source package from the commit it checked out. The build after that has no network.
# COPR passes outdir and spec. On your own PC, use "make srpm" in the main folder instead.
VERSION = $(shell sed -n 's/^Version: *//p' $(spec))

.PHONY: srpm
srpm:
	dnf -y install git-core rpm-build
	git archive --format=tar.gz --prefix=nv-guardian-$(VERSION)/ -o $(outdir)/nv-guardian-$(VERSION).tar.gz HEAD
	rpmbuild -bs $(spec) --define "_sourcedir $(outdir)" --define "_srcrpmdir $(outdir)" --define "dist %{nil}"
