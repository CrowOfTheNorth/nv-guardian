# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The graphics card's temperature and limits (no Qt, no root, read-only).

NVML (``libnvidia-ml.so.1``, part of the driver) through ctypes; one-shot
``nvidia-smi`` runs only if NVML can't be loaded or started.

How hot is too hot: what the card says is left until its highest operating temperature
(T.Limit, newer cards), otherwise its absolute limit, otherwise fixed temperatures.

Laptops: a card that's powered down is never read, only its ``runtime_status`` in
/sys is. That alone isn't enough. In NVIDIA's kernel driver (620.85.02) every call
counts as use (``rmapiPrologue`` in rmapi.c), and a card only powers down after two
checks 5 seconds apart without any (``timerCallbackForIdlePreConditions`` in
dynamic-power.c). So while a card that can power down has nothing to do, it's left
alone for ``QUIET_SECONDS`` after each read. With "coarse-grained" power management
an open NVML is enough to keep it on, so NVML is closed meanwhile.
"""

from __future__ import annotations

import ctypes
import logging
import math
import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nv_guardian import driver_info

log = logging.getLogger(__name__)

NVML_LIBRARY = "libnvidia-ml.so.1"
PCI_DEVICES = Path("/sys/bus/pci/devices")
PROC_GPUS = Path("/proc/driver/nvidia/gpus")
QUIET_SECONDS = 20

# If the card doesn't say what it can take: yellow, red, too hot.
FALLBACK = (75, 85, 90)
BELOW_LIMIT = (13, 5, 2)
BELIEVABLE_LIMIT = range(60, 121)
COLOUR_HYSTERESIS = 2  # degrees below a threshold before the colour goes back
REARM_BELOW = 3        # degrees below "too hot" before it counts as a new alarm

OK, ASLEEP, UNAVAILABLE = "ok", "asleep", "unavailable"
NORMAL, WARM, HOT = 0, 1, 2


@dataclass(frozen=True)
class Card:
    index: int
    name: str
    uuid: str

    @property
    def label(self) -> str:
        return f"GPU {self.index} - {self.name}"


@dataclass(frozen=True)
class Reading:
    kind: str = UNAVAILABLE
    temp: int | None = None
    card: Card | None = None
    fan: int | None = None    # percent
    load: int | None = None   # percent
    limit: int | None = None  # the hottest the card should run, if it says so
    margin: int | None = None # degrees left until then, as the card says it (T.Limit)
    cards: tuple[Card, ...] = ()


# ---- thresholds, colours and the alarm --------------------------------------------


@dataclass(frozen=True)
class Thresholds:
    yellow: int
    red: int
    alert: int


def card_thresholds(limit: int | None) -> Thresholds:
    if limit is None:
        return Thresholds(*FALLBACK)
    return Thresholds(*(limit - below for below in BELOW_LIMIT))


NO_CHANGES = Thresholds(0, 0, 0)


def limits_in_use(limit: int | None, own: Thresholds = NO_CHANGES) -> Thresholds:
    """``own``: the user's temperatures; 0 means the card's."""
    card = card_thresholds(limit)
    return Thresholds(own.yellow or card.yellow, own.red or card.red, own.alert or card.alert)


def degrees_past(temp: int, limits: Thresholds, margin: int | None = None,
                 own: Thresholds = NO_CHANGES) -> Thresholds:
    """How far the card is past each threshold (0: just reached, negative: below it).

    With ``margin`` (what nvidia-smi calls T.Limit: degrees left to the highest operating
    temperature), that decides, except for thresholds the user set."""
    def past(name: str, below: int) -> int:
        if margin is not None and not getattr(own, name):
            return below - margin
        return temp - getattr(limits, name)
    return Thresholds(*(past(n, b) for n, b in zip(("yellow", "red", "alert"), BELOW_LIMIT)))


class Band:
    """White, yellow or red, without flickering at the borders."""

    def __init__(self) -> None:
        self._band = NORMAL

    def update(self, past: Thresholds) -> int:
        # "Too hot" is red even if someone sets it below the red threshold.
        hot = max(past.red, past.alert)
        for band, value in ((HOT, hot), (WARM, max(past.yellow, hot))):
            if value >= 0 or (self._band >= band and value > -COLOUR_HYSTERESIS):
                self._band = band
                return band
        self._band = NORMAL
        return NORMAL

    def reset(self) -> None:
        self._band = NORMAL


class Alarm:
    """When to play the sound: once on getting too hot, then at most every ``repeat``
    seconds while it stays so. A new alarm needs a drop of REARM_BELOW degrees first."""

    def __init__(self) -> None:
        self._armed, self._last = True, -math.inf

    def due(self, past: int | None, repeat: int, now: float) -> bool:
        """``past``: degrees past "too hot"."""
        if past is None:  # not known: neither an alarm nor a drop
            return False
        if past <= -REARM_BELOW:
            self._armed = True
        if past < 0 or not (self._armed or now - self._last >= repeat):
            return False
        self._armed, self._last = False, now
        return True


# ---- /sys: nothing here wakes a card ----------------------------------------------


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def pci_address(bus_id: str) -> str:
    """NVML's "00000000:01:00.0" the way /sys writes it: "0000:01:00.0"."""
    domain, _, rest = bus_id.strip().lower().partition(":")
    try:
        return f"{int(domain, 16):04x}:{rest}"
    except ValueError:
        return ""


