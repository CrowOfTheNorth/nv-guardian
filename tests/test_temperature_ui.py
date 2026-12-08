# SPDX-FileCopyrightText: 2026 CrowOfTheNorth
# SPDX-License-Identifier: GPL-3.0-or-later

"""The GPU temperature on the tray icon, its page and its sounds."""

import wave

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QWheelEvent

from conftest import wait_until
from nv_guardian import sounds
from nv_guardian.gpu_temp import ASLEEP, HOT, NORMAL, OK, UNAVAILABLE, WARM, Card, Reading
from nv_guardian.settings import Settings, load_settings, save_settings
from nv_guardian.ui.resources import BADGE_COLOURS, NUMBER_COLOURS, badge_rect, state_icon
from nv_guardian.ui.temp_icon import TempLook, draw, inked, number_path, pixel_sizes
from test_controller import app_env  # noqa: F401 (fixture)

ONE, TWO = Card(0, "RTX 5080", "GPU-1"), Card(1, "RTX 4060", "GPU-2")


def wav(path, seconds=0.1):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * int(8000 * seconds))
    return path


class StandInReader:
    def __init__(self):
        self.reads, self.closed, self.cards, self.limits = [], 0, (ONE,), {"GPU-1": 88, "GPU-2": 92}
        self.temp, self.kind, self.margin = 45, OK, None

    def read(self, uuid=None, quiet_below=0):
        self.reads.append(uuid)
        if self.kind == UNAVAILABLE:
            return Reading()
        card = next((c for c in self.cards if c.uuid == uuid), self.cards[0])
        known = {"card": card, "limit": self.limits[card.uuid], "cards": self.cards}
        if self.kind == ASLEEP:
            return Reading(ASLEEP, **known)
        return Reading(OK, self.temp, fan=30, load=12, margin=self.margin, **known)

    def close(self):
        self.closed += 1


class StandInPlayer(QObject):
    problem = Signal(str)

    def __init__(self):
        super().__init__()
        self.played = []

    def play(self, path, volume, fallback=None):
        self.played.append((path, volume, fallback))

    def stop(self):
        pass


@pytest.fixture
def env(qapp, app_env, fake_machine, tmp_path):  # noqa: F811
    """The whole app with a stand-in card and player. ``set_temp`` waits until it's shown."""
    for name in ("bell", "dialog-warning", "audio-channel-left"):
        wav(fake_machine / "sounds" / "ocean" / "stereo" / f"{name}.wav")
    wav(fake_machine / "sounds" / "ocean" / "stereo" / "long.wav", 4)

    class Env:
        def __init__(self, settings=None):
            if settings is not None:
                save_settings(settings, tmp_path / "settings.json")
            self.reader = StandInReader()
            self.ctl = app_env("up-to-date", temperature_reader=self.reader)[0]
            self.t, self.tray = self.ctl.temperature, self.ctl.tray
            self.page = self.ctl.main.temperature
            self.t.player = StandInPlayer()
            self.now = 1000.0
            self.t._clock = lambda: self.now

        def set_temp(self, temp=None, kind=OK):
            if temp is not None:
                self.reader.temp = temp
            self.reader.kind = kind
            self.poll()

        def poll(self):
            assert wait_until(qapp, lambda: not self.t._pending)
            self.t._tick()
            assert wait_until(qapp, lambda: not self.t._pending)

        def saved(self):
            return load_settings(tmp_path / "settings.json")

    made = []

    def make(settings=None):
        made.append(Env(settings))
        return made[-1]

    yield make
    for e in made:
        e.ctl.stop()


# ---- the icon ---------------------------------------------------------------------------


@pytest.mark.parametrize("px", [16, 20, 22, 24, 28, 32, 33, 44, 48, 64, 96])
@pytest.mark.parametrize("temp", [5, 11, 45, 77, 88, 99, 100, 104])
def test_number_is_tight_in_the_lower_right_corner(qapp, px, temp):
    ink = inked(number_path(px, temp), px)
    assert ink.right() == pytest.approx(px, abs=0.01) and ink.bottom() == pytest.approx(px, abs=0.01)
    assert ink.left() >= -0.01 and ink.top() >= -0.01


def test_only_three_digits_are_smaller(qapp):
    heights = {t: round(number_path(22, t).boundingRect().height(), 1) for t in (44, 47, 100)}
    assert heights[44] == heights[47] > heights[100]


