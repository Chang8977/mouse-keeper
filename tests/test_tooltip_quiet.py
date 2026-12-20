from datetime import datetime
from unittest.mock import Mock

from mouse_keeper import tray, winui
from mouse_keeper.config import Config
from mouse_keeper.engine import Engine


def make_app(**cfg):
    app = tray.App.__new__(tray.App)
    app.config = Config(**cfg)
    app.engine = Engine(app.config)
    return app


def test_tooltip_counts_down_to_the_stop_time(fake_clock, desktop):
    fake_clock.set(datetime(2026, 12, 14, 15, 47, 30))
    app = make_app(auto_stop_at="18:00")
    app.engine.set_active(True)
    tip = app._tooltip(datetime(2026, 12, 14, 15, 47, 30))
    assert tip == "Mouse Keeper · Running · Stop at 18:00 · 2:13 left"
    # Rounded up to the minute, never "0:00 left" while still running
    assert app._tooltip(datetime(2026, 12, 14, 17, 59, 50)).endswith("0:01 left")


def test_tooltip_shows_the_resume_time(fake_clock, desktop):
    fake_clock.set(datetime(2026, 12, 14, 12, 0))
    app = make_app()
    app.engine.pause_until(datetime(2026, 12, 14, 13, 30))
    assert (app._tooltip(datetime(2026, 12, 14, 12, 0))
            == "Mouse Keeper · Paused · Resumes at 13:30 · 1:30 left")


def test_tooltip_without_a_deadline_shows_mode_and_interval(fake_clock, desktop):
    app = make_app(auto_stop_enabled=False)
    app.engine.set_active(True)
    assert app._tooltip() == "Mouse Keeper · Running · Smart · 60s"


def test_tooltip_fits_the_tray_limit_in_every_language(fake_clock, desktop):
    from mouse_keeper import i18n
    app = make_app(auto_stop_at="18:00")
    app.engine.set_active(True)
    try:
        for code in i18n.LANGUAGES:
            i18n.set_language(code)
            assert len(app._tooltip()) <= 127, code
    finally:
        i18n.set_language("en")


def desktop_app():
    app = tray.App.__new__(tray.App)
    app.config = Config(show_pet=True, desktop_pet=True)
    app._desktop_placement = ((1700, 920, 116, 83), False)
    app._desktop_floor = None
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.events.return_value = []
    app._desktop_pet.drag.return_value = None
    app.menu = Mock(visible=False)
    app.engine = Mock()
    app.engine.state.return_value = "running"
    return app


def test_desktop_pet_hides_once_while_something_is_full_screen(monkeypatch):
    busy = Mock(return_value=True)
    monkeypatch.setattr(winui, "user_is_busy", busy)
    app = desktop_app()
    for _ in range(3):
        app._quiet_checked_at = float("-inf")
        app._tick_pet()
    app._desktop_pet.hide.assert_called_once()           # not re-hidden every tick
    app._desktop_pet.tick.assert_not_called()            # and no animation work
    busy.return_value = False
    app._quiet_checked_at = float("-inf")
    app._tick_pet()
    app._desktop_pet.tick.assert_called_once()


def test_desktop_pet_hides_while_the_display_is_off():
    app = desktop_app()
    app._on_display(False)
    app._tick_pet()
    app._desktop_pet.hide.assert_called_once()
    app._on_display(True)
    app._tick_pet()
    app._desktop_pet.tick.assert_called_once()


def test_quiet_check_is_throttled(monkeypatch):
    busy = Mock(return_value=False)
    monkeypatch.setattr(winui, "user_is_busy", busy)
    app = desktop_app()
    for _ in range(10):
        app._tick_pet()
    assert busy.call_count == 1
