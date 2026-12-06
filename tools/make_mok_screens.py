#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw the blue key-management screen illustrations for the setup assistant.

Writes ``nvidia_guardian/assets/mok/{enroll,delete}-N.svg``. These are
simple drawn mockups of what the screen says (shim's MokManager), not
screenshots. Re-run after changing the steps below:

    /usr/bin/python3 tools/make_mok_screens.py
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent.parent / "nvidia_guardian" / "assets" / "mok"
W, H = 480, 270
BLUE, GREY, WHITE, HILITE = "#0000aa", "#aaaaaa", "#ffffff", "#ffffff"


def screen(title: str, lines: list[str], menu: list[str], pick: int | None,
           note: str = "", typed: str = "") -> str:
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" font-family="DejaVu Sans Mono, monospace" font-size="15">',
           f'<rect width="{W}" height="{H}" fill="{BLUE}"/>']
    y = 34
    if title:
        out.append(f'<rect x="40" y="16" width="{W - 80}" height="28" fill="{GREY}"/>')
        out.append(f'<text x="{W // 2}" y="36" text-anchor="middle" fill="#000000">{escape(title)}</text>')
        y = 74
    for line in lines:
        out.append(f'<text x="48" y="{y}" fill="{WHITE}">{escape(line)}</text>')
        y += 24
    if typed:
        out.append(f'<text x="48" y="{y}" fill="{WHITE}">{escape(typed)}</text>')
        y += 24
    y += 6
    for i, item in enumerate(menu):
        if i == pick:
            out.append(f'<rect x="40" y="{y - 17}" width="{W - 80}" height="24" fill="{HILITE}"/>')
            out.append(f'<text x="48" y="{y}" fill="{BLUE}" font-weight="bold">{escape(item)}</text>')
        else:
            out.append(f'<text x="48" y="{y}" fill="{WHITE}">{escape(item)}</text>')
        y += 28
    if note:
        out.append(f'<rect x="0" y="{H - 34}" width="{W}" height="34" fill="#ffd54f"/>')
        out.append(f'<text x="{W // 2}" y="{H - 12}" text-anchor="middle" fill="#000000" '
                   f'font-family="sans-serif" font-weight="bold">{escape(note)}</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def steps(kind: str) -> list[str]:
    enroll = kind == "enroll"
    choice = "Enroll MOK" if enroll else "Delete MOK"
    question = "Enroll the key(s)?" if enroll else "Delete the key(s)?"
    return [
        screen("", ["", "", "Press any key to perform MOK management", "",
                    "Booting in 10 seconds"], [], None, "Press any key now (within 10 seconds)"),
        screen("Perform MOK management", [], ["Continue boot", choice, "Enroll key from disk",
                                              "Enroll hash from disk"], 1,
               f"Choose “{choice}”"),
        screen(choice, [], ["View key 0", "Continue"], 1, "Choose “Continue”"),
        screen(choice, [question], ["No", "Yes"], 1, "Choose “Yes”"),
        screen(choice, [question], [], None, "Type your one-time password, press Enter",
               typed="Password:"),
        screen("Perform MOK management", [], ["Reboot", choice], 0, "Choose “Reboot”"),
    ]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for kind in ("enroll", "delete"):
        for n, svg in enumerate(steps(kind), 1):
            (OUT / f"{kind}-{n}.svg").write_text(svg, encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
