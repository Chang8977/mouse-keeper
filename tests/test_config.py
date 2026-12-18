import json

import pytest

from mouse_keeper.config import Config, config_path


def write_raw(data, encoding="utf-8"):
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    path.write_text(text, encoding=encoding)


def test_defaults_without_a_file():
    c = Config.load()
    assert c.mode == "smart"
    assert c.auto_stop_enabled is True
    assert c.auto_stop_at == "18:00"
    assert c.pause_until == "13:30"
    assert c.hotkey == "ctrl+alt+m"


def test_bad_values_are_pulled_back_in():
    write_raw({"mode": "turbo", "idle_threshold_sec": 9999, "interval_sec": "x",
               "move_pixels": -3, "auto_stop_at": "25:99", "pause_until": "7:5",
               "language": "xx", "hotkey": 5})
    c = Config.load()
    assert c.mode == "smart"
    assert c.idle_threshold_sec == 280
    assert c.interval_sec == 45
    assert c.move_pixels == 1
    assert c.auto_stop_at == "18:00"
    assert c.pause_until == "07:05"
    assert c.language == "auto"
    assert c.hotkey == "ctrl+alt+m"


def test_empty_hotkey_means_none():
    write_raw({"hotkey": ""})
    assert Config.load().hotkey == ""


def test_bom_and_junk_files_load():
    write_raw('{"mode": "force"}', encoding="utf-8-sig")
    assert Config.load().mode == "force"
    write_raw("[1, 2, 3]")
    assert Config.load().mode == "smart"
    write_raw("{not json")
    assert Config.load().mode == "smart"


def test_old_auto_stop_hours_migrates():
    write_raw({"auto_stop_hours": 0})
    assert Config.load().auto_stop_enabled is False
    write_raw({"auto_stop_hours": 8.0})
    assert Config.load().auto_stop_enabled is True
    # A file that already has the new key keeps it
    write_raw({"auto_stop_hours": 8.0, "auto_stop_enabled": False})
    assert Config.load().auto_stop_enabled is False


def test_removed_keys_are_dropped_on_save():
    write_raw({"schedule_enabled": True, "schedule_days": [0, 1], "auto_stop_hours": 4})
    c = Config.load()
    c.save()
    saved = json.loads(config_path().read_text(encoding="utf-8"))
    assert not any(k.startswith("schedule_") for k in saved)
    assert "auto_stop_hours" not in saved
    assert saved["auto_stop_enabled"] is True


def test_cadence_follows_the_mode():
    c = Config()
    c.set_cadence(90)
    assert c.idle_threshold_sec == 90 and c.cadence_sec == 90
    c.mode = "force"
    c.set_cadence(30)
    assert c.interval_sec == 30 and c.cadence_sec == 30
    assert c.idle_threshold_sec == 90


def test_existing_hotkey_preserved():
    write_raw({"hotkey": "ctrl+alt+f12"})
    assert Config.load().hotkey == "ctrl+alt+f12"


@pytest.mark.parametrize("position", [None, [1], [True, 10], ["10", 30], [2**40, 0]])
def test_invalid_desktop_pet_position_uses_default(position):
    write_raw({"desktop_pet_position": position})
    assert Config.load().desktop_pet_position is None
