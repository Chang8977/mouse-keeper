from datetime import datetime
from unittest.mock import Mock

import pytest

from mouse_keeper import clock, engine, tray, updates, winapi
from mouse_keeper.config import Config, config_path


@pytest.mark.parametrize("payload,field,expected", [
    (b'{"language":[]}', "language", "auto"),
    (b'\xff', "mode", "smart"),
    (b'{"interval_sec":1e999}', "interval_sec", 45),
    (b'{"check_updates":"false"}', "check_updates", False),
])
def test_config_recovery(tmp_path, monkeypatch, payload, field, expected):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    assert getattr(Config.load(), field) == expected


def test_quit_when_disk_unwritable():
    app = tray.App.__new__(tray.App)
    app.config = Mock()
    app._stop_hotkey = Mock()
    app._notify = Mock()
    app._log = Mock()
    app.updater = Mock()
    app.engine = Mock()
    app.menu = Mock()
    app._desktop_pet = Mock()
    app.tray = Mock()
    app.root = Mock()
    app._quitting = False
    app.config.save.side_effect = PermissionError("read only")
    tray.App._quit(app)
    app._notify.assert_called_once()
    app._desktop_pet.close.assert_called_once()
    app.tray.close.assert_called_once()
    app.root.quit.assert_called_once()


def test_update_checker_can_join(monkeypatch):
    monkeypatch.setattr(updates, "fetch_latest", lambda: None)
    checker = updates.UpdateChecker(lambda: False, Mock())
    checker.start()
    checker.stop()
    checker.join(timeout=2)
    assert not checker.is_alive()


def test_sleep_covers_both_resume_and_stop(monkeypatch):
    clock = Mock()
    desk = Mock()
    desk.is_session_locked.return_value = False
    desk.get_idle_seconds.return_value = 0
    monkeypatch.setattr(engine, "datetime", clock)
    monkeypatch.setattr(engine, "winapi", desk)
    clock.now.return_value = datetime(2026, 12, 14, 12)
    e = engine.Engine(Config(auto_stop_at="18:00", auto_stop_enabled=True))
    e.set_active(True)
    e.pause_until(datetime(2026, 12, 14, 13, 30))
    clock.now.return_value = datetime(2026, 12, 14, 19)
    e._tick()
    assert not e.active, e.stats.stop_at
    desk.send_mouse_move.assert_not_called()


def test_no_reverse_if_first_move_failed(monkeypatch):
    desk = Mock()
    desk.send_mouse_move.return_value = False
    desk.get_cursor_pos.return_value = (100, 100)
    monkeypatch.setattr(engine, "winapi", desk)
    monkeypatch.setattr(engine, "JIGGLE_GAP_SEC", 0)
    e = engine.Engine(Config())
    e.set_active(True)
    e._jiggle()
    assert desk.send_mouse_move.call_count == 1
    assert e.stats.jiggles == 0


@pytest.mark.parametrize("hour,enabled,active", [(17, True, True), (18, True, False),
                                                 (19, False, True)])
def test_wake_at_stop_boundary(fake_clock, desktop, hour, enabled, active):
    e = engine.Engine(Config())
    e.pause_until(datetime(2026, 12, 14, 13, 30))
    e.config.auto_stop_enabled = enabled
    e.auto_stop_changed()
    fake_clock.set(datetime(2026, 12, 14, hour))
    e._on_resume(3600)
    e._tick()
    assert e.active == active
    assert e.stats.resumed == active
    assert desktop.awake == active


def test_power_tracks_setting_and_lock(fake_clock, desktop):
    e = engine.Engine(Config(keep_display_on=False))
    e.set_active(True)
    e._tick()
    assert not desktop.awake
    e.config.keep_display_on = True
    e._tick()
    assert desktop.awake
    desktop.locked = True
    e._tick()
    assert not desktop.awake
    desktop.locked = False
    e._tick()
    assert desktop.awake
    e.config.keep_display_on = False
    e._on_resume(120)
    e._tick()
    assert not desktop.awake


