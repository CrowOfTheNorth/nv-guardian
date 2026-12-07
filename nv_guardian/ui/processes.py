# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Asynchronous backend calls (QProcess). Nothing here blocks the GUI thread.

- ``ActionRunner`` runs one helper action (``pkexec helper update`` …),
  streams its output line by line, turns ``@@PROGRESS`` lines into
  ``progress`` signals, and reports the real exit code.
- ``SnapshotLoader`` runs ``status --json`` and ``check --json`` in parallel,
  reads ``available.json``, and emits one ``Snapshot``.
"""

from __future__ import annotations

import logging
import re

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from nv_guardian.backend import Command, StepCounter, parse_progress
from nv_guardian.constants import BASIC_DRIVER_MARK, LEFT_MARK, UPDATES_MARK
from nv_guardian.models import (
    CheckResult,
    KargsInfo,
    StatusInfo,
    load_json_object,
    read_available,
)
from nv_guardian.probe import SystemFacts, parse_lspci
from nv_guardian.setup_stage import SetupFacts
from nv_guardian.snapshot import Snapshot
from nv_guardian.uninstall import DRIVER_RPMFUSION, Preview

log = logging.getLogger(__name__)

# Exit code reported when the process could not be started or crashed.
EXIT_NOT_STARTED = -1
READ_TIMEOUT_MS = 60_000
# Colors and the like, which some tools print even when nobody sees a terminal.
_TERMINAL_CODES = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\^_])")

_DNF_COUNT = re.compile(r"\[ *(\d+)/(\d+)\] ")  # "[ 4/12] Upgrading curl-…"


def _make_process(parent: QObject, cmd: Command) -> QProcess:
    proc = QProcess(parent)
    proc.setProgram(cmd.program)
    proc.setArguments(list(cmd.args))
    if cmd.env:
        env = QProcessEnvironment.systemEnvironment()
        for k, v in cmd.env.items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
    return proc


class ActionRunner(QObject):
    started = Signal(str)            # action
    output = Signal(str)             # one line (stdout or stderr), progress lines excluded
    progress = Signal(object)        # backend.Progress
    package = Signal(int, int)       # dnf is done with package N of M (while it installs)
    finished = Signal(str, int)      # action, exit code (EXIT_NOT_STARTED if it never ran)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._proc: QProcess | None = None
        self._action = ""
        self.extra_steps = 0  # for the next run: see StepCounter
        self._counter = StepCounter()
        self.left: list[str] = []  # what a failed install couldn't put back
        self.updates: tuple[int, str] | None = None  # missing Fedora updates: how many, how big
        self._buffers = {"out": b"", "err": b""}
        self._installing = False  # dnf has begun to change packages
        self._stdin: bytes | None = None
        self._last_proc: QProcess | None = None

    def is_running(self) -> bool:
        return self._proc is not None

    def run(self, action: str, cmd: Command | None, stdin: bytes | None = None) -> bool:
        """Start ``cmd``. False if something is already running or there's no command."""
        if self._proc is not None:
            return False
        self._action = action
        self._counter, self.extra_steps = StepCounter(self.extra_steps), 0
        self.left, self.updates = [], None
        self._installing = False
        if cmd is None:
            self.output.emit("The backend or helper was not found, so this can't run.")
            self.finished.emit(action, EXIT_NOT_STARTED)
            return True
        self._buffers = {"out": b"", "err": b""}
        self._stdin = stdin
        proc = _make_process(self, cmd)
        proc.readyReadStandardOutput.connect(lambda: self._read("out"))
        proc.readyReadStandardError.connect(lambda: self._read("err"))
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        proc.started.connect(self._on_started)
        self._proc = proc
        log.info("running %s: %s %s", action, cmd.program, " ".join(cmd.args))
        self.started.emit(action)
        proc.start()
        return True

    def _on_started(self) -> None:
        if self._proc is None:
            return
        if self._stdin is not None:
            self._proc.write(self._stdin)
        self._proc.closeWriteChannel()
        self._stdin = None

    def _read(self, which: str) -> None:
        if self._proc is None:
            return
        data = (self._proc.readAllStandardOutput() if which == "out"
                else self._proc.readAllStandardError()).data()
        buf = self._buffers[which] + data
        *lines, rest = buf.split(b"\n")
        self._buffers[which] = rest
        for raw in lines:
            self._line(raw)

    def _line(self, raw: bytes) -> None:
        line = _TERMINAL_CODES.sub("", raw.decode("utf-8", "replace")).rstrip("\r")
        prog = parse_progress(line)
        if prog is not None:
            self._installing = False
            self.progress.emit(prog)
            step, total = self._counter.number(prog)
            self.output.emit(f"[{step}/{total}] {prog.message}"
                             + (" (skipped)" if prog.skipped else ""))
        elif line == BASIC_DRIVER_MARK:
            self.left.append(line)
        elif line.startswith(UPDATES_MARK):
            count, _, size = line.removeprefix(UPDATES_MARK).partition(" ")
            if count.isdecimal() and int(count) and size:
                self.updates = (int(count), size)
        elif line and not line.startswith(LEFT_MARK):
            self.output.emit(line)
            # Before this line, dnf numbers downloads the same way.
            if line == "Running transaction":
                self._installing = True
            elif self._installing and (m := _DNF_COUNT.match(line)):
                self.package.emit(int(m[1]), int(m[2]))
        elif line:
            self.left.append(line.removeprefix(LEFT_MARK))

    def _flush(self) -> None:
        for which in ("out", "err"):
            if self._proc is not None:
                self._read(which)
            if self._buffers[which]:
                self._line(self._buffers[which])
                self._buffers[which] = b""

    def _on_finished(self, code: int, status: QProcess.ExitStatus) -> None:
        self._flush()
        if status != QProcess.ExitStatus.NormalExit:
            self.output.emit("The process crashed.")
            code = EXIT_NOT_STARTED
        self._done(code)

    def _on_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.output.emit(f"Could not start {self._proc.program() if self._proc else 'process'}.")
            self._done(EXIT_NOT_STARTED)

    def _done(self, code: int) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        # Keep the finished QProcess (a child of this runner) until the next run
        # instead of deleting it later: PySide can crash if the runner is destroyed
        # while that deferred delete is still pending.
        if self._last_proc is not None:
            self._last_proc.setParent(None)
        self._last_proc = proc
        log.info("%s finished with exit code %s", self._action, code)
        self.finished.emit(self._action, code)


