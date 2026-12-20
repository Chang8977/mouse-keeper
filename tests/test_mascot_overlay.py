from unittest.mock import Mock

from mouse_keeper import mascot, tray, winapi, winui
from mouse_keeper.config import Config
from mouse_keeper.mascot_window import MascotView, PetDrag, above_panel, desktop_bounds


def test_cat_sits_on_the_upper_right_panel_edge():
    assert above_panel(500, 300, 300, (0, 0, 1920, 1040), (116, 83), 5, 4) == (679, 221, 116, 83)


def test_cat_shrinks_to_fit_above_panel():
    result = above_panel(500, 60, 300, (0, 0, 1920, 1040), (116, 83), 5, 4)
    x, y, w, h = result
    assert x + w == 795 and y == 0 and h == 64 and w < 116


def test_cat_hides_when_there_is_too_little_headroom():
    assert above_panel(500, 10, 300, (0, 0, 1920, 1040), (116, 83), 5, 4) is None


def test_cat_coordinates_follow_a_monitor_left_of_the_primary_display():
    result = above_panel(-340, 300, 340, (-1920, 0, 0, 1040), (174, 124), 8, 6)
    assert result == (-182, 182, 174, 124)


def test_desktop_pet_uses_dpi_and_stays_above_the_taskbar():
    assert desktop_bounds((0, 0, 1920, 1040), 144) == (1728, 898, 174, 124)
    assert desktop_bounds((-1920, 35, 0, 1080), 144, (-50, -60)) == (-174, 35, 174, 124)


def test_pet_is_off_by_default():
    app = tray.App.__new__(tray.App)
    app.config = Config.load()
    app._update = None
    app._page = "main"
    app.engine = Mock()
    assert not app.config.show_pet and not app.config.desktop_pet
    assert not app._build_items()[0].show_mascot
    app._page = "pet"
    assert not app._build_items()[2].is_checked()
    assert app._build_items()[3].action is None      # desktop needs "Show pet" first


def test_pet_settings_remember_desktop_preference():
    app = tray.App.__new__(tray.App)
    Config(show_pet=True).save()                       # someone who switched it on
    app.config = Config.load()
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.events.return_value = []
    app.menu = Mock(panel=None)
    app._update = None
    app._capturing = False
    app._page = "main"
    app.engine = Mock()
    assert app._build_items()[0].show_mascot
    assert not app.config.desktop_pet
    settings = next(item for item in app._build_items() if item.resolve_text() == "Pet settings  ›")
    settings.action()

    app._build_items()[3].action()
    app._build_items()[2].action()
    desktop = app._build_items()[3]
    assert desktop.action is None and not desktop.is_checked()
    app._build_items()[0].action()
    assert not app._build_items()[0].show_mascot

    saved = Config.load()
    assert not saved.show_pet and saved.desktop_pet
    settings.action()
    app._build_items()[2].action()
    assert app._build_items()[3].is_checked()
    app._build_items()[0].action()
    assert not app._build_items()[0].show_mascot
    settings.action()
    app._build_items()[3].action()
    app._build_items()[0].action()
    assert app._build_items()[0].show_mascot


def test_desktop_pet_stays_in_place_when_dashboard_opens():
    app = tray.App.__new__(tray.App)
    app.config = Config(show_pet=True, desktop_pet=True)
    bounds = (1700, 920, 116, 83)
    app._desktop_placement = (bounds, False)
    app._desktop_floor = None
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.events.return_value = []
    app._desktop_pet.drag.return_value = None
    app.menu = Mock(visible=False, panel=Mock(hwnd=123))
    app.engine = Mock()
    app.engine.state.return_value = "running"

    app._tick_pet()
    app._desktop_pet.tick.assert_called_once_with("running", bounds, dark=False, behind=None, floor=None)
    app.menu.visible = True
    app._tick_pet()
    app._desktop_pet.tick.assert_called_with("running", bounds, dark=False, behind=123, floor=None)
    app._desktop_pet.hide.assert_not_called()
    app.menu.panel.tick_mascot.assert_not_called()

    app.config.desktop_pet = False
    app._tick_pet()
    app._desktop_pet.hide.assert_called_once()
    app.menu.panel.tick_mascot.assert_called_once()
    assert app._desktop_pet.tick.call_count == 2