@pytest.mark.parametrize("px", [22, 32])
@pytest.mark.parametrize("state", sorted(BADGE_COLOURS))
def test_dot_is_upper_right_with_a_number_and_lower_right_without(qapp, px, state):
    dot = QColor(BADGE_COLOURS[state])
    upper, lower = badge_rect(px, upper=True).center(), badge_rect(px).center()
    for look in (TempLook(88, HOT), TempLook(88, HOT, dimmed=True), TempLook(100, HOT), TempLook(45)):
        image = draw(px, look, state)
        assert image.pixelColor(int(upper.x()), int(upper.y())) == dot
        assert image.pixelColor(int(lower.x()), int(lower.y())) != dot
        # The number doesn't reach the dot's middle, and the dot is as big as always.
        assert badge_rect(px, upper=True).size() == badge_rect(px).size()
    plain = state_icon(state).pixmap(px, px).toImage()
    assert plain.pixelColor(int(lower.x()), int(lower.y())) == dot


def test_the_shield_isnt_moved_or_shrunk(qapp):
    from nv_guardian.icons import icon_file

    shield = QImage(icon_file(32)).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    image = draw(32, TempLook(45), "ok")
    for y in range(0, 12):
        for x in range(32):
            assert image.pixel(x, y) == shield.pixel(x, y)


def test_colours_and_dimming(qapp):
    def has(image, colour):
        want = QColor(colour)
        return any(image.pixelColor(x, y) == want for x in range(96) for y in range(40, 96))

    for band, colour in NUMBER_COLOURS.items():
        assert has(draw(96, TempLook(88, band), "ok"), colour)
    bright, dim = draw(96, TempLook(88, HOT), "ok"), draw(96, TempLook(88, HOT, True), "ok")
    plain = draw(96, TempLook(88, HOT), "ok")
    assert dim != bright and bright == plain and not has(dim, NUMBER_COLOURS[HOT])


def test_icon_sizes_cover_scaled_screens():
    assert {22, 32, 44, 64} <= set(pixel_sizes())


# ---- on, off, and what's shown ---------------------------------------------------------


def test_off_by_default_reads_nothing_and_leaves_the_tray_alone(env):
    e = env()
    e.poll()
    assert not e.ctl.settings.temp_enabled and e.reader.reads == []
    assert e.tray.icon_cache_key() == state_icon(e.tray.state.kind).cacheKey()
    assert "°C" not in e.tray.tooltip()
    assert e.tray.temperature_action.isVisible() and not e.tray.temperature_action.isChecked()


def test_tray_menu_and_page_are_the_same_setting(env, qapp):
    e = env()
    e.ctl.open_settings()
    assert e.ctl.settings_page.temperature_state.text() == "Off"
    e.tray.temperature_action.trigger()
    e.poll()
    assert e.saved().temp_enabled and e.t.shown_temp() == 45
    assert e.ctl.settings_page.temperature_state.text() == "On"
    e.ctl.settings_page.temperature_button.click()
    assert e.ctl.main.current_page() == "temperature"
    assert e.ctl.main.nav.currentItem().text() == "Settings" and e.ctl.main.nav.currentItem().isSelected()
    assert "GPU temperature" not in e.ctl.main.nav_texts()
    assert e.page.show_temp.isChecked() and e.page.options.isEnabled()
    e.page.show_temp.click()
    assert not e.saved().temp_enabled and not e.tray.temperature_action.isChecked()
    assert e.tray.icon_cache_key() == state_icon(e.tray.state.kind).cacheKey()
    assert not e.page.options.isEnabled()
    e.page.back.click()
    assert e.ctl.main.current_page() == "settings"
    assert e.ctl.settings_page.temperature_state.text() == "Off"


def test_page_reads_only_while_its_open(env):
    e = env()
    e.ctl.open_temperature()
    e.poll()
    assert e.page.now.text() == "45°C" and "RTX 5080" in e.page.details.text()
    assert "Limit: 88°C" in e.page.details.text()
    assert e.t._timer.isActive() and e.t.shown_temp() is None
    e.ctl.open_home()
    e.poll()
    assert not e.t._timer.isActive()


