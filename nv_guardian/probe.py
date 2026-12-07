# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Facts Guardian gathers itself (no root): which GPUs, and Atomic Fedora.

The open NVIDIA kernel modules that Universal Blue signs need a Turing or
newer GPU. ``lspci -nn`` names the chip ("NVIDIA Corporation GB203 [GeForce
RTX 5080]"), and the chip prefix gives the generation: TU (Turing), GA
(Ampere), AD (Ada), GB (Blackwell), GH (Hopper), GR (Rubin) are supported; GK,
GM, GP, GV and older are not, nor is graphics built into old mainboards (C51 to
C79, MCP, nForce). Compared with the list in NVIDIA's driver 620.85.02
(supported-gpus.json): the open modules support exactly the cards without a
"legacybranch". A card that lspci has no name for may be brand new, so it counts
as "unknown", never as unsupported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED_CHIPS = ("TU", "GA", "AD", "GB", "GH", "GR")
UNSUPPORTED_CHIPS = ("GK", "GM", "GP", "GV", "GF", "GT", "G9", "G8", "G7", "NV",
                     "C5", "C6", "C7", "MCP", "NFORCE")
OSTREE_BOOTED = Path("/run/ostree-booted")

# Display controller classes: VGA [0300], 3D [0302], other display [0380].
_LINE_RE = re.compile(r"\[(0300|0302|0380)\]:\s*(.+?)\s*\[[0-9a-f]{4}:[0-9a-f]{4}\]", re.I)
_NVIDIA_RE = re.compile(r"^NVIDIA Corporation\s+(\S+)?\s*(?:\[(.+)\])?", re.I)


@dataclass(frozen=True)
class Gpu:
    vendor: str       # "nvidia" | "other"
    chip: str | None  # e.g. "GB203"
    name: str         # e.g. "GeForce RTX 5080"

    @property
    def supported(self) -> bool | None:
        if self.vendor != "nvidia" or not self.chip:
            return None
        chip = self.chip.upper()
        if chip.startswith(SUPPORTED_CHIPS):
            return True
        if chip.startswith(UNSUPPORTED_CHIPS):
            return False
        return None


def parse_lspci(text: str | None) -> list[Gpu]:
    gpus = []
    for line in (text or "").splitlines():
        m = _LINE_RE.search(line)
        if not m:
            continue
        desc = m.group(2)
        n = _NVIDIA_RE.match(desc)
        if n:
            chip = n.group(1) if n.group(1) and not n.group(1).startswith("[") else None
            gpus.append(Gpu("nvidia", chip, n.group(2) or desc))
        else:
            gpus.append(Gpu("other", None, desc))
    return gpus


@dataclass
class SystemFacts:
    gpus: list[Gpu] = field(default_factory=list)
    atomic: bool = False
    lspci_ok: bool = True  # False: lspci couldn't run, so GPU support is unknown

    @property
    def nvidia_gpus(self) -> list[Gpu]:
        return [g for g in self.gpus if g.vendor == "nvidia"]


def is_atomic(marker: Path | None = None) -> bool:
    return (marker or OSTREE_BOOTED).exists()
