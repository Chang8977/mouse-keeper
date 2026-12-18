import io
import json

import pytest

from mouse_keeper import updates
from mouse_keeper.selfupdate import Release
from mouse_keeper.updates import INTERVAL_SEC, RETRY_SEC, is_due, is_newer, parse_version


def test_parse_version():
    assert parse_version("v1.2.0") == (1, 2, 0)
    assert parse_version("1.2") == (1, 2)
    assert parse_version("v1.2.0-beta") is None
    assert parse_version("") is None


def test_is_newer():
    assert is_newer("1.1.1", "1.1.0")
    assert is_newer("v2.0", "1.9.9")
    assert not is_newer("1.1.0", "1.1.0")
    assert not is_newer("1.1", "1.1.0")
    assert not is_newer("1.0.9", "1.1.0")
    assert not is_newer("garbage", "1.1.0")


def test_is_due():
    t0 = 1_000_000.0
    assert is_due(t0, None, None)                                # never tried
    assert not is_due(t0 + 60, t0, t0)                           # just checked
    assert not is_due(t0 + INTERVAL_SEC - 1, t0, t0)
    assert is_due(t0 + INTERVAL_SEC, t0, t0)                     # a day later
    # Failing: retry hourly, not daily, and not more often than that
    assert not is_due(t0 + RETRY_SEC - 1, None, t0)
    assert is_due(t0 + RETRY_SEC, None, t0)
    # Clock set backwards
    assert is_due(t0 - 10, t0, t0)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


DL = "https://github.com/Chang8977/mouse-keeper/releases/download/v1.2.0/"
ASSETS = [{"name": "MouseKeeper-1.2.0-win64.zip", "browser_download_url": DL + "MouseKeeper-1.2.0-win64.zip"},
          {"name": "MouseKeeper-1.2.0-win64.zip.sha256",
           "browser_download_url": DL + "MouseKeeper-1.2.0-win64.zip.sha256"}]


@pytest.mark.parametrize("payload, expected", [
    ({"tag_name": "v1.2.0", "html_url": "https://github.com/x/y/releases/tag/v1.2.0"},
     Release("1.2.0", "https://github.com/x/y/releases/tag/v1.2.0")),
    ({"tag_name": "v1.2.0", "html_url": "https://evil.example/"},
     Release("1.2.0", updates.RELEASES_URL)),
    ({"tag_name": "v1.2.0", "assets": ASSETS},
     Release("1.2.0", updates.RELEASES_URL, ASSETS[0]["browser_download_url"],
             ASSETS[1]["browser_download_url"])),
    # Assets hosted anywhere else are never offered for download
    ({"tag_name": "v1.2.0", "assets": [{"name": "MouseKeeper-1.2.0-win64.zip",
                                         "browser_download_url": "https://evil.example/x.zip"}]},
     Release("1.2.0", updates.RELEASES_URL)),
    ({"tag_name": "v1.2.0", "draft": True}, None),
    ({"tag_name": "v1.2.0", "prerelease": True}, None),
    ({"tag_name": "nightly"}, None),
])
def test_fetch_latest(monkeypatch, payload, expected):
    monkeypatch.setattr(updates.urllib.request, "urlopen",
                        lambda req, timeout: FakeResponse(json.dumps(payload).encode()))
    assert updates.fetch_latest() == expected


def test_fetch_latest_swallows_errors(monkeypatch):
    def boom(req, timeout):
        raise OSError("offline")
    monkeypatch.setattr(updates.urllib.request, "urlopen", boom)
    assert updates.fetch_latest() is None