def test_tooltip(env):
    e = env(Settings(temp_enabled=True))
    e.set_temp(61)
    e.set_temp(50)
    assert e.tray.tooltip().endswith("RTX 5080: 50°C\nFan 30%, load 12%\nLimit: 88°C\nHighest this session: 61°C")
    e.set_temp(kind=ASLEEP)
    assert e.tray.tooltip().endswith("\nGPU idle - temperature paused") and "°C" not in e.tray.tooltip()
    assert e.tray.icon_cache_key() == state_icon(e.tray.state.kind).cacheKey()
    e.set_temp(51)
    assert "RTX 5080: 51°C" in e.tray.tooltip()


def test_unavailable_hides_it_and_says_why(env):
    e = env(Settings(temp_enabled=True))
    e.ctl.open_settings()
    e.set_temp(kind=UNAVAILABLE)
    assert not e.tray.temperature_action.isVisible()
    assert not e.ctl.settings_page.temperature_button.isEnabled()
    assert "NVIDIA driver" in e.ctl.settings_page.temperature_note.text()
    assert e.t._timer.interval() == 30_000
    e.ctl.open_temperature()
    assert not e.page.show_temp.isEnabled() and not e.page.options.isEnabled()
    assert "NVIDIA driver" in e.page.details.text()
    e.set_temp(45)
    assert e.tray.temperature_action.isVisible() and e.page.show_temp.isEnabled()
    assert e.t._timer.interval() == 5_000
    assert e.saved().temp_enabled  # the choice itself wasn't touched


def test_icon_is_drawn_only_if_something_changed(env, monkeypatch):
    from nv_guardian.ui import tray

    e = env(Settings(temp_enabled=True))
    drawn, real = [], tray.temperature_icon
    monkeypatch.setattr(tray, "temperature_icon", lambda *a: drawn.append(a) or real(*a))
    e.set_temp(50)
    e.poll()
    e.ctl.update_tray()
    assert len(drawn) == 1
    e.set_temp(51)
    assert len(drawn) == 2
    e.set_temp(90)
    for _ in range(6):  # blinking goes back and forth between two
        e.t._blink()
    assert [look.dimmed for look, _state in drawn[2:]] == [False, True]


def test_blinking(env, qapp):
    e = env(Settings(temp_enabled=True))
    e.set_temp(85)
    assert not e.t.is_blinking() and e.tray._temperature == TempLook(85, HOT)
    e.set_temp(86)  # 88 - 2
    assert e.t.is_blinking() and e.t._blink_timer.interval() == 500
    seen = set()
    assert wait_until(qapp, lambda: seen.add(e.tray._temperature) or len(seen) == 2)
    assert seen == {TempLook(86, HOT), TempLook(86, HOT, True)}
    e.set_temp(85)
    assert not e.t.is_blinking() and e.tray._temperature == TempLook(85, HOT)
    e.set_temp(90)
    e.ctl.open_temperature()
    e.page.blink.click()
    assert not e.t.is_blinking() and not e.tray._temperature.dimmed
    e.page.blink.click()
    assert e.t.is_blinking()
    e.tray.temperature_action.trigger()
    assert not e.t.is_blinking() and e.tray._temperature is None


# ---- the page's settings -------------------------------------------------------------------


def test_thresholds_from_the_card_changed_and_reset(env):
    e = env(Settings(temp_enabled=True))
    e.ctl.open_temperature()
    e.poll()
    assert (e.page.yellow.value(), e.page.red.value(), e.page.alert.value()) == (75, 83, 86)
    assert not e.page.reset.isEnabled() and "88°C" in e.page.reset_note.text()
    e.set_temp(70)
    assert e.tray._temperature.band == NORMAL
    e.page.yellow.setValue(70)
    assert e.tray._temperature.band == WARM  # at once
    e.page.alert.setValue(95)
    s = e.saved()
    assert (s.temp_yellow, s.temp_red, s.temp_alert) == (70, 0, 95)  # 0: still the card's
    e.page.reset.click()
    assert (e.page.yellow.value(), e.page.alert.value()) == (75, 86) and e.saved().temp_alert == 0
    assert e.tray._temperature.band == NORMAL


