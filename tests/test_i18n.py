import re
import string
from pathlib import Path

from mouse_keeper import i18n

SOURCE = Path(__file__).resolve().parent.parent / "mouse_keeper"


def placeholders(text: str) -> set[str]:
    return {name for _lit, name, _spec, _conv in string.Formatter().parse(text) if name}


def test_every_language_has_every_key():
    base = set(i18n.STRINGS["en"])
    for lang in i18n.LANGUAGES:
        assert set(i18n.STRINGS[lang]) == base, lang


def test_placeholders_match_english():
    for lang, table in i18n.STRINGS.items():
        for key, text in table.items():
            assert placeholders(text) == placeholders(i18n.STRINGS["en"][key]), (lang, key)


def test_day_labels_are_seven():
    for lang, table in i18n.STRINGS.items():
        assert len(table["days_short"].split()) == 7, lang


def test_every_key_used_in_the_code_exists():
    used = set()
    for path in [*SOURCE.glob("*.py"), SOURCE.parent / "main.py"]:
        used |= set(re.findall(r'\bt\(\s*"([a-z_]+)"', path.read_text(encoding="utf-8")))
        used |= set(re.findall(r"\bt\(\s*'([a-z_]+)'", path.read_text(encoding="utf-8")))
    assert used, "found no t() calls -- the pattern is out of date"
    # state_* keys are built as f"state_{state}"
    missing = used - set(i18n.STRINGS["en"])
    assert not missing


def test_t_falls_back_and_formats():
    i18n.set_language("ja")
    try:
        assert i18n.t("notify_autostop", when="18:00").startswith("18:00")
        assert i18n.t("no_such_key") == "no_such_key"
    finally:
        i18n.set_language("en")
