# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Progress parsing, backend resolution, the root helper's allowlist, and the
QProcess runners (driven by the fake helper and stub scripts)."""

import importlib.machinery
import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import FIXTURES, wait_until
from nvidia_guardian.backend import (
    CHECK_ACTION,
    DEV_CHECK_HELPER,
    DEV_HELPER,
    HELPER_ACTIONS,
    Command,
    FakeBackend,
    Progress,
    RealBackend,
    make_backend,
    parse_progress,
)

ROOT = Path(__file__).resolve().parents[1]


def load_helper(path=DEV_HELPER):
    loader = importlib.machinery.SourceFileLoader("ng_helper", str(path))
    spec = importlib.util.spec_from_loader("ng_helper", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


# ---- @@PROGRESS ---------------------------------------------------------------

def test_parse_progress():
    p = parse_progress("@@PROGRESS 3 8 Checking the driver image\n")
    assert p == Progress(3, 8, "Checking the driver image")
    assert p.percent_before == 25
    assert parse_progress("@@PROGRESS 1 8 x").percent_before == 0


@pytest.mark.parametrize("line", [
    "", "hello", "@@PROGRESS", "@@PROGRESS 0 8 x", "@@PROGRESS 9 8 x",
    "@@PROGRESS 1 0 x", "@@PROGRESS a 8 x", " @@PROGRESS 1 8 x", "@@PROGRESS -1 8 x",
])
def test_parse_progress_rejects(line):
    assert parse_progress(line) is None


# ---- backend objects ------------------------------------------------------------

def test_real_backend_commands(tmp_path):
    b = RealBackend(Path("/usr/local/sbin/signed-nvidia"), Path("/usr/libexec/nv-guardian/helper"))
    assert b.read_command("status") == Command("/usr/local/sbin/signed-nvidia", ("status", "--json"))
    assert b.action_command("update") == Command("pkexec", ("/usr/libexec/nv-guardian/helper", "update"))
    with pytest.raises(ValueError):
        b.action_command("rm -rf /")
    with pytest.raises(ValueError):
        b.read_command("update")
    assert RealBackend(None, None).action_command("update") is None
    assert RealBackend(None, None).read_command("check") is None


def test_fake_backend_reads_fixtures():
    b = make_backend(str(FIXTURES / "update-available"))
    assert b.fake and isinstance(b, FakeBackend)
    assert b.read_command("status") is None
    assert '"reboot_required": false' in b.read_fixture("status")
    assert b.read_fixture("nope") is None
    cmd = b.action_command("update")
    assert cmd.args[:2] == ("-m", "nvidia_guardian.fake_helper")
    with pytest.raises(ValueError):
        b.action_command("self-update")


def test_fake_helper_replays(tmp_path):
    (tmp_path / "update.out").write_text("@@PROGRESS 1 1 one\nhello\n")
    (tmp_path / "update.exit").write_text("20\n")
    r = subprocess.run([sys.executable, "-m", "nvidia_guardian.fake_helper", str(tmp_path), "update"],
                       cwd=ROOT, capture_output=True, text=True, timeout=30,
                       env={**os.environ, "NG_FAKE_DELAY": "0"})
    assert r.returncode == 20
    assert r.stdout.splitlines() == [f"[FAKE BACKEND] replaying update from {tmp_path}",
                                     "@@PROGRESS 1 1 one", "hello"]


# ---- root helper ------------------------------------------------------------------

def test_helper_allowlist_matches_gui():
    h = load_helper()
    assert set(h.ACTIONS) | set(h.SYSTEM_ACTIONS) | set(h.PACKAGE_ACTIONS) == set(HELPER_ACTIONS)


def test_helper_maps_actions_to_fixed_argv():
    h = load_helper()
    find = lambda: "/usr/local/sbin/signed-nvidia"  # noqa: E731
    assert h.build_argv(["update"], find) == (None, ["/usr/local/sbin/signed-nvidia", "update", "--yes", "--progress"])
    assert h.build_argv(["setup"], find)[1][1:] == ["setup", "--password-stdin"]
    assert h.build_argv(["mok-cleanup"], find)[1][1:] == ["mok-cleanup", "--password-stdin", "--yes", "--progress"]
    assert h.build_argv(["kargs"], find)[1][1:] == ["kargs", "--apply"]
    assert h.build_argv(["reboot"], find) == (None, ["/usr/bin/systemctl", "reboot"])
    assert h.build_argv(["timer-on"], find)[1][1:] == ["timer", "on"]
    assert h.build_argv(["timer-off"], find)[1][1:] == ["timer", "off"]
    assert h.build_argv(["restore"], find)[1][1:] == ["restore", "--password-stdin", "--yes",
                                                       "--progress"]
    assert h.build_argv(["remove-old-tool"], find)[1][1:] == ["remove-fortnite-on-linux", "--yes"]


@pytest.mark.parametrize("argv", [
    [], ["update", "--allow-downgrade"], ["restore", "--dry-run"], ["update; reboot"], ["../x"],
    ["--help"], ["UPDATE"], ["self-update"], ["timer"], ["timer", "on"],
    ["remove-fortnite-on-linux"], ["check-update"],
])
def test_helper_refuses(argv):
    h = load_helper()
    code, cmd = h.build_argv(argv, lambda: "/usr/local/sbin/signed-nvidia")
    assert code == h.EX_USAGE and cmd is None


def test_helper_reserves_self_update(capsys):
    h = load_helper()
    assert "self-update" in h.RESERVED_ACTIONS
    h.build_argv(["self-update"], lambda: None)
    assert "not available yet" in capsys.readouterr().err


def test_helper_no_backend():
    h = load_helper()
    assert h.build_argv(["update"], lambda: None) == (h.EX_BACKEND, None)


def test_helper_requires_root_owned_backend(tmp_path):
    h = load_helper()
    mine = tmp_path / "signed-nvidia"
    mine.write_text("#!/bin/sh\n")
    mine.chmod(0o755)
    # A file owned by the test user is never "safe", whatever its mode.
    assert not h.is_safe_root_file(str(mine))
    # Root-owned, in a root-owned dir: faked, so it never depends on this machine.
    def root_stat(path):
        st = os.stat(mine if path.endswith("signed-nvidia") else tmp_path)
        return os.stat_result((st.st_mode & ~0o022,) + (st.st_ino, st.st_dev, st.st_nlink, 0)
                              + tuple(st)[5:])
    assert h.is_safe_root_file(str(mine), stat_fn=root_stat)
    group_writable = lambda p: os.stat_result((root_stat(p).st_mode | 0o020,) + tuple(root_stat(p))[1:])  # noqa: E731
    assert not h.is_safe_root_file(str(mine), stat_fn=group_writable)
    # Installed copy: no dev fallback.
    assert h.find_signed_nvidia(h.INSTALLED_HELPER, candidates=(str(mine),)) is None


def test_helper_dev_fallback_warns(tmp_path, capsys):
    h = load_helper()
    repo = tmp_path / "nvidia-guardian-v2"
    (repo / "helper").mkdir(parents=True)
    helper = repo / "helper" / "nv-guardian-helper"
    helper.write_text("")
    dev = tmp_path / "signed-nvidia" / "signed-nvidia"
    dev.parent.mkdir()
    dev.write_text("#!/bin/sh\n")
    dev.chmod(0o755)
    assert h.find_signed_nvidia(str(helper), candidates=()) == str(dev)
    assert "WARNING" in capsys.readouterr().err


def test_helper_cli_refuses_non_root_and_bad_args():
    helper = [sys.executable, "-IS", str(DEV_HELPER)]
    r = subprocess.run([*helper, "nope"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "unknown action" in r.stderr
    if os.geteuid() == 0:
        pytest.skip("running as root: never run a real helper action")
    r = subprocess.run([*helper, "reboot"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 2 and "must run as root" in r.stderr


def test_helper_is_executable():
    assert os.stat(DEV_HELPER).st_mode & stat.S_IXUSR
    assert os.stat(DEV_CHECK_HELPER).st_mode & stat.S_IXUSR


def test_metainfo_names_the_package():
    """Discover ignores an installed app whose AppStream data has no pkgname."""
    import xml.etree.ElementTree as ET

    root = ET.parse(ROOT / "data" / "io.github.CrowOfTheNorth.NVGuardian.metainfo.xml").getroot()
    assert [p.text for p in root.findall("pkgname")] == ["nv-guardian"]
    assert [(i.get("type"), i.text) for i in root.findall("icon")] == [("stock", "nv-guardian")]


def test_polkit_policy():
    """Only the check helper's path gets the action without a password."""
    import xml.etree.ElementTree as ET

    root = ET.parse(ROOT / "helper" / "org.katahdin.nv-guardian.policy").getroot()
    rules = {}
    for action in root.findall("action"):
        (annotate,) = action.findall("annotate")
        assert annotate.get("key") == "org.freedesktop.policykit.exec.path"
        d = action.find("defaults")
        rules[annotate.text] = tuple(d.findtext(k) for k in
                                     ("allow_any", "allow_inactive", "allow_active"))
    assert rules == {
        "/usr/libexec/nv-guardian/helper": ("auth_admin", "auth_admin", "auth_admin_keep"),
        "/usr/libexec/nv-guardian/check-helper": ("auth_admin", "auth_admin", "yes"),
    }


