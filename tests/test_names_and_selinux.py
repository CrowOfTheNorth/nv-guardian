# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The launcher's name and SELinux: what release 6 got wrong in the VM test."""

import importlib.machinery
import importlib.util
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from nv_guardian import app, selinux, settings
from nv_guardian.constants import APP_ID, CHECK_HELPER_PATH, HELPER_PATH

REPO = Path(__file__).resolve().parents[1]
XSERVER = "unconfined_u:unconfined_r:xserver_t:s0-s0:c0.c1023"
NORMAL = "unconfined_u:unconfined_r:unconfined_t:s0-s0:c0.c1023"


def load(name):
    loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(REPO / "helper" / name))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


# ---- names ------------------------------------------------------------------------


def test_nothing_is_installed_under_an_nvidia_name():
    assert APP_ID == "nv-guardian"
    assert HELPER_PATH == Path("/usr/libexec/nv-guardian/helper")
    assert CHECK_HELPER_PATH == Path("/usr/libexec/nv-guardian/check-helper")
    assert re.search(r'^nv-guardian = "nv_guardian.app:main"$', (REPO / "pyproject.toml").read_text(), re.M)
    for name in ("nv-guardian.desktop", "uninstall-nv-guardian.desktop"):
        assert re.search(r"^Exec=nv-guardian --", (REPO / "data" / name).read_text(), re.M)
    policy = (REPO / "helper/org.katahdin.nv-guardian.policy").read_text()
    assert re.findall(r'action id="([^"]+)"', policy) == ["org.katahdin.nv-guardian.helper",
                                                         "org.katahdin.nv-guardian.check"]
    spec = (REPO / "nv-guardian.spec").read_text()
    assert "tools/check_labels.sh %{buildroot}" in spec


# The names used before everything became nv-guardian, spelled so that this file passes.
OLD_NAMES = re.compile("signed" + r"[-_]nvidia|nvidia" + r"[-_]guardian")
HISTORY = {"docs/CURRENT_STATE.md", "docs/REBUILD_PLAN.md"}  # what there was before the rebuild, and the plan for it


def project_files():
    """Everything that's in git; in a source tarball (the RPM build), every file."""
    if (REPO / ".git").exists() and shutil.which("git", path="/usr/bin"):
        out = subprocess.run(["/usr/bin/git", "-C", str(REPO), "ls-files", "-z"], capture_output=True, check=True)
        return [n for n in out.stdout.decode().split("\0") if n and (REPO / n).is_file()]
    top = ("backend", "data", "docs", "helper", "nv_guardian", "tests", "tools")
    return [str(p.relative_to(REPO)) for p in [*REPO.glob("*.*"), REPO / "Makefile",
                                               *(p for d in top for p in (REPO / d).rglob("*"))]
            if p.is_file() and "__pycache__" not in p.parts]


def test_the_old_names_are_gone():
    found = []
    for name in project_files():
        if OLD_NAMES.search(name):
            found.append(name)
        if name in HISTORY:
            continue
        text = (REPO / name).read_bytes().decode("utf-8", "replace")
        if name == "nv-guardian.spec":
            text = text.split("%changelog")[0]
        found += [f"{name}:{n}: {line[:120]}" for n, line in enumerate(text.splitlines(), 1) if OLD_NAMES.search(line.lower())]
    assert found == []


def test_private_notes_are_not_in_git():
    assert [n for n in project_files() if Path(n).name in ("CLAUDE.md", "STATUS.md")] == [] or not (REPO / ".git").exists()
    ignored = (REPO / ".gitignore").read_text().splitlines()
    assert {"CLAUDE.md", "STATUS.md"} <= set(ignored)


def test_one_version_number():
    from nv_guardian import __version__

    cli = (REPO / "backend/nv-guardian-cli").read_text()
    assert re.search(r'^readonly PROG_VERSION="([^"]+)"', cli, re.M).group(1) == __version__
    assert re.search(r"^%global pyversion (\S+)$", (REPO / "nv-guardian.spec").read_text(), re.M).group(1) == __version__


