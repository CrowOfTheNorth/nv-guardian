# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The rotating log file and the "Copy diagnostics" text. No Qt here.

Log: ``~/.local/state/nv-guardian/guardian.log`` (``$XDG_STATE_HOME``),
rotated at 512 KiB, 3 old files kept. With ``--fake-backend`` the log goes
into the fake machine's private working copy instead, like its settings.

Diagnostics: what someone helping with a bug report needs, and only what
the backend and this app really reported: versions, ``status --json``,
``check --json``, ``available.json``, the last driver update's output from
this session, and the end of the log. Passwords never reach either: they go
to the helper on stdin and are never logged.
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import platform
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from nv_guardian import __version__
from nv_guardian.constants import APP_ID, APP_NAME

LOG_NAME = "guardian.log"
LOG_MAX_BYTES = 512 * 1024
LOG_BACKUPS = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DIAG_LOG_LINES = 200
DIAG_UPDATE_LINES = 2000
OS_RELEASE = Path("/etc/os-release")

_file_handler: logging.Handler | None = None


def state_home() -> Path:
    xdg = os.environ.get("XDG_STATE_HOME")
    return Path(xdg) if xdg and os.path.isabs(xdg) else Path.home() / ".local" / "state"


def file_dialog_state() -> Path:
    """Where KDE's file dialog remembers its size and the last files, for this app."""
    return state_home() / f"{APP_NAME}staterc"


def default_log_path() -> Path:
    return state_home() / APP_ID / LOG_NAME


def setup_file_logging(path: Path | None = None) -> Path | None:
    """Add (or move) the rotating log file. Returns its path, or None if it
    can't be written (the app still runs; stderr logging stays)."""
    global _file_handler
    path = path or default_log_path()
    root = logging.getLogger()
    if _file_handler is not None:
        root.removeHandler(_file_handler)
        _file_handler.close()
        _file_handler = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8")
    except OSError as exc:
        logging.getLogger(__name__).warning("can't write the log file %s: %s", path, exc)
        return None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.setLevel(logging.INFO)
    root.addHandler(handler)
    if root.getEffectiveLevel() > logging.INFO:
        root.setLevel(logging.INFO)  # the file keeps INFO lines (what ran, and its output)
    _file_handler = handler
    return path


def stop_file_logging() -> None:
    """Close the log file (before uninstalling removes it)."""
    global _file_handler
    if _file_handler is not None:
        logging.getLogger().removeHandler(_file_handler)
        _file_handler.close()
        _file_handler = None


def current_log_path() -> Path | None:
    h = _file_handler
    return Path(h.baseFilename) if isinstance(h, logging.FileHandler) else None


def tail(path: Path | None, lines: int = DIAG_LOG_LINES) -> list[str]:
    if path is None:
        return []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()[-lines:]
    except OSError:
        return []


def _os_name() -> str:
    try:
        with open(OS_RELEASE, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "unknown"


def _qt_version() -> str:
    try:
        import PySide6
        return PySide6.__version__
    except ImportError:  # pragma: no cover - the GUI needs it anyway
        return "not installed"


def _section(title: str, body: str | None) -> list[str]:
    text = body.rstrip("\n") if body else "(not available)"
    return [f"=== {title} ===", text, ""]


def build_diagnostics(*, backend: str, raw: dict[str, str | None] | None,
                      update_output: Iterable[str] = (), update_log: Path | None = None,
                      log_path: Path | None = None,
                      setup_complete: bool | None = None, now: datetime | None = None) -> str:
    raw = raw or {}
    when = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    lines = [
        f"{APP_NAME} diagnostics, {when}",
        f"{APP_NAME} {__version__} · Python {platform.python_version()} · PySide6 {_qt_version()}",
        f"System: {_os_name()} · Linux {platform.release()}",
        f"Backend: {backend}",
    ]
    if setup_complete is not None:
        lines.append(f"Setup confirmed in {APP_NAME}: {'yes' if setup_complete else 'no'}")
    lines.append("")
    lines += _section("nv-guardian-cli status --json", raw.get("status"))
    lines += _section("nv-guardian-cli check --json", raw.get("check"))
    lines += _section("available.json (last update check)", raw.get("available"))
    output = list(update_output)
    lines += _section("Last driver update (this session)",
                      "\n".join(output) if output else "(no driver update run since NV Guardian started)")
    # What nv-guardian-cli kept itself: complete even if NV Guardian was closed or killed.
    kept = [] if output else tail(update_log, DIAG_UPDATE_LINES)
    if kept:
        lines += _section(f"Last driver update ({update_log})", "\n".join(kept))
    log_lines = tail(log_path)
    lines += _section(f"Log: last {len(log_lines)} lines of {log_path or 'the log file'}",
                      "\n".join(log_lines) if log_lines else None)
    return "\n".join(lines).rstrip("\n") + "\n"
