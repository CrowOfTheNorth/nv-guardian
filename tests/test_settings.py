# SPDX-FileCopyrightText: 2026 NV Guardian contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Skip / snooze rules, persistence and autostart."""

from datetime import datetime, timedelta, timezone

from nvidia_guardian.settings import (
    Settings,
    autostart_enabled,
    autostart_path,
    load_settings,
    save_settings,
    set_autostart,
    settings_path,
)

KEY = ("625.12.04", "7.4.2-200.fc45.x86_64")
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def test_defaults_prompt():
    s = Settings()
    assert s.should_prompt(KEY, NOW)
    assert not s.should_prompt(None, NOW)


def test_skip_only_that_update():
    s = Settings()
    s.skip(KEY)
    assert s.is_skipped(KEY) and not s.should_prompt(KEY, NOW)
    # newer driver, or same driver with a newer kernel: prompt again
    assert s.should_prompt(("625.20.01", KEY[1]), NOW)
    assert s.should_prompt((KEY[0], "7.4.5-200.fc45.x86_64"), NOW)
    s.clear_skip()
    assert s.should_prompt(KEY, NOW)


def test_snooze_expires():
    s = Settings()
    s.snooze(KEY, 3, now=NOW)
    assert s.is_snoozed(KEY, NOW + timedelta(days=2, hours=23))
    assert not s.should_prompt(KEY, NOW + timedelta(days=1))
    assert s.should_prompt(KEY, NOW + timedelta(days=3, seconds=1))


def test_snooze_does_not_hide_a_newer_update():
    s = Settings()
    s.snooze(KEY, 7, now=NOW)
    assert s.should_prompt(("626.01.02", KEY[1]), NOW)


def test_notifications_off():
    s = Settings(notifications_enabled=False)
    assert not s.should_prompt(KEY, NOW)


def test_bad_snooze_values():
    s = Settings(snooze_until="garbage", snoozed_driver=KEY[0], snoozed_kernel=KEY[1])
    assert not s.is_snoozed(KEY, NOW)
    try:
        s.snooze(KEY, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("snooze(0) must fail")


def test_xdg_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert settings_path() == tmp_path / "nvidia-guardian" / "settings.json"
    assert autostart_path() == tmp_path / "autostart" / "nvidia-guardian.desktop"
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative/ignored")
    assert settings_path().is_absolute()


def test_round_trip(tmp_path):
    path = tmp_path / "s" / "settings.json"
    s = Settings(default_snooze_days=7, notifications_enabled=False)
    s.skip(KEY)
    s.snooze(KEY, 1, now=NOW)
    save_settings(s, path)
    assert load_settings(path) == s


def test_corrupt_settings_fall_back(tmp_path):
    path = tmp_path / "settings.json"
    assert load_settings(path) == Settings()
    path.write_text("{oops")
    assert load_settings(path) == Settings()
    path.write_text('{"default_snooze_days": 5, "notifications_enabled": "no", "skipped_driver": 3}')
    s = load_settings(path)
    assert s.default_snooze_days == 1 and s.notifications_enabled is True and s.skipped_driver is None


def test_autostart_toggle(tmp_path):
    path = tmp_path / "autostart" / "nvidia-guardian.desktop"
    assert not autostart_enabled(path)
    set_autostart(True, path, exec_line="nvidia-guardian")
    text = path.read_text()
    assert "[Desktop Entry]" in text and "Exec=nvidia-guardian\n" in text and "Type=Application" in text
    assert autostart_enabled(path)
    set_autostart(False, path)
    assert not autostart_enabled(path)
    set_autostart(False, path)  # already off: no error


def test_autostart_default_command_runs_this_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    path = tmp_path / "a.desktop"
    set_autostart(True, path)
    exec_line = next(l for l in path.read_text().splitlines() if l.startswith("Exec="))
    assert "-m nvidia_guardian" in exec_line and "PYTHONPATH=" in exec_line
