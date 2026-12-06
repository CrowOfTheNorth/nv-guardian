"""Stand-in for the root helper, used only with ``--fake-backend DIR``.

``python3 -m nvidia_guardian.fake_helper DIR ACTION`` prints ``DIR/ACTION.out``
line by line (with a short pause so progress is visible) and exits with the
number in ``DIR/ACTION.exit`` (default 0). It never runs anything else.
Set ``NG_FAKE_DELAY`` (seconds per line, default 0.3) to change the pause.
"""

from __future__ import annotations

import os
import sys
import time


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: fake_helper DIR ACTION", file=sys.stderr)
        return 2
    directory, action = argv
    if "/" in action or action.startswith("."):
        return 2
    print(f"[FAKE BACKEND] replaying {action} from {directory}", flush=True)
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
            return int(fh.read().strip() or 0)
    except (FileNotFoundError, ValueError):
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