def test_the_cards_margin_drives_everything_but_own_temperatures(env):
    e = env(Settings(temp_enabled=True, temp_sound_enabled=True))

    def at(margin):
        e.reader.margin = margin
        e.set_temp(80)  # the number stays the temperature
        return e.tray._temperature.band, e.t.is_blinking(), len(e.t.player.played)

    assert [at(m) for m in (14, 13, 5, 3, 2, 3, 4, 2, 5, 2)] == [
        (NORMAL, False, 0), (WARM, False, 0), (HOT, False, 0), (HOT, False, 0), (HOT, True, 1),
        (HOT, False, 1), (HOT, False, 1), (HOT, True, 1), (HOT, False, 1), (HOT, True, 2)]
    assert e.tray._temperature.temp == 80
    e.ctl.open_temperature()
    e.page.alert.setValue(95)
    assert at(0)[1] is False  # 80 is below 95


def test_polling_interval_applies_at_once(env):
    e = env(Settings(temp_enabled=True))
    e.ctl.open_temperature()
    e.poll()
    assert (e.page.poll.minimum(), e.page.poll.maximum()) == (2, 10)
    e.page.poll.setValue(2)
    assert e.t._timer.interval() == 2000 and e.saved().temp_poll_seconds == 2


def test_a_poll_doesnt_undo_what_is_being_typed(env):
    e = env(Settings(temp_enabled=True))
    e.ctl.open_temperature()
    e.poll()
    e.page.alert.lineEdit().setText("9")
    e.poll()
    assert e.page.alert.lineEdit().text() == "9°C" and e.saved().temp_alert == 0


def test_gpu_selector_only_with_more_than_one(env):
    e = env(Settings(temp_enabled=True, temp_alert=95))
    e.ctl.open_temperature()
    e.poll()
    assert e.page.gpu_row.isHidden()
    e.reader.cards = (ONE, TWO)
    e.poll()
    assert not e.page.gpu_row.isHidden()
    assert [e.page.gpu.itemText(i) for i in range(2)] == ["GPU 0 - RTX 5080", "GPU 1 - RTX 4060"]
    e.page.gpu.setCurrentIndex(1)
    e.page.gpu.activated.emit(1)
    e.poll()
    assert e.saved().temp_gpu == "GPU-2" and e.reader.reads[-1] == "GPU-2"
    assert e.page.alert.value() == 90 and e.page.gpu.currentIndex() == 1  # 92 - 2, not 95
    e.reader.cards = (ONE,)  # taken out: the first one, and the choice is kept
    e.poll()
    assert e.t.reading.card == ONE and e.saved().temp_gpu == "GPU-2"


def test_the_mouse_wheel_scrolls_the_page_and_changes_nothing(env, qapp):
    e = env(Settings(temp_enabled=True))
    e.ctl.open_temperature()
    e.poll()
    for widget in (e.page.alert, e.page.sound, e.page.volume):
        event = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                            Qt.ScrollPhase.NoScrollPhase, False)
        widget.clearFocus()
        assert event.type() == QEvent.Type.Wheel
        qapp.sendEvent(widget, event)
    assert e.page.alert.value() == 86 and e.page.volume.value() == 80 and e.t.player.played == []


def test_broken_settings_are_brought_into_range():
    s = Settings.from_dict({"temp_poll_seconds": 0, "temp_repeat_seconds": 9999, "temp_volume": -5,
                            "temp_alert": 5, "temp_yellow": 0, "temp_blink": "no"})
    assert (s.temp_poll_seconds, s.temp_repeat_seconds, s.temp_volume) == (2, 120, 0)
    assert (s.temp_alert, s.temp_yellow, s.temp_blink) == (40, 0, True)


# ---- sounds ------------------------------------------------------------------------------------


def test_sound_plays_once_then_repeats(env, fake_machine):
    e = env(Settings(temp_enabled=True))
    e.set_temp(90)
    assert e.t.player.played == []  # off by default
    e.ctl.open_temperature()
    e.page.sound_on.click()
    default = fake_machine / "sounds" / "ocean" / "stereo" / "dialog-warning.wav"
    assert e.t.player.played == [(default, 80, default)]
    for _ in range(4):
        e.t._blink()
    e.poll()
    e.now += 44
    e.poll()
    assert len(e.t.player.played) == 1
    e.now += 1
    e.poll()
    assert len(e.t.player.played) == 2
    e.set_temp(84)
    e.set_temp(86)
    assert len(e.t.player.played) == 2
    e.set_temp(83)
    e.set_temp(86)
    assert len(e.t.player.played) == 3


