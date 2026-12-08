# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Stand-in for the root helper, used only with ``--fake-backend DIR``.

``python3 -m nv_guardian.fake_helper DIR ACTION`` prints ``DIR/ACTION.out``
line by line (with a short pause so progress is visible) and exits with the
number in ``DIR/ACTION.exit`` (default 0). It never runs anything else.
Set ``NG_FAKE_DELAY`` (seconds per line, default 0.3) to change the pause.

After a successful run (exit 0, 10 or 20) it simulates the action's effect:
the files in ``DIR/after-ACTION-N/`` (N = how many times ACTION has run,
counted in ``DIR/.fake-runs.json``) or else ``DIR/after-ACTION/`` are
copied over ``DIR`` (``X.patch.json`` changes only its keys in ``X.json``). A "reboot" can then move the fake machine to its next
state, so the setup assistant can be walked through end to end.
``reboot-wait-N`` counts as itself, then does what "reboot" does.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time

SUCCESS = (0, 10, 20)
PASSWORD_ACTIONS = ("setup", "mok-cleanup", "restore", "remove-key")


def _count(directory: str, action: str) -> int:
    """How many times ACTION has run now."""
    runs_file = os.path.join(directory, ".fake-runs.json")
    try:
        with open(runs_file, encoding="utf-8") as fh:
            runs = json.load(fh)
    except (OSError, ValueError):
        runs = {}
    runs[action] = int(runs.get(action, 0)) + 1
    with open(runs_file + ".new", "w", encoding="utf-8") as fh:
        json.dump(runs, fh)
    os.replace(runs_file + ".new", runs_file)  # the tests read it meanwhile
    return runs[action]


def apply_effects(directory: str, action: str) -> str | None:
    """Copy the matching after-* folder over ``directory``; returns its name."""
    n = _count(directory, action)
    for name in (f"after-{action}-{n}", f"after-{action}"):
        src = os.path.join(directory, name)
        if os.path.isdir(src):
            for entry in sorted(os.listdir(src)):
                path = os.path.join(src, entry)
                if not os.path.isfile(path):
                    continue
                if entry.endswith(".patch.json"):
                    _patch_json(path, os.path.join(directory, entry[:-len(".patch.json")] + ".json"))
                else:
                    shutil.copyfile(path, os.path.join(directory, entry))
            return name
    return None


def _patch_json(patch_path: str, target: str) -> None:
    """``X.patch.json``: change only these keys of ``X.json`` (e.g. one setting
    of status.json), so the effect works whatever state the fake machine is in."""
    with open(patch_path, encoding="utf-8") as fh:
        patch = json.load(fh)
    try:
        with open(target, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    data.update(patch)
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: fake_helper DIR ACTION", file=sys.stderr)
        return 2
    directory, action = argv
    if "/" in action or action.startswith("."):
        return 2
    if action.startswith("reboot-wait-") and not os.path.exists(os.path.join(directory, f"{action}.exit")):
        runs = _count(directory, action)
        print(f"[FAKE BACKEND] {action} ({runs}), then a restart", flush=True)
        action = "reboot"
    print(f"[FAKE BACKEND] replaying {action} from {directory}", flush=True)
    if action in PASSWORD_ACTIONS:
        # Like nv-guardian-cli --password-stdin: one line, 8-256 characters, never echoed.
        pw = sys.stdin.readline().rstrip("\n")
        if not 8 <= len(pw) <= 256:
            print("[FAKE BACKEND] error: no valid one-time password on stdin", flush=True)
            return 1
        print(f"[FAKE BACKEND] one-time password received ({len(pw)} characters)", flush=True)
    try:
        delay = float(os.environ.get("NG_FAKE_DELAY", "0.3"))
    except ValueError:
        delay = 0.3
    try:
        with open(os.path.join(directory, f"{action}.out"), encoding="utf-8") as fh:
            for line in fh:
                print(line.rstrip("\n"), flush=True)
                time.sleep(delay)
    except FileNotFoundError:
        print(f"[FAKE BACKEND] no {action}.out fixture", flush=True)
    try:
        with open(os.path.join(directory, f"{action}.exit"), encoding="utf-8") as fh:
            code = int(fh.read().strip() or 0)
    except (FileNotFoundError, ValueError):
        code = 0
    if code in SUCCESS:
        applied = apply_effects(directory, action)
        if applied:
            print(f"[FAKE BACKEND] applied {applied}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