def nvidia_addresses() -> list[str]:
    try:
        devices = sorted(PCI_DEVICES.iterdir())
    except OSError:
        return []
    return [d.name for d in devices
            if _text(d / "vendor") == "0x10de" and _text(d / "class").startswith("0x03")]


def is_asleep(address: str) -> bool:
    return bool(address) and _text(PCI_DEVICES / address / "power" / "runtime_status") == "suspended"


def power_down_mode(address: str) -> str:
    """"fine", "coarse", or "" for a card that always stays on (every desktop by default)."""
    for line in _text(PROC_GPUS / address / "power").splitlines() if address else ():
        name, _, value = line.partition(":")
        if name.strip() == "Runtime D3 status" and value.strip().startswith("Enabled"):
            return "coarse" if "coarse" in value else "fine"
    return ""


# ---- NVML -------------------------------------------------------------------------


class NvmlError(Exception):
    pass


class _Utilization(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _Margin(ctypes.Structure):  # nvmlMarginTemperature_v1_t
    _fields_ = [("version", ctypes.c_uint), ("margin", ctypes.c_int)]


class _PciInfo(ctypes.Structure):  # nvmlPciInfo_t
    _fields_ = [("busIdLegacy", ctypes.c_char * 16), ("domain", ctypes.c_uint),
                ("bus", ctypes.c_uint), ("device", ctypes.c_uint),
                ("pciDeviceId", ctypes.c_uint), ("pciSubSystemId", ctypes.c_uint),
                ("busId", ctypes.c_char * 32)]


class Nvml:
    """The few calls needed here. Names and numbers as in nvml.h."""

    TEMPERATURE_GPU = 0
    THRESHOLD_SLOWDOWN, THRESHOLD_GPU_MAX = 1, 3

    def __init__(self, library=None) -> None:
        try:
            self._lib = library or ctypes.CDLL(NVML_LIBRARY)
            self._call("nvmlInit_v2")
        except OSError as exc:
            raise NvmlError(str(exc)) from exc

    def _call(self, name: str, *args) -> None:
        try:
            function = getattr(self._lib, name)
        except AttributeError as exc:  # an older or newer library
            raise NvmlError(f"{name}: not in this library") from exc
        code = function(*args)
        if code:
            raise NvmlError(f"{name}: error {code}")

    def close(self) -> None:
        try:
            self._call("nvmlShutdown")
        except NvmlError as exc:
            log.debug("%s", exc)

    def handles(self) -> list[tuple[int, ctypes.c_void_p]]:
        count = ctypes.c_uint()
        self._call("nvmlDeviceGetCount_v2", ctypes.byref(count))
        handles = []
        for index in range(count.value):
            handle = ctypes.c_void_p()
            try:
                self._call("nvmlDeviceGetHandleByIndex_v2", ctypes.c_uint(index), ctypes.byref(handle))
            except NvmlError as exc:  # one broken card doesn't hide the others
                log.info("GPU %d can't be used: %s", index, exc)
                continue
            handles.append((index, handle))
        return handles

    def _string(self, name: str, handle) -> str:
        buffer = ctypes.create_string_buffer(96)
        self._call(name, handle, buffer, ctypes.c_uint(len(buffer)))
        return buffer.value.decode("utf-8", "replace")

    def _number(self, name: str, handle, *args) -> int:
        value = ctypes.c_uint()
        self._call(name, handle, *args, ctypes.byref(value))
        return value.value

    def name(self, handle) -> str:
        return self._string("nvmlDeviceGetName", handle)

    def uuid(self, handle) -> str:
        return self._string("nvmlDeviceGetUUID", handle)

    def address(self, handle) -> str:
        info = _PciInfo()
        self._call("nvmlDeviceGetPciInfo_v3", handle, ctypes.byref(info))
        return pci_address(info.busId.decode("ascii", "replace"))

    def temperature(self, handle) -> int:
        return self._number("nvmlDeviceGetTemperature", handle, ctypes.c_uint(self.TEMPERATURE_GPU))

    def margin(self, handle) -> int | None:
        """Degrees left to the highest operating temperature (nvidia-smi: "Current T.Limit")."""
        value = _Margin(ctypes.sizeof(_Margin) | 1 << 24)  # NVML_STRUCT_VERSION(…, 1)
        try:
            self._call("nvmlDeviceGetMarginTemperature", handle, ctypes.byref(value))
        except NvmlError:  # older cards
            return None
        return value.margin

    def limit(self, handle) -> int | None:
        """For cards without a margin: the highest operating temperature, or where the
        card starts to slow down."""
        for which in (self.THRESHOLD_GPU_MAX, self.THRESHOLD_SLOWDOWN):
            try:
                value = self._number("nvmlDeviceGetTemperatureThreshold", handle, ctypes.c_uint(which))
            except NvmlError:
                continue
            if value in BELIEVABLE_LIMIT:
                return value
        return None

    def fan(self, handle) -> int | None:
        try:
            return self._number("nvmlDeviceGetFanSpeed", handle)
        except NvmlError:  # most laptops
            return None

    def load(self, handle) -> int | None:
        rates = _Utilization()
        try:
            self._call("nvmlDeviceGetUtilizationRates", handle, ctypes.byref(rates))
        except NvmlError:
            return None
        return rates.gpu


# ---- one read ---------------------------------------------------------------------


SMI_FIELDS = "index,uuid,pci.bus_id,temperature.gpu,fan.speed,utilization.gpu,temperature.gpu.tlimit,name"


def _whole(text: str) -> int | None:
    try:
        value = float(text)
    except ValueError:  # "[N/A]"
        return None
    return math.floor(value + 0.5) if math.isfinite(value) else None


@dataclass
class _Known:
    """What doesn't change about a card."""
    card: Card
    address: str
    limit: int | None
    handle: object = None

    def believe(self, temp: int, margin: int | None) -> int | None:
        """``margin`` if it makes sense; then the limit follows from it. Both are rounded,
        so a limit that's only one degree off is the same one."""
        if margin is None or temp + margin not in BELIEVABLE_LIMIT:
            return None
        if self.limit is None or abs(temp + margin - self.limit) > 1:
            self.limit = temp + margin
        return margin


def could_work() -> bool:
    """The driver runs and there's something to ask. Touches no card."""
    if driver_info.read_loaded_driver_version() is None:
        return False
    try:
        ctypes.CDLL(NVML_LIBRARY)
        return True
    except OSError:
        return shutil.which("nvidia-smi") is not None


class GpuReader:
    """``read`` may take a while (a card that's starting up), so it belongs in a worker
    thread; always the same one, or one after the other."""

    def __init__(self, runner: driver_info.Runner | None = None, nvml: Callable[[], Nvml] = Nvml,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._run = runner or (lambda args: driver_info.run_command(args, timeout=5.0))
        self._make_nvml, self._clock = nvml, clock
        self._nvml: Nvml | None = None
        self._known: list[_Known] = []
        self._last: Reading | None = None
        self._quiet_until = -math.inf
        self._said = ""

    def read(self, uuid: str | None = None, quiet_below: int = FALLBACK[0]) -> Reading:
        """``uuid``: the chosen card; the first one if it isn't there. ``quiet_below``:
        a card this warm is watched closely even if it has nothing to do."""
        if driver_info.read_loaded_driver_version() is None:
            # nvidia-smi and NVML would try to load the driver.
            self.close()
            self._known = []
            return self._say(Reading())
        chosen = self._choose(uuid)
        addresses = [chosen.address] if chosen else nvidia_addresses()
        if addresses and all(is_asleep(a) for a in addresses):
            self._quiet_until = -math.inf
            return self._say(Reading(ASLEEP, card=chosen.card if chosen else None,
                                     limit=chosen.limit if chosen else None, cards=self._cards()))
        if (self._clock() < self._quiet_until and self._last is not None
                and chosen is not None and self._last.card == chosen.card):
            return self._last
        reading = self._read_nvml(uuid)
        if reading is None:
            reading = self._read_smi(uuid)
        self._last = reading
        self._maybe_quiet(reading, quiet_below)
        return self._say(reading)

    def close(self) -> None:
        nvml, self._nvml = self._nvml, None
        if nvml is not None:
            nvml.close()

    # ---- internals ----

    def _cards(self) -> tuple[Card, ...]:
        return tuple(k.card for k in self._known)

    def _choose(self, uuid: str | None) -> _Known | None:
        return next((k for k in self._known if k.card.uuid == uuid),
                    self._known[0] if self._known else None)

    def _say(self, reading: Reading) -> Reading:
        source = "NVML" if self._nvml is not None else "nvidia-smi"
        now = f"{reading.kind}, {source}" if reading.kind == OK else reading.kind
        if now != self._said:
            self._said = now
            log.info("GPU temperature: %s", now)
        return reading

    def _maybe_quiet(self, reading: Reading, quiet_below: int) -> None:
        self._quiet_until = -math.inf
        chosen = self._choose(reading.card.uuid) if reading.card else None
        if reading.kind != OK or chosen is None or reading.load or reading.temp >= quiet_below:
            return
        mode = power_down_mode(chosen.address)
        if mode:
            self._quiet_until = self._clock() + QUIET_SECONDS
            if mode == "coarse":
                self.close()

    def _read_nvml(self, uuid: str | None) -> Reading | None:
        """None: NVML can't be used at all, so it's nvidia-smi's turn."""
        if self._nvml is None:
            try:
                self._nvml = self._make_nvml()
                self._known = [self._know(index, handle) for index, handle in self._nvml.handles()]
            except NvmlError as exc:
                log.debug("NVML can't be used: %s", exc)
                self.close()
                return None
        chosen = self._choose(uuid)
        if chosen is None:
            self.close()
            return None
        if is_asleep(chosen.address):  # known only now
            return Reading(ASLEEP, card=chosen.card, limit=chosen.limit, cards=self._cards())
        try:
            temp = self._nvml.temperature(chosen.handle)
        except NvmlError as exc:
            log.info("couldn't read the GPU temperature: %s", exc)
            self.close()  # starts again at the next read
            return Reading(card=chosen.card, limit=chosen.limit, cards=self._cards())
        margin = chosen.believe(temp, self._nvml.margin(chosen.handle))
        return Reading(OK, temp, chosen.card, self._nvml.fan(chosen.handle),
                       self._nvml.load(chosen.handle), chosen.limit, margin, self._cards())

    def _know(self, index: int, handle) -> _Known:
        nvml = self._nvml
        return _Known(Card(index, nvml.name(handle), nvml.uuid(handle)), nvml.address(handle),
                      nvml.limit(handle), handle)

    def _read_smi(self, uuid: str | None) -> Reading:
        out = self._run(["nvidia-smi", f"--query-gpu={SMI_FIELDS}", "--format=csv,noheader,nounits"])
        before = {k.card.uuid: k.limit for k in self._known}
        known, values = [], {}
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",", 7)]
            if len(parts) != 8 or not parts[0].isdigit():
                continue
            index, card_uuid, bus_id, temp, fan, load, margin, name = parts
            this = _Known(Card(int(index), name, card_uuid), pci_address(bus_id), before.get(card_uuid))
            left = None if _whole(temp) is None else this.believe(_whole(temp), _whole(margin))
            known.append(this)
            values[card_uuid] = (_whole(temp), _whole(fan), _whole(load), left)
        self._known = known
        chosen = self._choose(uuid)
        if chosen is None:
            return Reading()
        temp, fan, load, left = values[chosen.card.uuid]
        return Reading(OK if temp is not None else UNAVAILABLE, temp, chosen.card, fan, load,
                       chosen.limit, left, self._cards())