def test_sound_list(env, fake_machine):
    e = env(Settings(temp_enabled=True, temp_sound_enabled=True))
    e.ctl.open_temperature()
    texts = [e.page.sound.itemText(i) for i in range(e.page.sound.count()) if e.page.sound.itemText(i)]
    assert texts == ["Bell", "Dialog warning", "Custom…"]  # no speaker test, nothing long
    assert e.page.sound.currentText() == "Dialog warning"
    e.page.sound.setCurrentIndex(0)
    e.page.sound.activated.emit(0)
    assert e.saved().temp_sound == "theme:bell" and e.t.player.played[-1][0].name == "bell.wav"
    e.page.test.click()
    assert len(e.t.player.played) == 2
    e.page.volume.setValue(30)
    e.page.test.click()
    assert e.t.player.played[-1][1] == 30 and e.saved().temp_volume == 30


def test_custom_sound_is_copied_and_a_missing_one_is_replaced(env, tmp_path):
    e = env(Settings(temp_enabled=True, temp_sound_enabled=True))
    e.ctl.open_temperature()
    asked = []
    e.t._dialog = type("Dialog", (), {"open": lambda self: asked.append(1)})()
    last = e.page.sound.count() - 1
    e.page.sound.setCurrentIndex(last)
    e.page.sound.activated.emit(last)
    assert asked == [1] and e.page.sound.currentText() == "Dialog warning"  # until a file is picked
    mine = wav(tmp_path / "music" / "My alarm.wav")
    e.t.add_file(str(mine))
    copy = tmp_path / "sounds" / "My alarm.wav"
    assert copy.read_bytes() == mine.read_bytes() and e.saved().temp_sound == "own:My alarm.wav"
    assert e.page.sound.currentText() == "My alarm.wav" and e.t.player.played[-1][0] == copy
    assert copy in e.ctl.user_file_targets()[0]  # goes with the uninstall
    e.t._dialog = None
    copy.unlink()
    e.page.test.click()
    path, _volume, fallback = e.t.player.played[-1]
    assert path is None and fallback.name == "dialog-warning.wav"
    (tmp_path / "x.mp3").write_bytes(b"x")
    e.t.add_file(str(tmp_path / "x.mp3"))
    assert ".flac" in e.page.sound_problem.text() and e.saved().temp_sound == "own:My alarm.wav"


def test_nothing_of_the_file_dialog_outlives_an_uninstall(env, fake_machine):
    """KDE's dialog writes its file when it's deleted, at the latest when the app ends."""
    e = env(Settings(temp_enabled=True, temp_sound_enabled=True))
    e.t._pick_file()
    dialog, gone = e.t._dialog, []
    dialog.destroyed.connect(lambda: gone.append(1))
    dialog.reject()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert gone == [1] and e.t._dialog is None
    e.ctl.backend.fake = False
    assert fake_machine.parent / "state" / "NV Guardianstaterc" in e.ctl.user_file_targets()[0]


def test_two_different_files_with_one_name(tmp_path):
    folder = tmp_path / "sounds"
    a, b = wav(tmp_path / "a" / "x.wav"), wav(tmp_path / "b" / "x.wav", 0.2)
    assert [sounds.add_own(f, folder).path.name for f in (a, b, a, b)] == [
        "x.wav", "x (2).wav", "x.wav", "x (2).wav"]


def test_the_desktops_sound_theme(fake_machine, tmp_path, monkeypatch):
    wav(fake_machine / "sounds" / "ocean" / "bell.wav")
    wav(fake_machine / "sounds" / "oxygen" / "gong.wav")
    assert [s.label for s in sounds.theme_sounds()] == ["Bell"]
    config = fake_machine.parent / "config" / "kdeglobals"
    config.write_text("[Icons]\nTheme=breeze\n\n[Sounds]\nTheme=oxygen\n")
    assert [s.label for s in sounds.theme_sounds()] == ["Gong"]
    for gone in ("gone", "../ocean", ""):
        config.write_text(f"[Sounds]\nTheme={gone}\n")
        assert [s.label for s in sounds.theme_sounds()] == ["Bell"]