class _MultiLoader(QObject):
    """Runs several read-only commands in parallel and emits once they're all done.

    ``sources()`` returns ``{name: (Command | None, fallback)}``; when the
    command is None, ``fallback()`` gives the text (fake backend fixtures).
    A command that can't start yields None. Overlapping ``load()`` calls are
    coalesced into one more load.
    """

    def __init__(self, backend, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._backend = backend
        self._pending: dict[str, QProcess] = {}
        self._results: dict[str, str | None] = {}
        self._again = False
        self._finished: list[QProcess] = []  # released at the next load (see ActionRunner._done)

    def sources(self) -> dict:
        raise NotImplementedError

    def build(self, results: dict[str, str | None]):
        raise NotImplementedError

    def is_loading(self) -> bool:
        return bool(self._pending)

    def load(self) -> None:
        if self._pending:
            self._again = True
            return
        self._results = {}
        for old in self._finished:
            old.setParent(None)
        self._finished = []
        for name, (cmd, fallback) in self.sources().items():
            if cmd is None:
                self._results[name] = fallback()
                continue
            proc = _make_process(self, cmd)
            proc.finished.connect(lambda *_a, n=name: self._on_done(n))
            proc.errorOccurred.connect(lambda e, n=name: self._on_error(n, e))
            self._pending[name] = proc
            proc.start()
        if not self._pending:
            self._emit()

    def _on_error(self, name: str, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._finish(name, None)

    def _on_done(self, name: str) -> None:
        proc = self._pending.get(name)
        if proc is None:
            return
        out = proc.readAllStandardOutput().data().decode("utf-8", "replace")
        self._finish(name, out)

    def _finish(self, name: str, out: str | None) -> None:
        proc = self._pending.pop(name, None)
        if proc is None:
            return
        self._finished.append(proc)
        self._results[name] = out
        if not self._pending:
            self._emit()

    def _emit(self) -> None:
        self.loaded.emit(self.build(self._results))
        if self._again:
            self._again = False
            self.load()


class SnapshotLoader(_MultiLoader):
    loaded = Signal(object)  # Snapshot

    def sources(self) -> dict:
        b = self._backend
        return {n: (b.read_command(n), lambda n=n: b.read_fixture(n)) for n in ("status", "check")}

    def build(self, results):
        path = self._backend.available_path
        snap = build_snapshot(results.get("status"), results.get("check"), read_available(path))
        try:
            with open(path, encoding="utf-8") as fh:
                available_text = fh.read()
        except (OSError, ValueError):
            available_text = None
        snap.raw = {"status": results.get("status"), "check": results.get("check"),
                    "available": available_text}
        return snap


class SetupLoader(_MultiLoader):
    """Everything the setup assistant needs: status, check, kargs and the GPU list."""

    loaded = Signal(object)  # SetupFacts

    def sources(self) -> dict:
        b = self._backend
        src = {n: (b.read_command(n), lambda n=n: b.read_fixture(n))
               for n in ("status", "check", "kargs")}
        src["lspci"] = (b.lspci_command(), b.lspci_fixture)
        return src

    def build(self, results):
        return build_setup_facts(results, atomic=self._backend.is_atomic())


class DriverReadyLoader(_MultiLoader):
    """``can-install --json``: could the driver be installed right now?"""

    loaded = Signal(object)  # True, False, or None (couldn't find out)

    def sources(self) -> dict:
        b = self._backend
        return {"can-install": (b.read_command("can-install"),
                                lambda: b.read_fixture("can-install"))}

    def build(self, results):
        d = load_json_object(results.get("can-install")) or {}
        value = d.get("can_install")
        return value if isinstance(value, bool) else None


class RemovalPreviewLoader(_MultiLoader):
    """``restore-preview --json``: what else would be removed with the driver?"""

    loaded = Signal(object)  # uninstall.Preview

    def __init__(self, backend, parent: QObject | None = None) -> None:
        super().__init__(backend, parent)
        self._wanted = DRIVER_RPMFUSION

    def load_for(self, driver: str) -> None:
        self._wanted = driver
        self.load()

    def sources(self) -> dict:
        b, name = self._backend, f"restore-preview-{self._wanted}"
        self._asked = self._wanted
        return {"preview": (b.read_command(name), lambda: b.read_fixture(name))}

    def build(self, results):
        return Preview.from_dict(self._asked, load_json_object(results.get("preview")))


def build_snapshot(status_text: str | None, check_text: str | None, available) -> Snapshot:
    snap = Snapshot(available=available)
    d = load_json_object(status_text)
    if d is not None:
        snap.status = StatusInfo.from_dict(d)
    else:
        snap.errors.append("status --json gave no valid JSON")
    d = load_json_object(check_text)
    if d is not None:
        snap.check = CheckResult.from_dict(d)
    else:
        snap.errors.append("check --json gave no valid JSON")
    return snap


def build_setup_facts(results: dict[str, str | None], atomic: bool) -> SetupFacts:
    st = load_json_object(results.get("status"))
    ck = load_json_object(results.get("check"))
    kg = load_json_object(results.get("kargs"))
    lspci = results.get("lspci")
    return SetupFacts(
        status=StatusInfo.from_dict(st) if st is not None else None,
        check=CheckResult.from_dict(ck) if ck is not None else None,
        kargs=KargsInfo.from_dict(kg) if kg is not None else None,
        system=SystemFacts(gpus=parse_lspci(lspci), atomic=atomic, lspci_ok=lspci is not None),
    )