def test_power_failure(monkeypatch, fake_clock, desktop):
    monkeypatch.setattr(winapi, "keep_awake", lambda display: False)
    e = engine.Engine(Config())
    e.set_active(True)
    e._tick()
    assert e.state_text() == "Power request failed"


def test_return_move_failure_retries_later(monkeypatch, fake_clock, desktop):
    timer = Mock(return_value=100)
    monkeypatch.setattr(engine.time, "monotonic", timer)
    send = Mock(side_effect=[True, False, True, True])
    monkeypatch.setattr(winapi, "send_mouse_move", send)
    desktop.idle = 90
    e = engine.Engine(Config())
    e.set_active(True)
    e._tick()
    e._tick()
    assert e.state_text() == "Input failed"
    assert e.stats.jiggles == 0 and send.call_count == 2
    timer.return_value += 11
    e._tick()
    assert e.state_text() == "Running" and e.stats.jiggles == 1


def test_bad_encoding_retained():
    p = config_path()
    p.parent.mkdir(parents=True)
    p.write_bytes(b"\xff")
    Config.load().save()
    assert next(p.parent.glob("*.bak")).read_bytes() == b"\xff"


def test_read_error_does_not_overwrite():
    config_path().mkdir(parents=True)
    c = Config.load()
    with pytest.raises(OSError):
        c.save()


def test_suggested_pause_does_not_replace_saved_time(monkeypatch):
    dt = Mock()
    dt.now.return_value = datetime(2026, 12, 14, 12, 0, 59)
    monkeypatch.setattr(tray, "datetime", dt)
    app = tray.App.__new__(tray.App)
    app.config = Config(pause_until="11:30")
    app.engine = engine.Engine(app.config)
    app._freshen_pause_time()
    assert app._pause_time == clock.suggest_resume(dt.now()) == "12:45"
    assert app.config.pause_until == "11:30"


def test_plain_letters_rejected():
    with pytest.raises(winapi.HotKeyParseError):
        winapi.parse_hotkey("a")
    assert winapi.parse_hotkey("shift+f2")
    assert winapi.parse_hotkey("f13")


def test_no_notification_when_stopped_during_request(monkeypatch):
    found = Mock()
    checker = updates.UpdateChecker(lambda: True, found)

    def fetch():
        checker.stop()
        return updates.Release("9.9.9", updates.RELEASES_URL)

    monkeypatch.setattr(updates, "fetch_latest", fetch)
    checker.poke()
    checker.start()
    checker.join(timeout=2)
    assert not checker.is_alive()
    found.assert_not_called()


def test_disconnected_session(monkeypatch):
    monkeypatch.setattr(winapi, "_disconnected", lambda: True)
    assert winapi.is_session_locked()


def test_self_check_does_not_reverse_after_failure(monkeypatch):
    import main
    import time
    from mouse_keeper import autostart

    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.setattr(autostart, "is_enabled", lambda: False)
    monkeypatch.setattr(winapi, "is_session_locked", lambda: False)
    monkeypatch.setattr(winapi, "get_idle_seconds", lambda: 5)
    monkeypatch.setattr(winapi, "get_cursor_pos", lambda: (0, 0))
    send = Mock(return_value=False)
    monkeypatch.setattr(winapi, "send_mouse_move", send)
    assert main.run_self_check() == 1
    send.assert_called_once_with(1, 0)


def test_cross_midnight_resume_expires(fake_clock, desktop):
    e = engine.Engine(Config(auto_stop_at="01:00"))
    e.pause_until(datetime(2026, 12, 14, 23, 30))
    fake_clock.set(datetime(2026, 12, 15, 1, 1))
    e._tick()
    assert e.stats.auto_stopped and not e.active and not desktop.awake


def test_log_rotation():
    import threading
    from mouse_keeper.config import log_path

    app = tray.App.__new__(tray.App)
    app.config = Config(log_enabled=True)
    app._log_lock = threading.Lock()
    p = log_path()
    p.parent.mkdir(parents=True)
    p.write_bytes(b"x" * 1024 * 1024)
    app._log("next")
    assert p.with_suffix(".log.1").stat().st_size == 1024 * 1024
    assert "next" in p.read_text(encoding="utf8")
