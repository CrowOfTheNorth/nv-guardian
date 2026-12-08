# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""Reading the GPU temperature with a stand-in NVML, nvidia-smi and /sys: no card is needed."""

import pytest

from nv_guardian import driver_info, gpu_temp
from nv_guardian.gpu_temp import (
    ASLEEP,
    HOT,
    NORMAL,
    OK,
    UNAVAILABLE,
    WARM,
    Alarm,
    Band,
    GpuReader,
    Nvml,
    NvmlError,
    Thresholds,
    card_thresholds,
)

ADDRESS = "0000:01:00.0"


class FakeLib:
    """libnvidia-ml: the same calls, with the same ctypes arguments."""

    def __init__(self, gpus):
        self.gpus, self.calls = gpus, []

    def __getattr__(self, name):
        if not name.startswith("nvml"):
            raise AttributeError(name)

        def call(*args):
            self.calls.append(name)
            return self._answer(name, args)
        return call

    def _answer(self, name, args):
        if name in ("nvmlInit_v2", "nvmlShutdown"):
            return 0
        if name == "nvmlDeviceGetCount_v2":
            args[0]._obj.value = len(self.gpus)
            return 0
        if name == "nvmlDeviceGetHandleByIndex_v2":
            args[1]._obj.value = args[0].value + 1
            return 0
        gpu = self.gpus[args[0].value - 1]
        if name in ("nvmlDeviceGetName", "nvmlDeviceGetUUID"):
            args[1].value = gpu["name" if name.endswith("Name") else "uuid"].encode()
            return 0
        if name == "nvmlDeviceGetPciInfo_v3":
            args[1]._obj.busId = gpu["bus"].encode()
            return 0
        if name == "nvmlDeviceGetTemperatureThreshold":
            value = gpu["limits"].get(args[1].value)
        elif name == "nvmlDeviceGetUtilizationRates":
            if gpu["load"] is None:
                return 3
            args[1]._obj.gpu = gpu["load"]
            return 0
        else:
            value = gpu[{"nvmlDeviceGetTemperature": "temp", "nvmlDeviceGetFanSpeed": "fan"}[name]]
        if value is None:
            return 3  # not supported
        args[-1]._obj.value = value
        return 0


def gpu(number=1, **kw):
    return {"name": f"Card {number}", "uuid": f"GPU-{number}", "bus": f"00000000:{number:02X}:00.0",
            "temp": 45, "fan": 30, "load": 10, "limits": {0: 93, 1: 90, 3: 88}} | kw


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def driver(fake_machine):
    driver_info.SYS_MODULE_VERSION.write_text("620.85.02\n")


def sys_card(address=ADDRESS, status="active", d3=None):
    d = gpu_temp.PCI_DEVICES / address
    (d / "power").mkdir(parents=True, exist_ok=True)
    (d / "vendor").write_text("0x10de\n")
    (d / "class").write_text("0x030000\n")
    (d / "power" / "runtime_status").write_text(status + "\n")
    if d3 is not None:
        p = gpu_temp.PROC_GPUS / address
        p.mkdir(parents=True, exist_ok=True)
        (p / "power").write_text(f"Runtime D3 status:          {d3}\nVideo Memory:               Active\n")


def reader(lib, runner=lambda args: "", clock=None):
    return GpuReader(runner=runner, nvml=lambda: Nvml(lib), clock=clock or Clock())


def no_nvml():
    raise NvmlError("no library")


# ---- thresholds, colours, alarm -------------------------------------------------------


def test_thresholds_from_the_card_or_the_usual_ones():
    assert card_thresholds(88) == Thresholds(75, 83, 86)  # RTX 5080
    assert card_thresholds(None) == Thresholds(75, 85, 90)


@pytest.mark.parametrize("limits, expected", [
    ({3: 88, 1: 90}, 88), ({1: 97}, 97), ({}, None), ({3: 0, 1: 0}, None), ({3: 0, 1: 92}, 92)])
def test_limit_is_the_highest_operating_temperature_or_the_slowdown_one(driver, limits, expected):
    assert reader(FakeLib([gpu(limits=limits)])).read().limit == expected


def test_colours_dont_flicker():
    band, limits = Band(), Thresholds(75, 83, 86)
    temps = [74, 75, 74, 73, 74, 83, 82, 81, 80, 73]
    assert [band.update(t, limits) for t in temps] == [
        NORMAL, WARM, WARM, NORMAL, NORMAL, HOT, HOT, WARM, WARM, NORMAL]
    # New thresholds count at once, without the old colour.
    assert band.update(90, limits) == HOT
    assert band.update(90, Thresholds(91, 95, 99)) == NORMAL
    # "Too hot" below the red threshold is red all the same.
    assert band.update(70, Thresholds(75, 83, 70)) == HOT


def test_alarm_once_then_at_most_every_repeat_and_rearmed_3_degrees_below():
    alarm, plays = Alarm(), []
    for now, temp in [(0, 80), (2, 86), (3, 95), (10, 85), (12, 86), (20, 84), (21, 86), (46, 90), (47, 90),
                      (60, 83), (61, 85), (62, 86), (63, None), (64, 86), (106, 86), (107, 86)]:
        if alarm.due(temp, 86, 45, now):
            plays.append(now)
    assert plays == [2, 47, 62, 107]


# ---- reading ------------------------------------------------------------------------