@pytest.fixture
def pw_play(fake_machine, tmp_path):
    """A stand-in: writes down its arguments; "bad" files fail, "long" ones go on forever."""
    program = fake_machine.parent / "bin" / "pw-play"
    record = tmp_path / "played"
    program.write_text(f'#!/usr/bin/bash\necho "$*" >> "{record}"\n'
                       'case "$*" in *bad*) exit 1;; *long*) while :; do read -rt 0.1 <> <(:); done;; esac\n')
    program.chmod(0o755)
    return lambda: record.read_text().splitlines() if record.exists() else []


def test_player(qapp, pw_play, tmp_path, fake_machine):
    from nv_guardian.ui.sound_player import NO_PLAYER, NOT_PLAYED, USED_DEFAULT, SoundPlayer

    player, said = SoundPlayer(), []
    player.problem.connect(said.append)
    good, bad, long = (wav(tmp_path / f"{n}.wav") for n in ("good", "bad", "long"))

    def play(*args):
        player.play(*args)
        assert wait_until(qapp, lambda: not player.is_playing())

    play(good, 50, good)
    assert pw_play()[-1] == (f"--media-role Notification -P {{ state.restore-props=false }} "
                             f"--volume 0.1250 {good}")
    assert said[-1] == ""
    play(bad, 50, good)
    assert [line.split("/")[-1] for line in pw_play()[-2:]] == ["bad.wav", "good.wav"]
    assert said[-1] == USED_DEFAULT
    play(tmp_path / "missing.wav", 50, good)
    assert pw_play()[-1].endswith("good.wav") and said[-1] == USED_DEFAULT
    play(None, 50, bad)  # nothing works: no endless loop
    assert said[-1] == NOT_PLAYED
    player._cap.setInterval(300)
    count = len(pw_play())
    play(long, 50, good)  # cut off, which isn't a failure
    assert len(pw_play()) == count + 1 and said[-1] == ""
    (fake_machine.parent / "bin" / "pw-play").unlink()
    play(good, 50, good)
    assert said[-1] == NO_PLAYER
    player.stop()


def test_no_reading_gets_lost(env):
    e = env(Settings(temp_enabled=True))
    e.poll()
    before = len(e.reader.reads)
    for number in range(300):
        e.set_temp(30 + number % 50)
        assert e.t.reading.temp == 30 + number % 50
    assert len(e.reader.reads) >= before + 300  # its own timer may add one


def test_a_card_that_never_answers_doesnt_block_quitting(env, monkeypatch):
    import threading

    from nv_guardian.ui import temperature

    monkeypatch.setattr(temperature, "STOP_SECONDS", 0.2)
    e, stuck = env(Settings(temp_enabled=True)), threading.Event()
    e.poll()
    e.reader.read = lambda *a: stuck.wait(20) and Reading()
    e.t._tick()
    e.ctl.stop()
    assert e.reader.closed == 0
    stuck.set()


def test_quitting_closes_the_reader(env):
    e = env(Settings(temp_enabled=True))
    e.poll()
    e.ctl.stop()
    e.ctl.stop()
    assert e.reader.closed == 1 and not e.t._timer.isActive()


# ---- "Test alert" ------------------------------------------------------------------------------


@pytest.fixture
def sim(env):
    """The page is open, the real card is at 45°C, the sound is on, and 45°C is simulated."""
    e = env(Settings(temp_enabled=True, temp_sound_enabled=True))
    e.ctl.open_temperature()
    e.poll()
    e.page.simulate.click()
    assert e.t.simulated == 45
    return e


def is_real(e, qapp, temp=45):
    """Back to the real one, at once and everywhere."""
    assert e.t.simulated is None and not e.t.is_blinking()
    assert e.tray._temperature == TempLook(temp) and not e.tray.tooltip().startswith("TEST")
    reads = len(e.reader.reads)
    return wait_until(qapp, lambda: not e.t._pending) and reads > 0


