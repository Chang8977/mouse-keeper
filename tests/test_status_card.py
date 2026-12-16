from datetime import datetime

from mouse_keeper import i18n, tray
from mouse_keeper.config import Config, MODE_FORCE, MODE_SMART
from mouse_keeper.engine import Engine


def test_card_matches_daily_stop(fake_clock, desktop):
    fake_clock.set(datetime(2026, 12, 14, 12, 12, 30))
    e = Engine(Config(auto_stop_at="13:00"))
    e.set_active(True)
    i18n.set_language("zh-Hans")
    assert e.countdown() == "13:00 停止 · 剩余 00:47:30"
    fake_clock.advance(seconds=1)
    assert e.countdown().endswith("00:47:29")
    fake_clock.advance(hours=1)
    assert e.countdown().endswith("00:00:00")
    e._tick()
    assert not e.countdown() and e.stats.auto_stopped


def test_manual_pause_and_disabled_stop(fake_clock):
    e = Engine(Config())
    e.set_active(True)
    e.set_active(False)
    assert not e.countdown()
    e.set_active(True)
    e.config.auto_stop_enabled = False
    e.auto_stop_changed()
    assert not e.countdown()


def test_panel_and_timed_pause(fake_clock, desktop):
    app = tray.App.__new__(tray.App)
    app.config = Config()
    app.engine = Engine(app.config)
    app._page = "main"
    app._update = None
    items = app._build_items()
    card = items[0]
    assert items[2].resolve_text() == "Pause until"
    assert [v for _, v in items[3].resolve_options()] == [MODE_SMART, MODE_FORCE]
    app.engine.pause_until(datetime(2026, 12, 15, 8, 0))
    assert card.detail() == "Smart"
    assert card.countdown() == "Resumes at Tu 08:00 · 23:00:00 left"
    fake_clock.advance(hours=23)
    app.engine._tick()
    assert card.countdown() == "Stop at 18:00 · 10:00:00 left"
    assert "moves" in card.detail()