# ---- the app --------------------------------------------------------------------------


def selinux_on(context):
    selinux.SELINUX_FS.write_text("1")
    selinux.CONTEXT_FILE.write_bytes(context.encode() + b"\0")


def test_context_check(fake_machine):
    assert selinux.unexpected_type() is None  # SELinux off
    for context, wrong in ((NORMAL, None), (XSERVER, "xserver_t"), ("kernel", "unknown"), ("", "unknown")):
        selinux_on(context)
        assert selinux.unexpected_type() == wrong
    selinux.CONTEXT_FILE.unlink()
    assert selinux.unexpected_type() == "unknown"


def test_app_stops_with_an_error_in_the_wrong_context(fake_machine, qapp, monkeypatch):
    from PySide6 import QtWidgets

    from nv_guardian import backend

    shown = []
    monkeypatch.setattr(QtWidgets, "QApplication", lambda argv: qapp)
    monkeypatch.setattr(QtWidgets.QMessageBox, "critical", lambda *a: shown.append(a[2]))
    monkeypatch.setattr(backend, "make_backend", lambda *a: pytest.fail("carried on"))
    selinux_on(XSERVER)
    assert app.run_gui(["nv-guardian"], app.parse_args([])) == 1
    assert len(shown) == 1 and "wrong permissions" in shown[0] and "xserver_t" in shown[0]


# ---- the root helpers -----------------------------------------------------------------


@pytest.mark.parametrize("name", ["nv-guardian-helper", "nv-guardian-check-helper"])
def test_helpers_refuse_the_wrong_context(name, tmp_path, monkeypatch, capsys):
    helper = load(name)
    on = tmp_path / "enforce"
    on.write_text("1")
    assert helper.EXPECTED_TYPE == selinux.EXPECTED_TYPE
    assert helper.wrong_context(str(tmp_path / "missing"), XSERVER) is None
    assert helper.wrong_context(str(on), NORMAL) is None
    assert helper.wrong_context(str(on), XSERVER) == "xserver_t"
    assert helper.wrong_context(str(on), "none") == "unknown"
    # Refused before anything runs.
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    monkeypatch.setattr(helper.os, "execve", lambda *a: pytest.fail("ran something"))
    monkeypatch.setattr(helper, "wrong_context", lambda: "xserver_t")
    if name == "nv-guardian-helper":
        for action in ("reboot", "remove-packages"):
            assert helper.main([action]) == 4
    else:
        assert helper.main() == 4
    assert "xserver_t" in capsys.readouterr().err


# ---- the label check of the build -------------------------------------------------------


def test_label_check_catches_a_special_label(tmp_path):
    """With a stand-in for matchpathcon; the build runs it with the real policy."""
    tools = tmp_path / "bin"
    tools.mkdir()
    for tool in ("bash", "cut", "find", "sort"):
        (tools / tool).symlink_to(shutil.which(tool, path="/usr/bin:/bin"))
    fake = tools / "matchpathcon"
    fake.write_text('#!/bin/bash\ncase ${!#} in /usr/bin/nvidia*) t=xserver_exec_t ;; *) t=bin_t ;; esac\n'
                    'echo "system_u:object_r:$t:s0"\n')
    fake.chmod(0o755)
    root = tmp_path / "root"
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/bin/nv-guardian").write_text("")
    rules = tmp_path / "file_contexts"
    rules.write_text("")

    def check():
        return subprocess.run([str(tools / "bash"), str(REPO / "tools/check_labels.sh"), str(root)],
                              env={"PATH": str(tools), "FILE_CONTEXTS": str(rules)},
                              capture_output=True, text=True)

    assert check().returncode == 0
    (root / "usr/bin/nvidia-tool").write_text("")
    r = check()
    assert r.returncode == 1 and "/usr/bin/nvidia-tool would get xserver_exec_t" in r.stderr
    rules.unlink()
    assert check().returncode == 2  # never passes without the rules