def test_simulation_drives_icon_colours_blinking_and_sound(sim, qapp):
    e = sim
    assert (e.page.simulated.minimum(), e.page.simulated.maximum()) == (30, 110)
    for temp, band in ((74, NORMAL), (75, WARM), (83, HOT)):  # the card's own limits
        e.page.simulated.setValue(temp)
        assert e.tray._temperature == TempLook(temp, band) and not e.t.is_blinking()
    assert e.t.player.played == []
    e.page.simulated.setValue(86)
    assert e.t.is_blinking() and len(e.t.player.played) == 1
    for banner in (e.page.banner, e.page.test_banner):
        assert banner.text() == "Simulating 86°C - the real temperature is paused." and not banner.isHidden()
    assert e.page.now.text() == "86°C (simulated)"
    assert e.tray.tooltip().startswith("TEST - simulated temperature\nNV Guardian")
    assert e.tray.tooltip().endswith("RTX 5080: 86°C")
    # The sound's usual rules, and the card isn't read meanwhile.
    reads = len(e.reader.reads)
    e.poll()
    e.now += 45
    e.poll()
    assert len(e.t.player.played) == 2 and len(e.reader.reads) == reads
    for temp, played in ((84, 2), (90, 2), (83, 2), (86, 3)):
        e.page.simulated.setValue(temp)
        assert len(e.t.player.played) == played
    e.page.simulate.click()
    assert is_real(e, qapp) and len(e.reader.reads) == reads + 1
    assert e.page.banner.isHidden() and e.page.test_banner.isHidden() and e.page.now.text() == "45°C"
    assert "Highest this session: 45°C" in e.tray.tooltip()


def test_simulation_goes_on_while_minimized(sim, qapp):
    e = sim
    e.page.simulated.setValue(90)
    e.ctl.main.showMinimized()
    qapp.processEvents()
    e.now += 45
    e.t._timer.timeout.emit()
    assert e.ctl.main.isMinimized() and e.t.simulated == 90 and e.t.is_blinking()
    assert len(e.t.player.played) == 2 and e.t._timer.isActive()
    e.ctl.main.showNormal()
    assert e.t.simulated == 90


@pytest.mark.parametrize("how", ["back", "sidebar", "close", "switch off", "tray menu"])
def test_simulation_ends(sim, qapp, how):
    e = sim
    e.page.simulated.setValue(90)
    reads = len(e.reader.reads)
    {"back": e.page.back.click, "sidebar": lambda: e.ctl.main.page_requested.emit("home"),
     "close": e.ctl.main.close, "switch off": e.page.show_temp.click,
     "tray menu": e.tray.temperature_action.trigger}[how]()
    if how in ("switch off", "tray menu"):
        assert e.t.simulated is None and e.tray._temperature is None
        assert not e.page.test_box.isEnabled() and not e.page.simulate.isChecked()
    else:
        assert is_real(e, qapp) and len(e.reader.reads) > reads
    assert not e.tray.tooltip().startswith("TEST")
    if how != "tray menu" and how != "switch off":
        e.ctl.open_temperature()
        assert not e.page.simulate.isChecked() and e.page.banner.isHidden()


def test_quitting_ends_the_simulation_and_nothing_of_it_is_saved(sim, tmp_path):
    e = sim
    e.page.simulated.setValue(99)
    e.ctl.stop()
    assert e.t.simulated is None and not e.t.is_blinking()
    text = (tmp_path / "settings.json").read_text()
    assert "99" not in [v.strip(" ,") for line in text.splitlines() for v in line.split(":")[1:]]
    assert "simul" not in text


def test_simulation_needs_the_feature(env):
    e = env()
    e.ctl.open_temperature()
    e.poll()
    assert not e.page.test_box.isEnabled() and "first turn on" in e.page.test_note.text()
    e.t.simulate(90)
    assert e.t.simulated is None
    e.page.show_temp.click()
    assert e.page.test_box.isEnabled() and "first turn on" not in e.page.test_note.text()


def test_another_cards_limits_while_simulating(sim, qapp):
    e = sim
    e.reader.cards = (ONE, TWO)
    e.page.simulated.setValue(87)
    assert e.t.is_blinking()
    e.t._choose_gpu("GPU-2")  # 92°C: too hot from 90
    assert wait_until(qapp, lambda: not e.t._pending and e.t.reading.card == TWO)
    assert e.t.simulated == 87 and not e.t.is_blinking() and e.page.alert.value() == 90


def test_a_test_doesnt_use_up_the_real_alarm(sim, qapp):
    e = sim
    e.page.simulated.setValue(90)
    assert len(e.t.player.played) == 1
    e.reader.temp = 90
    e.page.simulate.click()
    assert wait_until(qapp, lambda: e.t.reading.temp == 90 and not e.t._pending)
    assert len(e.t.player.played) == 2


def test_there_is_no_debug_option():
    from nv_guardian.app import parse_args

    with pytest.raises(SystemExit):
        parse_args(["--debug-temp"])
