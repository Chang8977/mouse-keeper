"""Print the release notes for a version: its CHANGELOG.md section plus the
install instructions every release shares. Used by the release workflow.

    python tools/release_notes.py 1.3.0 notes.md

(Written to a file rather than stdout so no shell re-encodes it.)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "Chang8977/mouse-keeper"


def changelog_section(version: str, text: str | None = None) -> str:
    """The body of ``## [version]`` in CHANGELOG.md, or ValueError if missing."""
    if text is None:
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S)
    if not m or not m.group(1).strip():
        raise ValueError(f"CHANGELOG.md has no entry for {version}")
    return m.group(1).strip()


def previous_version(version: str, text: str | None = None) -> str | None:
    if text is None:
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = re.findall(r"^## \[([^\]]+)\]", text, re.M)
    i = versions.index(version)
    return versions[i + 1] if i + 1 < len(versions) else None


def release_notes(version: str) -> str:
    zip_name = f"MouseKeeper-{version}-win64.zip"
    blob = f"https://github.com/{REPO}/blob/v{version}"
    links = (f"[English]({blob}/README.md) · [简体中文]({blob}/README.zh-CN.md) · "
             f"[日本語]({blob}/README.ja.md)")
    previous = previous_version(version)
    if previous:
        links += f" · [Full changelog](https://github.com/{REPO}/compare/v{previous}...v{version})"
    return f"""{changelog_section(version)}

## Install or upgrade

From version 1.3.0 on, Mouse Keeper can install updates itself: click the
update row in its panel.

Otherwise download `{zip_name}` below, unzip it anywhere and run
`MouseKeeper\\MouseKeeper.exe`. No installer or admin rights needed. To upgrade
by hand, quit the old version from the tray first, then replace its folder —
your settings are kept in `%APPDATA%\\MouseKeeper`.

If Windows shows "Windows protected your PC", click **More info → Run anyway**
(the program is not code-signed). The `.sha256` file lets you verify the
download.

This release was built automatically by GitHub Actions from the tagged source.

{links}
"""


if __name__ == "__main__":
    Path(sys.argv[2]).write_text(release_notes(sys.argv[1]), encoding="utf-8", newline="\n")
