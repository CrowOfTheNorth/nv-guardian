# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

from nvidia_guardian.driver_info import (
    UNKNOWN_GPU,
    UNKNOWN_VERSION,
    detect,
    gpu_model_from_lspci,
    query_nvidia_smi,
    read_loaded_driver_version,
    run_command,
)

LSPCI = (
    "00:02.0 Host bridge: Advanced Micro Devices, Inc. [AMD] Device 14d8\n"
    "01:00.0 VGA compatible controller: NVIDIA Corporation GB203 [GeForce RTX 5080] (rev a1)\n"
    "01:00.1 Audio device: NVIDIA Corporation GB203 High Definition Audio Controller (rev a1)\n"
)


def fake_runner(outputs):
    def run(args):
        return outputs.get(args[0], "")
    return run


def sys_file(tmp_path, text):
    path = tmp_path / "version"
    path.write_text(text)
    return path


def test_sysfs_version_preferred_over_nvidia_smi(tmp_path):
    runner = fake_runner({"nvidia-smi": "NVIDIA GeForce RTX 5080, 999.1.1"})
    info = detect(runner, sys_file(tmp_path, "620.85.02\n"))
    assert info.installed_version == "620.85.02"
    assert info.gpu_model == "NVIDIA GeForce RTX 5080"


def test_nvidia_smi_used_when_module_not_loaded(tmp_path):
    runner = fake_runner({"nvidia-smi": "NVIDIA GeForce RTX 5080, 620.85.02"})
    info = detect(runner, tmp_path / "missing")
    assert info.installed_version == "620.85.02"


def test_lspci_fallback_for_model(tmp_path):
    runner = fake_runner({"lspci": LSPCI})
    info = detect(runner, sys_file(tmp_path, "620.85.02"))
    assert info.gpu_model == "NVIDIA Corporation GB203 [GeForce RTX 5080] (rev a1)"
    assert info.installed_version == "620.85.02"


def test_nothing_detected(tmp_path):
    info = detect(fake_runner({}), tmp_path / "missing")
    assert info.gpu_model == UNKNOWN_GPU
    assert info.installed_version == UNKNOWN_VERSION


def test_garbage_sysfs_is_ignored(tmp_path):
    assert read_loaded_driver_version(sys_file(tmp_path, "not-a-version")) is None


def test_nvidia_smi_multiple_gpus():
    out = "NVIDIA GeForce RTX 5080, 620.85.02\nNVIDIA GeForce RTX 3060, 620.85.02"
    assert query_nvidia_smi(fake_runner({"nvidia-smi": out})) == [
        ("NVIDIA GeForce RTX 5080", "620.85.02"),
        ("NVIDIA GeForce RTX 3060", "620.85.02"),
    ]


def test_lspci_without_nvidia():
    assert gpu_model_from_lspci(fake_runner({"lspci": "00:02.0 VGA compatible controller: AMD"})) is None


def test_run_command_missing_binary_returns_empty():
    assert run_command(["definitely-not-a-real-binary-ng"]) == ""
