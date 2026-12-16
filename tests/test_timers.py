"""Timers use a simulated clock and mocked desktop, including the panel callbacks."""
from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from mouse_keeper import engine, tray, winapi
from mouse_keeper.config import MODE_AWAKE, MODE_FORCE, MODE_SMART, Config
from mouse_keeper.engine import Engine


@pytest.mark.parametrize("minutes", [1, 30, 60, 120, 1440])
def test_run_duration(fake_clock, desktop, minutes):
    e = Engine(Config(auto_stop_enabled=False))
    expected = fake_clock.now + timedelta(minutes=minutes)
    assert e.preview_stop(minutes) == expected
    e.run_for(minutes)
    assert e.active and e.stats.stop_at == expected
    fake_clock.set(expected - timedelta(milliseconds=1))
    e._tick()
    assert "00:00:01 left" in e.countdown()
    fake_clock.set(expected)
    e._tick()
    assert e.stats.stopped_at == expected and e.stats.auto_stopped
    assert not e.active and not desktop.awake and not e.countdown()
    assert e.stats.run_until is None
    e.toggle()
    assert e.stats.stop_at is None


@pytest.mark.parametrize("minutes", [15, 30, 60])
def test_quick_pause_keeps_seconds(fake_clock, desktop, minutes):
    fake_clock.set(datetime(2026, 12, 14, 23, 58, 32))
    e = Engine(Config())
    e.set_active(True)
    e._tick()
    end = e.pause_for(minutes)
    assert end == fake_clock.now + timedelta(minutes=minutes)
    e._tick()
    assert not e.active and not desktop.awake
    assert "Tu " in e.countdown()
    fake_clock.set(end)
    e._tick()
    assert e.active and e.stats.resumed and desktop.awake


@pytest.mark.parametrize("minutes", [0, -5, 1441, False, 1.5])
def test_invalid_duration_keeps_state(minutes):
    e = Engine(Config())
    for action in [e.run_for, e.pause_for]:
        with pytest.raises(ValueError):
            action(minutes)
        assert not e.active and not e.stats.resume_at


def test_earliest_deadline_and_edit(fake_clock, desktop):
    fake_clock.set(datetime(2026, 12, 14, 17, 45))
    e = Engine(Config())
    assert e.preview_stop(60).hour == 18
    e.run_for(60)
    assert e.countdown() == "Stop at 18:00 · 00:15:00 left"
    e.config.auto_stop_enabled = False
    e.auto_stop_changed()
    assert e.stats.stop_at == datetime(2026, 12, 14, 18, 45)
    e.config.auto_stop_enabled = True
    e.config.auto_stop_at = "20:00"
    e.auto_stop_changed()
    assert e.stats.stop_at == datetime(2026, 12, 14, 18, 45)
    e.cancel_limit()
    assert e.active and e.stats.stop_at.hour == 20


def test_break_cannot_bypass_daily_stop(fake_clock, desktop):
    fake_clock.set(datetime(2026, 12, 14, 17, 55))
    e = Engine(Config())
    e.set_active(True)
    e.pause_for(15)
    assert e.countdown() == "Stop at 18:00 · 00:05:00 left"
    fake_clock.advance(minutes=16)
    e._tick()
    assert e.stats.auto_stopped and not e.active and not e.stats.resume_at


@pytest.mark.parametrize("manual", [True, False])
def test_resume_keeps_original_limit(fake_clock, desktop, manual):
    e = Engine(Config())
    e.run_for(30)
    limit = e.stats.stop_at
    e.pause_for(15)
    assert "Resumes at 09:15" in e.countdown()
    if manual:
        e.toggle()
    else:
        fake_clock.advance(minutes=15)
        e._tick()
    assert e.active and e.stats.stop_at == limit
    assert e.stats.resumed != manual
    e.toggle()
    e.toggle()
    assert e.stats.run_until is None


def test_sleep_past_run_and_pause(fake_clock, desktop):
    e = Engine(Config(mode=MODE_FORCE))
    e.run_for(30)
    e.pause_for(15)
    fake_clock.advance(hours=3)
    e._on_resume(10800)
    e._tick()
    assert not desktop.moves and not desktop.awake
    assert e.stats.auto_stopped and not e.stats.resumed


def test_replacing_limit_and_cancel_during_pause(fake_clock, desktop):
    e = Engine(Config(auto_stop_enabled=False))
    e.run_for(60)
    e.run_for(30)
    assert e.stats.stop_at.minute == 30
    e.pause_for(60)
    assert "Stop at" in e.countdown()
    e.cancel_limit()
    assert not e.active and "Resumes at" in e.countdown()
    fake_clock.advance(minutes=60)
    e._tick()
    assert e.active and not e.countdown()


@pytest.mark.parametrize("display", [False, True])
def test_awake_only_never_injects_or_queries_idle(fake_clock, desktop, monkeypatch, display):
    power = Mock(return_value=True)
    monkeypatch.setattr(winapi, "keep_awake", power)
    idle = Mock(return_value=999)
    monkeypatch.setattr(winapi, "get_idle_seconds", idle)
    e = Engine(Config(mode=MODE_AWAKE, keep_display_on=display))
    e.run_for(30)
    e._tick()
    power.assert_called_once_with(display=False)
    e._on_resume(30)
    e._tick()
    assert "moves" not in e.status_text()
    idle.assert_not_called()
    assert not desktop.moves
    desktop.locked = True
    e._tick()
    assert e.state() == "locked" and not e._awake_asserted
    desktop.locked = False
    e.set_mode(MODE_FORCE)
    e._tick()
    assert desktop.moves == [1, -1]
    assert e.config.keep_display_on == display
    e.set_mode(MODE_AWAKE)
    e._tick()
    assert desktop.moves == [1, -1]
    assert e.stats.run_until and e.stats.stop_at.minute == 30


def test_awake_config_round_trip():
    Config(mode=MODE_AWAKE, keep_display_on=False).save()
    c = Config.load()
    assert c.mode == MODE_AWAKE and not c.keep_display_on
    assert not Engine(c).stats.run_until


def test_panel_presets_custom_and_mode(fake_clock, desktop):
    app = tray.App.__new__(tray.App)
    app.config = Config(mode=MODE_SMART)
    app.engine = engine.Engine(app.config)
    app._page = "main"
    app._update = None
    app._pause_time = "13:30"
    app.menu = Mock()
    app._after_change = Mock()
    run = app._preset_row("run_for")
    pause = app._preset_row("pause_for")
    assert [n for _, n in run.options] == [30, 60, 120, 0]
    assert [n for _, n in pause.options] == [15, 30, 60, 0]
    run.on_select(0)
    app._adjust_minutes(7)
    app._custom_items()[-1].action()
    assert "00:37:00" in app._tooltip()
    app._set_mode(MODE_AWAKE)
    assert "60s" not in app._tooltip()
    assert not any(i.on_select == app._set_cadence for i in app._build_items())
    app._set_mode(MODE_SMART)
    assert any(i.on_select == app._set_cadence for i in app._build_items())
    pause.on_select(15)
    assert "Resumes at 09:15" in app._tooltip()
    app._cancel_limit()
    assert app.engine.stats.resume_at and not app.engine.stats.run_until
