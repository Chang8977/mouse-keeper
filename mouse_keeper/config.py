"""Reading, writing and validating the config.

The file lives in %APPDATA%\\MouseKeeper\\config.json so that settings persist
even for a onefile exe, which may sit in a read-only directory or unpack itself
to a fresh temp folder on every launch.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import clock
from .i18n import LANGUAGES

MODE_SMART = "smart"
MODE_FORCE = "force"
VALID_MODES = (MODE_SMART, MODE_FORCE)


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "MouseKeeper"


def config_path() -> Path:
    return config_dir() / "config.json"


def log_path() -> Path:
    return config_dir() / "mouse-keeper.log"


@dataclass
class Config:
    #: smart = only move once you have actually stepped away; force = move on a timer
    mode: str = MODE_SMART
    #: Smart mode: idle seconds before injecting (also the cadence while away)
    idle_threshold_sec: int = 60
    #: Always mode: fixed seconds between injections
    interval_sec: int = 45
    #: Pixels per injection (moved out and straight back, so the cursor ends up put)
    move_pixels: int = 1
    #: Whether to block screen-off and sleep as well
    keep_display_on: bool = True
    #: Stop by itself when the clock reaches auto_stop_at ("HH:MM")
    auto_stop_enabled: bool = True
    auto_stop_at: str = clock.DEFAULT_AUTO_STOP
    #: UI language. "auto" follows the Windows display language.
    language: str = "auto"
    #: Global pause / resume hotkey; an empty string turns it off
    hotkey: str = "ctrl+alt+m"
    #: Look for a newer release on GitHub (once at startup, then daily)
    check_updates: bool = True
    #: Last time picked in the panel's "Pause until" row ("HH:MM")
    pause_until: str = clock.DEFAULT_PAUSE_UNTIL
    #: Start keeping alive immediately on launch
    start_active: bool = True
    #: Write a log file
    log_enabled: bool = False
    #: Show the cat above the panel (off by default: this often runs on work
    #: PCs, and a pet should be something people opt into)
    show_pet: bool = False
    desktop_pet: bool = False
    desktop_pet_position: tuple[int, int] | None = None
    desktop_pet_locked: bool = False

    # ------------------------------------------------------------------
    # Never overwrite a file that could not be read or backed up.
    _save_blocked = False

    def clamp(self) -> None:
        """Pull out-of-range values back in so a hand-edited file cannot break things."""
        if self.mode not in VALID_MODES:
            self.mode = MODE_SMART
        self.idle_threshold_sec = _clamp_int(self.idle_threshold_sec, 10, 280, 60)
        self.interval_sec = _clamp_int(self.interval_sec, 5, 280, 45)
        self.move_pixels = _clamp_int(self.move_pixels, 1, 50, 1)
        self.auto_stop_enabled = _boolean(self.auto_stop_enabled, True)
        self.auto_stop_at = clock.clean_hhmm(self.auto_stop_at, clock.DEFAULT_AUTO_STOP)
        self.keep_display_on = _boolean(self.keep_display_on, True)
        self.start_active = _boolean(self.start_active, True)
        self.log_enabled = _boolean(self.log_enabled, False)
        self.show_pet = _boolean(self.show_pet, False)
        self.desktop_pet = _boolean(self.desktop_pet, False)
        self.desktop_pet_locked = _boolean(self.desktop_pet_locked, False)
        position = self.desktop_pet_position
        if (isinstance(position, (list, tuple)) and len(position) == 2
                and all(type(value) is int and -2**31 <= value < 2**31 for value in position)):
            self.desktop_pet_position = tuple(position)
        else:
            self.desktop_pet_position = None
        # "" is a deliberate "no hotkey"; only a non-string is treated as broken
        if not isinstance(self.hotkey, str):
            self.hotkey = "ctrl+alt+m"
        self.hotkey = self.hotkey.strip().lower()
        self.check_updates = _boolean(self.check_updates, True)
        self.pause_until = clock.clean_hhmm(self.pause_until, clock.DEFAULT_PAUSE_UNTIL)
        if not isinstance(self.language, str) or self.language not in LANGUAGES:
            self.language = "auto"

    @property
    def cadence_sec(self) -> int:
        """The cadence that actually applies: idle threshold for Smart, interval for Always."""
        return self.idle_threshold_sec if self.mode == MODE_SMART else self.interval_sec

    def set_cadence(self, seconds: int) -> None:
        if self.mode == MODE_SMART:
            self.idle_threshold_sec = seconds
        else:
            self.interval_sec = seconds

    # ------------------------------------------------------------------
    @classmethod
    def load(cls) -> "Config":
        path = config_path()
        cfg = cls()
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            return cfg
        except OSError:
            cfg._save_blocked = True
            return cfg
        try:
            raw = json.loads(data.decode("utf-8-sig"))
            if not isinstance(raw, dict):
                raise ValueError("expected a JSON object")
        except (ValueError, RecursionError):
            try:
                with NamedTemporaryFile(dir=path.parent, prefix="config-", suffix=".bak",
                                        delete=False) as backup:
                    backup.write(data)
            except OSError:
                cfg._save_blocked = True
            return cfg
        _migrate(raw)
        known = {f.name for f in fields(cls)}
        for key, value in raw.items():
            if key in known:
                setattr(cfg, key, value)
        cfg.clamp()
        return cfg

    def save(self) -> None:
        if self._save_blocked:
            raise OSError("Cannot safely replace unreadable configuration")
        self.clamp()
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(self), indent=2, ensure_ascii=True)
        # Write to a temp file and swap it in, so losing power mid-write cannot
        # leave a half-written config behind.
        fh = NamedTemporaryFile(dir=path.parent, prefix="config-", suffix=".tmp",
                                mode="w", encoding="utf-8", delete=False)
        tmp = Path(fh.name)
        try:
            with fh:
                fh.write(payload)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _boolean(value, default: bool) -> bool:
    if isinstance(value, str):
        return {"true": True, "false": False, "1": True, "0": False}.get(
            value.strip().lower(), default)
    return bool(value) if value in (True, False) else default


def _migrate(raw: dict) -> None:
    """Carry settings over from files written by older versions.

    1.1.0 and earlier stopped after a number of hours (auto_stop_hours, 0 =
    never) instead of at a time of day. Only whether it was on survives; the
    time starts at the default. Keys that no longer exist (the work-hours
    schedule_* ones among them) are simply ignored by load() and dropped on the
    next save.
    """
    if "auto_stop_enabled" not in raw and "auto_stop_hours" in raw:
        try:
            raw["auto_stop_enabled"] = float(raw["auto_stop_hours"]) > 0
        except (TypeError, ValueError, OverflowError):
            pass


def _clamp_int(value, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default