def test_paused_pet_tracks_small_movements_far_from_its_overlay(monkeypatch):
    screen = (-1920, 0, 3840, 1080)
    cursor = Mock(return_value=(-1500, 560))
    monkeypatch.setattr(winui, "virtual_screen", lambda: screen)
    monkeypatch.setattr(winapi, "get_cursor_pos", cursor)
    view = MascotView(track_desktop=True)
    animation = mascot.Animation(0., "paused")
    view._animation = animation
    zones = ((1700, 900, 116, 83),)

    view._track_pointer(0., zones)
    baseline = animation.frame(.5, "paused")
    assert baseline.pointer_x < -.4
    cursor.return_value = (-1480, 580)
    view._track_pointer(.5, zones)
    motion = animation.frame(.62, "paused")
    assert motion.pointer_x > baseline.pointer_x + .16
    assert motion.pointer_y > baseline.pointer_y + .1

    view._track_pointer(.7, zones)
    settled = animation.frame(1.4, "paused")
    assert baseline.pointer_x < settled.pointer_x < motion.pointer_x


def test_desktop_clicks_only_animate_the_visible_paused_pet():
    app = tray.App.__new__(tray.App)
    app.config = Config(show_pet=True, desktop_pet=True, desktop_pet_locked=True)
    app.menu = Mock(visible=False)
    app.engine = Mock()
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.events.return_value = []
    app.engine.state.return_value = "paused"
    app._on_desktop_mouse_click(1)
    app._on_desktop_mouse_click(3)
    assert [call.args for call in app._desktop_pet.click.call_args_list] == [(1,), (3,)]

    app.menu.visible = True
    app._on_desktop_mouse_click(1)
    app._desktop_pet.click.assert_called_with(1)
    assert app._desktop_pet.click.call_count == 3
    app.menu.visible = False
    app.engine.state.return_value = "running"
    app._on_desktop_mouse_click(3)
    assert app._desktop_pet.click.call_count == 3


def test_pet_position_lock_survives_restart_and_hiding():
    app = tray.App.__new__(tray.App)
    saved_position = (100, 350)
    app.config = Config(show_pet=True, desktop_pet_position=saved_position)
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.events.return_value = []
    app.menu = Mock(panel=None)
    app._page = "pet"

    assert app._build_items()[4].action is None
    app._build_items()[3].action()
    lock = app._build_items()[4]
    assert lock.resolve_text() == "Lock position"
    assert not lock.is_checked()
    lock.action()
    assert app._build_items()[4].is_checked()
    app._desktop_pet.set_draggable.assert_called_once_with(False)

    app._build_items()[3].action()
    app.config = Config.load()
    assert app.config.desktop_pet_locked and app.config.desktop_pet_position == saved_position
    assert app._build_items()[4].action is None
    app._build_items()[3].action()
    assert app._build_items()[4].is_checked()
    app._build_items()[4].action()
    app._desktop_pet.set_draggable.assert_called_with(True)
    saved = Config.load()
    assert not saved.desktop_pet_locked and saved.desktop_pet_position == saved_position


def test_drag_saves_on_drop_and_restores_on_restart(monkeypatch):
    left_monitor = (-1920, 0, 0, 1040), 144
    primary_monitor = (0, 0, 1920, 1040), 96
    monitor_at = Mock(side_effect=lambda x, _y: left_monitor if x < 0 else primary_monitor)
    monkeypatch.setattr(tray.winui, "monitor_at", monitor_at)
    monkeypatch.setattr(tray.winui, "system_uses_dark_theme", lambda: False)

    app = tray.App.__new__(tray.App)
    app.config = Config(show_pet=True, desktop_pet=True)
    app._desktop_placement = None
    app._desktop_floor = None
    app._desktop_pet = Mock(roaming=False)
    app._desktop_pet.events.return_value = []
    app.menu = Mock(visible=False)
    app.engine = Mock()
    app.engine.state.return_value = "paused"
    cursor, position = (-550, 300), (-610, 275)

    app._desktop_pet.drag.return_value = PetDrag(cursor, position, finished=False)
    assert app._tick_pet()
    app._desktop_pet.tick.assert_called_once_with("paused", (*position, 174, 124),
                                                dark=False, behind=None, floor=None)
    monitor_at.assert_called_with(*cursor)
    assert Config.load().desktop_pet_position is None

    app._desktop_pet.drag.return_value = PetDrag(cursor, position, finished=True)
    assert not app._tick_pet()
    app.config = Config.load()
    assert app.config.desktop_pet_position == position

    app._desktop_placement = None
    app._desktop_floor = None
    app._desktop_pet.drag.return_value = None
    app._tick_pet()
    # It may wander along the bottom of the monitor it sits on.
    app._desktop_pet.tick.assert_called_with("paused", (*position, 174, 124),
                                           dark=False, behind=None, floor=(-1920, 0, 1040))

    # With the extra screen removed, keep the cat visible and retain its saved spot.
    monitor_at.side_effect = None
    monitor_at.return_value = primary_monitor
    app._refresh_desktop_placement()
    assert app._desktop_placement == ((0, 275, 116, 83), False)
    assert Config.load().desktop_pet_position == position