# ---- check helper (no password) -----------------------------------------------------

# Runs the real check helper file as if it were root and signed-nvidia were
# installed, with a stand-in that records how it was started.
RUN_CHECK_HELPER = """
import os, runpy, sys
helper, stub = sys.argv[1:3]
sys.argv = [helper, *sys.argv[3:]]
real_stat, real_execve = os.stat, os.execve
def as_root(path, **kw):
    st = list(real_stat(stub if path == "/usr/bin/signed-nvidia" else path, **kw))
    st[0] &= ~0o022; st[4] = 0
    return os.stat_result(st)
def execve(path, argv, env):
    assert path == argv[0] == "/usr/bin/signed-nvidia", (path, argv)
    real_execve(stub, argv, env)
os.geteuid = lambda: 0
os.stat, os.access, os.execve = as_root, lambda *a: True, execve
runpy.run_path(helper, run_name="__main__")
"""


@pytest.mark.parametrize("args", [
    [], ["update"], ["check-update"], ["update", "--yes", "--progress"], ["--help"],
    ["purge", "--yes"], ["reboot"], ["; reboot"], ["--json", "--dry-run"], ["/bin/sh", "-c", "id"],
    ["-c", "import os"], [""],
])
def test_check_helper_ignores_arguments(tmp_path, args):
    stub = tmp_path / "stub"
    stub.write_text('#!/bin/sh\nprintf "arg:%s\\n" "$@"\necho "cwd:$(pwd)"\necho "umask:$(umask)"\n'
                    'echo "path:$PATH"\necho "evil:$EVIL$CONF_FILE$BASH_ENV"\n'
                    'if read -r x; then echo "stdin:$x"; fi\nexit 10\n')
    stub.chmod(0o755)
    r = subprocess.run([sys.executable, "-c", RUN_CHECK_HELPER, str(DEV_CHECK_HELPER), str(stub), *args],
                       input="from the caller\n", capture_output=True, text=True, timeout=30,
                       cwd=tmp_path, umask=0, env={**os.environ, "EVIL": "1", "CONF_FILE": "/tmp/x",
                                                   "BASH_ENV": "/tmp/x"})
    assert r.returncode == 10, r.stderr
    assert r.stdout.splitlines() == [
        "arg:check-update", "arg:--json", "cwd:/", "umask:0022",
        "path:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin", "evil:"]


