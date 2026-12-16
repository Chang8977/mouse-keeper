"""Clock-time helpers for the two "at a time of day" settings: Pause until and
Auto-stop.

Pure date/time logic with no Win32 and no UI, so it can be tested on its own.
Times are "HH:MM" strings in the config file because that is what a person
editing it expects to see; internally everything is minutes since midnight.
"""

from __future__ import annotations

from datetime import datetime, timedelta

DAY_MINUTES = 24 * 60
#: Step of the -/+ buttons in the panel
STEP_MINUTES = 15

DEFAULT_PAUSE_UNTIL = "13:30"
DEFAULT_AUTO_STOP = "18:00"


def parse_hhmm(text, default: str) -> int:
    """'09:30' -> 570. Anything unparseable or out of range falls back to default."""
    for candidate in (text, default):
        try:
            hh, mm = str(candidate).strip().split(":")
            h, m = int(hh), int(mm)
        except (ValueError, AttributeError):
            continue
        if 0 <= h < 24 and 0 <= m < 60:
            return h * 60 + m
    return 0


def fmt_hhmm(minutes: int) -> str:
    minutes %= DAY_MINUTES
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def clean_hhmm(text, default: str) -> str:
    """Normalise a time from the config: '9:5' -> '09:05', junk -> default."""
    return fmt_hhmm(parse_hhmm(text, default))


def shift(text: str, delta_minutes: int, default: str) -> str:
    """Move a time by delta, wrapping around midnight."""
    return fmt_hhmm(parse_hhmm(text, default) + delta_minutes)


def next_occurrence(hhmm: str, now: datetime, default: str = DEFAULT_PAUSE_UNTIL) -> datetime:
    """The next time the clock shows ``hhmm``: later today, or tomorrow if that
    moment has already passed (or is right now)."""
    m = parse_hhmm(hhmm, default)
    cand = now.replace(hour=m // 60, minute=m % 60, second=0, microsecond=0)
    return cand if cand > now else cand + timedelta(days=1)


def suggest_resume(now: datetime, ahead_minutes: int = 30,
                   step: int = STEP_MINUTES) -> str:
    """A sensible default resume time: at least ``ahead_minutes`` from now,
    rounded up to the step grid (12:07 -> 12:45 with the defaults)."""
    m = now.hour * 60 + now.minute + ahead_minutes
    if now.second or now.microsecond:
        m += 1
    m = -(-m // step) * step
    return fmt_hhmm(m)
