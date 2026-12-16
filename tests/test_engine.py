from datetime import datetime

from mouse_keeper.config import Config
from mouse_keeper.engine import Engine


def make_engine(**cfg) -> Engine:
    c = Config()
    for k, v in cfg.items():
        setattr(c, k, v)
    return Engine(c)


def test_auto_stop_at_the_set_time(fake_clock, desktop):
    e = make_engine(auto_stop_at="18:00")
    e.set_active(True)
    assert e.stats.stop_at == datetime(2026, 12, 14, 18, 0)
    fake_clock.set(datetime(2026, 12, 14, 17, 59))
    e._tick()
    assert e.active
    fake_clock.set(datetime(2026, 12, 14, 18, 0))
    e._tick()
    assert not e.active and e.stats.auto_stopped
    assert e.state_text() == "Auto-stopped"
    assert not desktop.awake


def test_started_after_the_stop_time_runs_until_tomorrow(fake_clock, desktop):
    fake_clock.set(datetime(2026, 12, 14, 20, 0))
    e = make_engine(auto_stop_at="18:00")
    e.set_active(True)
    assert e.stats.stop_at == datetime(2026, 12, 15, 18, 0)


def test_auto_stop_off(fake_clock, desktop):
    e = make_engine(auto_stop_enabled=False)
    e.set_active(True)
    assert e.stats.stop_at is None
    fake_clock.advance(days=3)
    e._tick()
    assert e.active


def test_changing_the_time_while_running_reaims(fake_clock, desktop):
    e = make_engine(auto_stop_at="18:00")
    e.set_active(True)
    e.config.auto_stop_at = "17:00"
    e.auto_stop_changed()
    assert e.stats.stop_at == datetime(2026, 12, 14, 17, 0)
    e.config.auto_stop_enabled = False
    e.auto_stop_changed()
    assert e.stats.stop_at is None


def test_waking_after_the_stop_time_stops_at_once(fake_clock, desktop):
    e = make_engine(auto_stop_at="18:00")
    e.set_active(True)
    fake_clock.set(datetime(2026, 12, 15, 8, 0))          # slept through the evening
    e._tick()
    assert not e.active and e.stats.auto_stopped


def test_restarting_after_auto_stop_clears_it(fake_clock, desktop):
    e = make_engine(auto_stop_at="18:00")
    e.set_active(True)
    fake_clock.set(datetime(2026, 12, 14, 18, 5))
    e._tick()
    e.set_active(True)
    assert e.active and not e.stats.auto_stopped
    assert e.stats.stop_at == datetime(2026, 12, 15, 18, 0)


def test_pause_until_resumes_and_flags_it(fake_clock, desktop):
    e = make_engine()
    e.set_active(True)
    fake_clock.set(datetime(2026, 12, 14, 12, 0))
    e.pause_until(datetime(2026, 12, 14, 13, 30))
    assert not e.active and e.stats.resume_at is not None
    assert e.status_text() == "Resumes at 13:30"
    fake_clock.set(datetime(2026, 12, 14, 13, 29))
    e._tick()
    assert not e.active
    fake_clock.set(datetime(2026, 12, 14, 13, 30))
    e._tick()
    assert e.active and e.stats.resumed and e.stats.resume_at is None


def test_resume_on_another_day_shows_the_weekday(fake_clock, desktop):
    e = make_engine()
    e.pause_until(datetime(2026, 12, 15, 9, 0))
    assert e.status_text() == "Resumes at Tu 09:00"


def test_manual_start_cancels_a_timed_pause(fake_clock, desktop):
    e = make_engine()
    e.pause_until(datetime(2026, 12, 14, 13, 30))
    e.set_active(True)
    assert e.stats.resume_at is None
    e.set_active(False)
    fake_clock.set(datetime(2026, 12, 14, 14, 0))
    e._tick()
    assert not e.active


def test_auto_stop_before_a_resume_does_not_cancel_it(fake_clock, desktop):
    # Paused at 17:30 until 19:00 with auto-stop at 18:00: the pause is not a
    # run, so nothing to stop; it resumes at 19:00 as asked.
    fake_clock.set(datetime(2026, 12, 14, 17, 30))
    e = make_engine(auto_stop_at="18:00")
    e.set_active(True)
    e.pause_until(datetime(2026, 12, 14, 19, 0))
    fake_clock.set(datetime(2026, 12, 14, 19, 0))
    e._tick()
    assert e.active
    assert e.stats.stop_at == datetime(2026, 12, 15, 18, 0)


def test_smart_mode_moves_only_when_idle(fake_clock, desktop):
    e = make_engine(mode="smart", idle_threshold_sec=60, move_pixels=1)
    e.set_active(True)
    desktop.idle = 5
    e._tick()
    assert desktop.moves == []
    desktop.idle = 61
    e._tick()
    assert desktop.moves == [1, -1]                        # out and straight back
    assert e.stats.jiggles == 1


def test_always_mode_moves_on_the_interval(fake_clock, desktop):
    e = make_engine(mode="force", interval_sec=45)
    e.set_active(True)
    e._tick()                                              # first move right away
    e._tick()                                              # too soon for another
    assert e.stats.jiggles == 1


def test_locked_session_blocks_injection(fake_clock, desktop):
    e = make_engine(mode="force")
    e.set_active(True)
    desktop.locked = True
    e._tick()
    assert e.state() == "locked" and desktop.moves == []
    desktop.locked = False
    e._tick()
    assert e.state() == "running" and desktop.moves


def test_start_active_setting(fake_clock, desktop):
    e = make_engine(start_active=False)
    e.start()
    try:
        assert not e.active
    finally:
        e.shutdown()
