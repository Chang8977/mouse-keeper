import hashlib
import io
import os
import zipfile
from pathlib import Path
from unittest.mock import Mock

import pytest

from mouse_keeper import selfupdate, tray
from mouse_keeper.config import Config
from mouse_keeper.selfupdate import DOWNLOAD_PREFIX, Release, UpdateError

ZIP = "MouseKeeper-9.9.9-win64.zip"


@pytest.fixture(autouse=True)
def private_work_dir(tmp_path, monkeypatch):
    """Keep update.log and the work folder out of the real %LOCALAPPDATA%."""
    monkeypatch.setattr(selfupdate, "work_dir", lambda: tmp_path / "work")


def make_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


GOOD = make_zip({"MouseKeeper/MouseKeeper.exe": b"new exe",
                 "MouseKeeper/_internal/lib.dll": b"new lib"})


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def serve(monkeypatch, files: dict[str, bytes]):
    def urlopen(request, timeout):
        return Response(files[request.full_url.rsplit("/", 1)[-1]])
    monkeypatch.setattr(selfupdate.urllib.request, "urlopen", urlopen)


def release() -> Release:
    base = DOWNLOAD_PREFIX + "v9.9.9/"
    return Release("9.9.9", "https://github.com/x", base + ZIP, base + ZIP + ".sha256")


def checksum(data: bytes) -> bytes:
    return f"{hashlib.sha256(data).hexdigest()}  {ZIP}\n".encode()


def test_parse_checksum():
    digest = "ab" * 32
    assert selfupdate.parse_checksum(f"{digest}  {ZIP}\n", ZIP) == digest
    assert selfupdate.parse_checksum(f"{digest.upper()} *{ZIP}", ZIP) == digest
    with pytest.raises(UpdateError):
        selfupdate.parse_checksum(f"{digest}  other.zip", ZIP)


def test_download_verifies_unpacks_and_self_tests(monkeypatch, tmp_path):
    serve(monkeypatch, {ZIP: GOOD, ZIP + ".sha256": checksum(GOOD)})
    run = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr(selfupdate.subprocess, "run", run)
    package = selfupdate.download(release(), tmp_path / "update")
    assert (package / "MouseKeeper.exe").read_bytes() == b"new exe"
    assert run.call_args.args[0] == [str(package / "MouseKeeper.exe"), "--smoke-test"]
    assert not (tmp_path / "update" / ZIP).exists()       # the zip is not kept


def test_download_rejects_a_wrong_checksum(monkeypatch, tmp_path):
    serve(monkeypatch, {ZIP: GOOD, ZIP + ".sha256": checksum(b"something else")})
    with pytest.raises(UpdateError, match="checksum"):
        selfupdate.download(release(), tmp_path / "update")


def test_download_rejects_a_failing_self_test(monkeypatch, tmp_path):
    serve(monkeypatch, {ZIP: GOOD, ZIP + ".sha256": checksum(GOOD)})
    monkeypatch.setattr(selfupdate.subprocess, "run", Mock(return_value=Mock(returncode=1)))
    with pytest.raises(UpdateError, match="self-test"):
        selfupdate.download(release(), tmp_path / "update")


@pytest.mark.parametrize("name", ["../evil.exe", "MouseKeeper/../../evil.exe",
                                  "Other/MouseKeeper.exe", "C:/evil.exe"])
def test_download_refuses_entries_outside_the_package(monkeypatch, tmp_path, name):
    data = make_zip({"MouseKeeper/MouseKeeper.exe": b"x", "MouseKeeper/_internal/a": b"",
                     name: b"evil"})
    serve(monkeypatch, {ZIP: data, ZIP + ".sha256": checksum(data)})
    with pytest.raises(UpdateError, match="unexpected entry"):
        selfupdate.download(release(), tmp_path / "update")
    assert not (tmp_path / "evil.exe").exists()


def test_only_this_projects_release_assets_are_downloaded(tmp_path):
    bad = Release("9.9.9", "x", "https://evil.example/" + ZIP, "https://evil.example/x.sha256")
    with pytest.raises(UpdateError, match="refusing"):
        selfupdate.download(bad, tmp_path / "update")


def make_install(root: Path, version: bytes) -> Path:
    root.mkdir(parents=True)
    (root / "MouseKeeper.exe").write_bytes(version)
    (root / "_internal").mkdir()
    (root / "_internal" / "lib.dll").write_bytes(version)
    return root


def test_swap_replaces_package_files_and_keeps_the_rest(tmp_path):
    target = make_install(tmp_path / "install", b"old")
    (target / "notes.txt").write_text("mine")
    source = make_install(tmp_path / "new", b"new")
    selfupdate.swap(source, target)
    assert (target / "MouseKeeper.exe").read_bytes() == b"new"
    assert (target / "_internal" / "lib.dll").read_bytes() == b"new"
    assert (target / "notes.txt").read_text() == "mine"
    assert (target / selfupdate.BACKUP_DIR / "MouseKeeper.exe").read_bytes() == b"old"


