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


def load_helper():
    loader = importlib.machinery.SourceFileLoader("ng_helper", str(DEV_HELPER))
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
    b = RealBackend(Path("/usr/local/sbin/signed-nvidia"), Path("/usr/libexec/nvidia-guardian/helper"))
    assert b.read_command("status") == Command("/usr/local/sbin/signed-nvidia", ("status", "--json"))
    assert b.action_command("update") == Command("pkexec", ("/usr/libexec/nvidia-guardian/helper", "update"))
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
    assert h.build_argv(["check-update"], find)[1][1:] == ["check-update"]
    assert h.build_argv(["setup"], find)[1][1:] == ["setup", "--password-stdin"]
    assert h.build_argv(["mok-cleanup"], find)[1][1:] == ["mok-cleanup", "--password-stdin", "--yes"]
    assert h.build_argv(["kargs"], find)[1][1:] == ["kargs", "--apply"]
    assert h.build_argv(["reboot"], find) == (None, ["/usr/bin/systemctl", "reboot"])
    assert h.build_argv(["timer-on"], find)[1][1:] == ["timer", "on"]
    assert h.build_argv(["timer-off"], find)[1][1:] == ["timer", "off"]
    assert h.build_argv(["restore"], find)[1][1:] == ["restore", "--password-stdin", "--yes"]
    assert h.build_argv(["remove-old-tool"], find)[1][1:] == ["remove-fortnite-on-linux", "--yes"]


@pytest.mark.parametrize("argv", [
    [], ["update", "--allow-downgrade"], ["restore", "--dry-run"], ["update; reboot"], ["../x"],
    ["--help"], ["UPDATE"], ["self-update"], ["timer"], ["timer", "on"],
    ["remove-fortnite-on-linux"],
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
    helper = repo / "helper" / "nvidia-guardian-helper"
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


def test_polkit_policy():
    text = (ROOT / "helper" / "org.katahdin.nvidia-guardian.policy").read_text()
    assert "<allow_active>auth_admin_keep</allow_active>" in text
    assert ">/usr/libexec/nvidia-guardian/helper</annotate>" in text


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
