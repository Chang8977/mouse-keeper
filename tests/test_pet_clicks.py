from unittest.mock import Mock

from mouse_keeper import mascot_window, tray
from mouse_keeper.config import Config
from mouse_keeper.mascot_window import MENU, TOGGLE, PetClicks


def test_two_quick_clicks_in_place_toggle():
    clicks = PetClicks()
    clicks.click((100, 100), 10.0)
    assert clicks.take() == []
    clicks.click((101, 100), 10.2)
    assert clicks.take() == [(TOGGLE, (101, 100))]
    # A third click starts a new pair rather than toggling straight back
    clicks.click((101, 100), 10.3)
    assert clicks.take() == []


def test_slow_or_distant_clicks_do_not_toggle(monkeypatch):
    monkeypatch.setattr(mascot_window.user32, "GetDoubleClickTime", lambda: 500)
    clicks = PetClicks()
    clicks.click((100, 100), 10.0)
    clicks.click((100, 100), 10.8)          # too slow
    clicks.click((160, 100), 11.0)          # too far from the previous one
    assert clicks.take() == []


def test_small_wobble_is_not_a_drag():
    clicks = PetClicks()
    assert not clicks.moved((100, 100), (101, 101))
    assert clicks.moved((100, 100), (130, 100))


def test_right_click_asks_for_the_panel_and_breaks_a_pair():
    clicks = PetClicks()
    clicks.click((100, 100), 10.0)
    clicks.menu((100, 100))
    clicks.click((100, 100), 10.1)
    assert clicks.take() == [(MENU, (100, 100))]


def make_app():
    app = tray.App.__new__(tray.App)
    app.config = Config(show_pet=True, desktop_pet=True)
    app._desktop_placement = ((1700, 920, 116, 83), False)
    app._desktop_floor = None
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.drag.return_value = None
    app.menu = Mock(visible=False)
    app.engine = Mock()
    app.engine.state.return_value = "paused"
    app.root = Mock()
    return app


def test_desktop_cat_double_click_and_right_click_reach_the_app():
    app = make_app()
    app._desktop_pet.events.return_value = [(TOGGLE, (1750, 950)), (MENU, (1760, 960))]
    app._tick_pet()
    app.root.after_idle.assert_any_call(app._on_left_click)
    app.root.after_idle.assert_any_call(app._open_panel, 1760, 960)