def test_swap_puts_everything_back_when_copying_fails(monkeypatch, tmp_path):
    target = make_install(tmp_path / "install", b"old")
    source = make_install(tmp_path / "new", b"new")

    def broken_copy(src, dst):
        raise OSError("disk full")
    monkeypatch.setattr(selfupdate.shutil, "copy2", broken_copy)
    with pytest.raises(OSError):
        selfupdate.swap(source, target)
    assert (target / "MouseKeeper.exe").read_bytes() == b"old"
    assert (target / "_internal" / "lib.dll").read_bytes() == b"old"


def test_apply_starts_the_new_version(monkeypatch, tmp_path):
    target = make_install(tmp_path / "install", b"old")
    source = make_install(tmp_path / "new", b"new")
    monkeypatch.setattr(selfupdate, "wait_for_exit", lambda pid: True)
    spawn = Mock()
    monkeypatch.setattr(selfupdate, "_spawn", spawn)
    monkeypatch.setattr(selfupdate, "work_dir", lambda: tmp_path / "work")
    assert selfupdate.apply(target, 1234, paused=True, source=source) == 0
    spawn.assert_called_once_with([str(target / "MouseKeeper.exe"), "--updated", "--start-paused"],
                                  target)


def test_apply_restarts_the_old_version_on_failure(monkeypatch, tmp_path):
    target = make_install(tmp_path / "install", b"old")
    source = make_install(tmp_path / "new", b"new")
    monkeypatch.setattr(selfupdate, "wait_for_exit", lambda pid: True)
    monkeypatch.setattr(selfupdate, "swap", Mock(side_effect=OSError("locked")))
    spawn = Mock()
    monkeypatch.setattr(selfupdate, "_spawn", spawn)
    monkeypatch.setattr(selfupdate, "work_dir", lambda: tmp_path / "work")
    assert selfupdate.apply(target, 1234, source=source) == 1
    spawn.assert_called_once_with([str(target / "MouseKeeper.exe"), "--update-failed"], target)


def test_wait_for_exit_returns_for_a_finished_process():
    import subprocess
    import sys
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    assert selfupdate.wait_for_exit(proc.pid, timeout=5)


def test_child_environment_drops_pyinstaller_state(monkeypatch):
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "x")
    monkeypatch.setenv("_MEIPASS2", "x")
    env = selfupdate._child_env()
    assert "_PYI_APPLICATION_HOME_DIR" not in env and "_MEIPASS2" not in env
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


# -- In the app ---------------------------------------------------------------
def make_app(monkeypatch, installable=True):
    app = tray.App.__new__(tray.App)
    app.config = Config()
    app._update = release()
    app._page = "main"
    app.engine = Mock(active=True)
    app.engine.state_text.return_value = "Running"
    app.menu = Mock(visible=False, panel=None)
    app._log = Mock()
    app._notify = Mock()
    app._quit = Mock()
    app._save = Mock()
    monkeypatch.setattr(selfupdate, "install_dir", lambda: Path("D:/MouseKeeper") if installable else None)
    return app


def update_row(app):
    def text(item):
        try:
            return item.text() if callable(item.text) else item.text
        except Exception:        # other rows need more of the app than this test sets up
            return ""
    return next(i for i in app._build_items() if "9.9.9" in text(i))


def test_update_row_installs_in_the_packaged_app(monkeypatch):
    app = make_app(monkeypatch)
    assert update_row(app).action == app._install_update
    app._installing = True
    assert update_row(app).kind == "label"           # downloading: not clickable


def test_update_row_opens_the_page_when_running_from_source(monkeypatch):
    app = make_app(monkeypatch, installable=False)
    assert update_row(app).action == app._open_update


def test_successful_download_hands_over_and_quits(monkeypatch):
    app = make_app(monkeypatch)
    launch = Mock()
    monkeypatch.setattr(selfupdate, "launch_apply", launch)
    app._installing = True
    app._finish_install(Path("C:/update/package/MouseKeeper"))
    launch.assert_called_once_with(Path("C:/update/package/MouseKeeper"), Path("D:/MouseKeeper"),
                                   os.getpid(), paused=False)
    app._save.assert_called_once()
    app._quit.assert_called_once()


def test_failed_download_falls_back_to_the_release_page(monkeypatch):
    app = make_app(monkeypatch)
    app._installing = True
    app._finish_install(UpdateError("checksum mismatch"))
    app._quit.assert_not_called()
    app._notify.assert_called_once()
    assert update_row(app).action == app._open_update


def test_tray_window_defers_ui_callbacks_to_pump():
    """Tk dispatches the tray window's messages from inside its own event loop,
    where calling back into tkinter crashes Python: the window procedure must
    only queue, and pump() run the callbacks."""
    import ctypes
    from mouse_keeper import trayicon
    calls = []
    icon = trayicon.TrayIcon("t", lambda: calls.append("left"), lambda: calls.append("right"),
                             class_name="MouseKeeperTrayTest", on_close=lambda: calls.append("close"))
    try:
        send = ctypes.WinDLL("user32").SendMessageW
        send.argtypes = (ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)
        send(icon.hwnd, trayicon.WM_TRAYICON, 0, trayicon.WM_LBUTTONUP)
        send(icon.hwnd, trayicon.WM_TRAYICON, 0, trayicon.WM_RBUTTONUP)
        send(icon.hwnd, trayicon.WM_CLOSE, 0, 0)
        assert calls == []
        icon.pump()
        assert calls == ["left", "right", "close"]
    finally:
        icon.close()