def test_reads_everything_through_nvml_and_starts_it_once(driver):
    lib = FakeLib([gpu()])
    r = reader(lib)
    first = r.read()
    assert (first.kind, first.temp, first.fan, first.load, first.limit) == (OK, 45, 30, 10, 88)
    assert first.card.label == "GPU 0 - Card 1" and first.cards == (first.card,)
    lib.gpus[0]["temp"] = 50
    assert r.read().temp == 50
    r.close()
    assert lib.calls.count("nvmlInit_v2") == lib.calls.count("nvmlShutdown") == 1
    assert lib.calls.count("nvmlDeviceGetTemperatureThreshold") == 1


def test_no_fan_or_load_is_fine(driver):
    r = reader(FakeLib([gpu(fan=None, load=None)])).read()
    assert (r.kind, r.fan, r.load) == (OK, None, None)


def test_the_chosen_card_is_found_by_uuid(driver):
    lib = FakeLib([gpu(1), gpu(2, temp=60, limits={3: 92})])
    r = reader(lib)
    assert r.read("GPU-2").card.label == "GPU 1 - Card 2" and r.read("GPU-2").limit == 92
    assert r.read("GPU-gone").card.uuid == "GPU-1"
    assert len(r.read(None).cards) == 2
    # The cards change places: still the same one.
    moved = reader(FakeLib(lib.gpus[::-1])).read("GPU-2")
    assert (moved.card.index, moved.temp) == (0, 60)


def test_without_the_driver_nothing_is_asked(fake_machine):
    asked = []
    r = GpuReader(runner=lambda a: asked.append(a) or "", nvml=lambda: asked.append("nvml"))
    assert r.read().kind == UNAVAILABLE and asked == []
    assert not gpu_temp.could_work()


def test_nvidia_smi_only_if_nvml_cant_be_used(driver):
    line = "0, GPU-1, 00000000:01:00.0, 44.87, [N/A], 3, 43, NVIDIA GeForce RTX 5080\n"
    r = GpuReader(runner=lambda args: line, nvml=no_nvml).read()
    assert (r.kind, r.temp, r.fan, r.load, r.limit) == (OK, 45, None, 3, 88)
    assert r.card.name == "NVIDIA GeForce RTX 5080"
    asked = []
    reader(FakeLib([gpu()]), runner=lambda a: asked.append(a) or "").read()
    assert asked == []
    for out in ("", "No devices were found\n", "0, GPU-1, x, [N/A], [N/A], [N/A], [N/A], Card\n"):
        assert GpuReader(runner=lambda args, o=out: o, nvml=no_nvml).read().kind == UNAVAILABLE


def test_a_failed_read_starts_nvml_again_next_time(driver):
    lib = FakeLib([gpu(temp=None)])
    r = reader(lib)
    assert r.read().kind == UNAVAILABLE
    lib.gpus[0]["temp"] = 51
    assert r.read().temp == 51 and lib.calls.count("nvmlInit_v2") == 2


def test_could_work_needs_something_to_ask(driver, fake_machine):
    assert not gpu_temp.could_work()  # the stand-in library doesn't exist
    smi = fake_machine.parent / "bin" / "nvidia-smi"
    smi.write_text("#!/bin/sh\n")
    smi.chmod(0o755)
    assert gpu_temp.could_work()


# ---- laptops ---------------------------------------------------------------------------


def test_a_sleeping_card_is_never_touched(driver):
    sys_card(status="suspended")
    lib = FakeLib([gpu()])
    r = reader(lib, runner=lambda a: pytest.fail("nvidia-smi would wake it"))
    assert r.read().kind == ASLEEP and lib.calls == []  # not even started
    sys_card(status="active")
    assert r.read().temp == 45
    sys_card(status="suspended")
    before = len(lib.calls)
    asleep = r.read()
    assert (asleep.kind, asleep.card.name, asleep.temp) == (ASLEEP, "Card 1", None)
    assert len(lib.calls) == before
    sys_card(status="active")
    assert r.read().kind == OK


@pytest.mark.parametrize("mode, closed", [("fine", 0), ("coarse", 1)])
def test_an_idle_laptop_card_gets_time_to_fall_asleep(driver, mode, closed):
    sys_card(d3=f"Enabled ({mode}-grained)")
    lib, clock = FakeLib([gpu(load=0)]), Clock()
    r = reader(lib, clock=clock)
    assert r.read().temp == 45
    assert lib.calls.count("nvmlShutdown") == closed
    before, lib.gpus[0]["temp"] = len(lib.calls), 46
    for _ in range(3):  # 5, 10 and 15 seconds later: nothing is asked
        clock.now += 5
        assert r.read().temp == 45
    assert len(lib.calls) == before
    clock.now += 5
    assert r.read().temp == 46


@pytest.mark.parametrize("d3, values", [
    ("Enabled (fine-grained)", {"load": 5}), ("Enabled (fine-grained)", {"load": 0, "temp": 80}),
    ("Disabled by default", {"load": 0}), (None, {"load": 0})])
def test_no_pause_if_busy_warm_or_always_on(driver, d3, values):
    sys_card(d3=d3)
    lib, clock = FakeLib([gpu(**values)]), Clock()
    r = reader(lib, clock=clock)
    r.read(None, 75)
    clock.now += 2
    r.read(None, 75)
    assert lib.calls.count("nvmlDeviceGetTemperature") == 2
