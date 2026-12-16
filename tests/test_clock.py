from datetime import datetime

from mouse_keeper import clock


def test_parse_and_format():
    assert clock.parse_hhmm("09:30", "00:00") == 570
    assert clock.parse_hhmm(" 9:05 ", "00:00") == 545
    assert clock.parse_hhmm("24:00", "13:30") == 810      # out of range -> default
    assert clock.parse_hhmm("noon", "13:30") == 810
    assert clock.parse_hhmm(None, "13:30") == 810
    assert clock.fmt_hhmm(570) == "09:30"
    assert clock.clean_hhmm("9:5", "18:00") == "09:05"
    assert clock.clean_hhmm(42, "18:00") == "18:00"


def test_shift_wraps_around_midnight():
    assert clock.shift("23:45", 15, "18:00") == "00:00"
    assert clock.shift("00:00", -15, "18:00") == "23:45"
    assert clock.shift("junk", 15, "18:00") == "18:15"


def test_next_occurrence():
    now = datetime(2026, 12, 14, 12, 0)
    assert clock.next_occurrence("13:30", now) == datetime(2026, 12, 14, 13, 30)
    assert clock.next_occurrence("11:00", now) == datetime(2026, 12, 15, 11, 0)
    # Exactly now counts as passed: never a timer that fires immediately
    assert clock.next_occurrence("12:00", now) == datetime(2026, 12, 15, 12, 0)
    # Across a month end
    assert (clock.next_occurrence("08:00", datetime(2026, 12, 31, 9, 0))
            == datetime(2027, 1, 1, 8, 0))


def test_suggest_resume_rounds_up_to_the_grid():
    assert clock.suggest_resume(datetime(2026, 12, 14, 12, 7)) == "12:45"
    assert clock.suggest_resume(datetime(2026, 12, 14, 12, 0)) == "12:30"
    assert clock.suggest_resume(datetime(2026, 12, 14, 23, 50)) == "00:30"
