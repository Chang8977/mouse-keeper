"""Shared test setup.

The tests cover the logic that does not need a screen: time arithmetic,
config loading, the update check, translations, hotkey parsing and the engine
driven by a fake clock. Win32 calls the engine would make (moving the mouse,
power requests, the lock probe) are replaced with fakes, so running the suite
never touches the real desktop.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def isolated_appdata(tmp_path, monkeypatch):
    """Every test gets its own empty %APPDATA%, so nothing reads or writes the
    real config of whoever runs the suite."""
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    return tmp_path / "appdata"


class FakeClock:
    """Stands in for datetime.now() inside the engine."""

    def __init__(self, start: datetime):
        self.now = start

    def advance(self, **delta) -> None:
        from datetime import timedelta
        self.now += timedelta(**delta)

    def set(self, when: datetime) -> None:
        self.now = when


@pytest.fixture
def fake_clock(monkeypatch):
    from mouse_keeper import engine

    clock = FakeClock(datetime(2026, 12, 14, 9, 0))   # a Monday

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.now

    monkeypatch.setattr(engine, "datetime", FakeDateTime)
    return clock


class FakeDesktop:
    """Records what the engine would have done to the real desktop."""

    def __init__(self):
        self.moves: list[int] = []
        self.idle = 0.0
        self.locked = False
        self.awake = False
        #: One 1920x1080 screen with the pointer in the middle
        self.cursor = (960, 540)
        self.width = 1920

    def install(self, monkeypatch) -> None:
        from mouse_keeper import engine
        w = engine.winapi
        monkeypatch.setattr(w, "send_mouse_move", lambda dx, dy=0: self.moves.append(dx) or True)
        monkeypatch.setattr(w, "get_idle_seconds", lambda: self.idle)
        monkeypatch.setattr(w, "get_cursor_pos", lambda: self.cursor)
        monkeypatch.setattr(w, "on_screen", lambda x, y: 0 <= x < self.width)
        monkeypatch.setattr(w, "is_session_locked", lambda: self.locked)
        monkeypatch.setattr(w, "keep_awake", lambda display=True: setattr(self, "awake", True))
        monkeypatch.setattr(w, "release_awake", lambda: setattr(self, "awake", False))
        monkeypatch.setattr(engine, "JIGGLE_GAP_SEC", 0)


@pytest.fixture
def desktop(monkeypatch):
    d = FakeDesktop()
    d.install(monkeypatch)
    return d


@pytest.fixture(autouse=True)
def english():
    """Assertions compare English strings, whatever the machine's language."""
    from mouse_keeper import i18n
    i18n.set_language("en")
    yield
    i18n.set_language("en")


@pytest.fixture(autouse=True)
def nothing_full_screen(monkeypatch):
    """Whether a CI runner counts as "busy" (no one signed in at the desktop)
    must not decide whether the desktop cat is drawn in a test."""
    from mouse_keeper import winui
    monkeypatch.setattr(winui, "user_is_busy", lambda: False)
