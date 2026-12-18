import importlib.util
from pathlib import Path

from mouse_keeper import __version__

spec = importlib.util.spec_from_file_location(
    "release_notes", Path(__file__).resolve().parent.parent / "tools" / "release_notes.py")
release_notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release_notes)


def test_changelog_has_an_entry_for_this_version():
    assert release_notes.changelog_section(__version__)


def test_release_notes_use_the_changelog_section():
    notes = release_notes.release_notes(__version__)
    assert release_notes.changelog_section(__version__) in notes
    assert f"MouseKeeper-{__version__}-win64.zip" in notes


def test_sections_end_at_the_next_version():
    text = "## [2.0.0] - x\n\nnew\n\n## [1.0.0] - y\n\nold\n"
    assert release_notes.changelog_section("2.0.0", text) == "new"
    assert release_notes.previous_version("2.0.0", text) == "1.0.0"
