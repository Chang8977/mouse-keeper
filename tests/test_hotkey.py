import pytest

from mouse_keeper import winapi


def test_parse_hotkey():
    mods, vk = winapi.parse_hotkey("Ctrl+Alt+F12")
    assert vk == 0x7B
    assert mods & winapi.MOD_CONTROL and mods & winapi.MOD_ALT
    assert mods & winapi.MOD_NOREPEAT


@pytest.mark.parametrize("bad", ["", "ctrl+alt", "ctrl+a+b", "ctrl+hyper+x"])
def test_parse_hotkey_rejects(bad):
    with pytest.raises(winapi.HotKeyParseError):
        winapi.parse_hotkey(bad)


def test_spec_round_trip():
    spec = winapi.hotkey_spec(winapi.MOD_CONTROL | winapi.MOD_SHIFT, ord("M"))
    assert spec == "ctrl+shift+m"
    mods, vk = winapi.parse_hotkey(spec)
    assert vk == ord("M")
    assert winapi.hotkey_spec(0, 0xFF) is None            # not a bindable key


def test_format_hotkey():
    assert winapi.format_hotkey("ctrl+alt+f12") == "Ctrl+Alt+F12"
    assert winapi.format_hotkey("win+pageup") == "Win+PgUp"
    assert winapi.format_hotkey("ctrl+num5") == "Ctrl+Num 5"
    assert winapi.format_hotkey("alt+escape") == "Alt+Esc"


def test_modifier_keys_are_recognised():
    assert winapi.is_modifier_vk(0x10) and winapi.is_modifier_vk(0xA2)
    assert not winapi.is_modifier_vk(ord("A"))