def test_check_helper_can_only_check():
    """One command in the whole file, and no way to start another."""
    import ast

    text = DEV_CHECK_HELPER.read_text()
    assert text.startswith("#!/usr/bin/python3 -IS\n")  # no PYTHONPATH, no site-packages
    tree = ast.parse(text)
    imports = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert imports == {"os", "stat", "sys"}
    assert not any(isinstance(n, ast.ImportFrom) for n in ast.walk(tree))
    used = {f"{n.value.id}.{n.attr}" for n in ast.walk(tree)
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    assert not used & {"sys.argv", "sys.orig_argv", "sys.stdin", "os.environ", "os.getenv"}
    starts = [n for n in used if n.startswith(("os.exec", "os.spawn", "os.posix_spawn", "os.system",
                                               "os.popen", "os.fork"))]
    assert starts == ["os.execve"]
    h = load_helper(DEV_CHECK_HELPER)
    assert h.COMMAND == ("check-update", "--json")
    main = load_helper()
    assert h.SIGNED_NVIDIA_PATHS == main.SIGNED_NVIDIA_PATHS and h.CLEAN_ENV == main.CLEAN_ENV


def test_check_helper_needs_root_and_a_root_owned_backend(tmp_path, monkeypatch, capsys):
    h = load_helper(DEV_CHECK_HELPER)
    started = []
    monkeypatch.setattr(h.os, "execve", lambda *a: started.append(a))
    monkeypatch.setattr(h.os, "geteuid", lambda: 1000)
    assert h.main() == h.EX_USAGE
    mine = tmp_path / "signed-nvidia"
    mine.write_text("#!/bin/sh\n")
    mine.chmod(0o777)  # not safe, whoever owns it
    monkeypatch.setattr(h.os, "geteuid", lambda: 0)
    monkeypatch.setattr(h, "SIGNED_NVIDIA_PATHS", (str(mine), str(tmp_path / "missing")))
    assert h.main() == h.EX_BACKEND
    assert not started and "not found as a root-owned file" in capsys.readouterr().err


def test_check_goes_to_the_check_helper_and_nothing_else():
    b = RealBackend(None, Path("/x/helper"), check_helper=Path("/x/check-helper"))
    assert b.action_command(CHECK_ACTION) == Command("pkexec", ("/x/check-helper",))
    assert CHECK_ACTION not in HELPER_ACTIONS
    for action in HELPER_ACTIONS:
        assert b.action_command(action) == Command("pkexec", ("/x/helper", action))
    # Never falls back to the helper that asks for a password.
    assert RealBackend(None, Path("/x/helper")).action_command(CHECK_ACTION) is None
    assert make_backend(None).check_helper == DEV_CHECK_HELPER


# ---- QProcess runners ---------------------------------------------------------------

def _run_action(qapp, backend, action):
    from nvidia_guardian.ui.processes import ActionRunner

    runner = ActionRunner()
    lines, progress, done = [], [], []
    runner.output.connect(lines.append)
    runner.progress.connect(progress.append)
    runner.finished.connect(lambda a, c: done.append((a, c)))
    assert runner.run(action, backend.action_command(action))
    assert runner.run(action, backend.action_command(action)) is False  # one at a time
    assert wait_until(qapp, lambda: done)
    assert not runner.is_running()
    return lines, progress, done[0]


def test_action_runner_streams_progress(qapp, scenario):
    backend = FakeBackend(scenario("update-available"))
    lines, progress, done = _run_action(qapp, backend, "update")
    assert done == ("update", 20)
    assert [p.step for p in progress] == list(range(1, 9))
    assert progress[-1].message == "Setting the new kernel as the default"
    assert lines[0].startswith("[FAKE BACKEND]")
    assert "[3/8] Checking the download" in lines
    assert not any(l.startswith("@@PROGRESS") for l in lines)


def test_action_runner_failure_exit(qapp, scenario):
    backend = FakeBackend(scenario("update-fails"))
    lines, progress, done = _run_action(qapp, backend, "update")
    assert done == ("update", 1)
    assert progress[-1].step == 4
    assert any("dnf transaction failed" in l for l in lines)


def test_action_runner_missing_program(qapp):
    from nvidia_guardian.ui.processes import EXIT_NOT_STARTED, ActionRunner

    runner = ActionRunner()
    done = []
    runner.finished.connect(lambda a, c: done.append(c))
    runner.run("update", Command("/nonexistent/pkexec", ("x",)))
    assert wait_until(qapp, lambda: done) and done == [EXIT_NOT_STARTED]
    runner.run("update", None)
    assert done == [EXIT_NOT_STARTED, EXIT_NOT_STARTED]


def test_action_runner_passes_stdin(qapp, tmp_path):
    from nvidia_guardian.ui.processes import ActionRunner

    runner = ActionRunner()
    lines, done = [], []
    runner.output.connect(lines.append)
    runner.finished.connect(lambda a, c: done.append(c))
    runner.run("setup", Command("/usr/bin/cat", ()), stdin=b"secret-pw\n")
    assert wait_until(qapp, lambda: done) and done == [0] and lines == ["secret-pw"]


def test_snapshot_loader_fake(qapp, scenario):
    from nvidia_guardian.ui.processes import SnapshotLoader

    loader = SnapshotLoader(FakeBackend(scenario("reboot-pending")))
    got = []
    loader.loaded.connect(got.append)
    loader.load()
    assert wait_until(qapp, lambda: got)
    assert got[0].status.reboot_required is True and got[0].check.overall == "pass"
    assert got[0].available.note == "installed by signed-nvidia update"


def test_snapshot_loader_runs_commands(qapp, tmp_path):
    """Real backend path, with a stub signed-nvidia (status exits 20, check prints junk)."""
    from nvidia_guardian.ui.processes import SnapshotLoader

    stub = tmp_path / "signed-nvidia"
    stub.write_text('#!/bin/sh\nif [ "$1" = status ]; then echo \'{"reboot_required": true}\'; exit 20; fi\n'
                    'echo "not json"; exit 30\n')
    stub.chmod(0o755)
    loader = SnapshotLoader(RealBackend(stub, None, available_path=tmp_path / "available.json"))
    got = []
    loader.loaded.connect(got.append)
    loader.load()
    loader.load()  # coalesced into one more load after the first
    assert wait_until(qapp, lambda: len(got) == 2)
    snap = got[0]
    assert snap.status.reboot_required is True
    assert snap.check is None and snap.available is None
    assert "check --json gave no valid JSON" in snap.errors
