"""Installing a newer release from the panel.

Only for the packaged app (a folder holding MouseKeeper.exe and _internal);
run from source, the panel row just opens the release page as before.

Nothing happens until the user clicks the update row. Then:

1. ``download`` fetches the release zip and its .sha256 from this project's
   GitHub releases into %LOCALAPPDATA%\\MouseKeeper\\update, checks the hash,
   unpacks it and makes sure the new exe starts (``--smoke-test``).
2. ``launch_apply`` starts that *new* exe with ``--apply-update`` and the
   running app quits.
3. ``apply`` (in the new exe) waits for the old process to end, moves the old
   files aside into ``.previous-version`` in the install folder, copies the
   new ones in and starts the installed exe with ``--updated``. If anything
   fails on the way, the old files are put back and the old version started.
4. The updated app calls ``cleanup`` to remove the leftovers.

Only the top-level entries of the package (MouseKeeper.exe and _internal) are
touched, so anything else the user keeps in the folder stays, and only write
access to the install folder itself is needed.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable

from . import APP_NAME, __version__

REPO = "Chang8977/mouse-keeper"
#: Downloads are only ever taken from this project's own release assets
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
EXE_NAME = "MouseKeeper.exe"
#: The folder at the top of the release zip
PACKAGE_DIR = "MouseKeeper"
#: Old files are kept here until the new version has started
BACKUP_DIR = ".previous-version"
#: A release zip is about 20 MB; anything far bigger is not one
MAX_DOWNLOAD = 200 * 1024 * 1024
TIMEOUT_SEC = 30
SMOKE_TEST_SEC = 90
WAIT_FOR_EXIT_SEC = 60

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


class UpdateError(Exception):
    """A step failed; the message is for the log, not the user."""


@dataclass(frozen=True)
class Release:
    version: str
    #: The release page, shown when installing is not possible
    page: str
    #: The zip and its .sha256, when the release has both
    zip_url: str | None = None
    sha_url: str | None = None


def release_assets(version: str, assets: object) -> tuple[str | None, str | None]:
    """Pick the zip and its .sha256 out of a GitHub release's asset list."""
    zip_name = f"MouseKeeper-{version}-win64.zip"
    urls = {}
    for asset in assets if isinstance(assets, list) else []:
        if isinstance(asset, dict):
            name, url = asset.get("name"), asset.get("browser_download_url")
            if isinstance(name, str) and isinstance(url, str) and url.startswith(DOWNLOAD_PREFIX):
                urls[name] = url
    return urls.get(zip_name), urls.get(zip_name + ".sha256")


# ---------------------------------------------------------------------------
# Where things live
# ---------------------------------------------------------------------------
def install_dir() -> Path | None:
    """The folder of the running packaged app, or None when running from
    source (or as a single-file build, which cannot replace itself this way)."""
    if not getattr(sys, "frozen", False):
        return None
    folder = Path(sys.executable).resolve().parent
    if not (folder / "_internal").is_dir() or Path(sys.executable).name.lower() != EXE_NAME.lower():
        return None
    return folder


def can_install(release: Release | None) -> bool:
    return bool(release and release.zip_url and release.sha_url and install_dir())


def work_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
    return Path(base) / "MouseKeeper" / "update"


def _log(message: str) -> None:
    """Steps of an update go to update.log in the work folder: the apply step
    runs with no window and no other way to tell anyone what went wrong."""
    try:
        folder = work_dir()
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder.parent / "update.log", "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {message}\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# 1. Download, verify, unpack, smoke test
# ---------------------------------------------------------------------------
def _open(url: str):
    if not url.startswith(DOWNLOAD_PREFIX):
        raise UpdateError(f"refusing to download from {url}")
    request = urllib.request.Request(url, headers={
        "User-Agent": f"{APP_NAME.replace(' ', '')}/{__version__}"})
    return urllib.request.urlopen(request, timeout=TIMEOUT_SEC)  # noqa: S310 - checked prefix


def parse_checksum(text: str, file_name: str) -> str:
    """The hash from a 'HASH  NAME' line naming ``file_name``."""
    for line in text.splitlines():
        m = re.fullmatch(r"\s*([0-9a-fA-F]{64})\s+\*?(\S+)\s*", line)
        if m and m.group(2) == file_name:
            return m.group(1).lower()
    raise UpdateError("the .sha256 file does not list the download")


def _safe_extract(archive: Path, destination: Path) -> Path:
    """Unpack only what belongs to the package; refuse anything that would
    land outside it."""
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = PurePosixPath(info.filename.replace("\\", "/"))
            if (name.is_absolute() or ".." in name.parts or not name.parts
                    or name.parts[0] != PACKAGE_DIR or ":" in info.filename):
                raise UpdateError(f"unexpected entry in the zip: {info.filename}")
        zf.extractall(destination)
    package = destination / PACKAGE_DIR
    if not (package / EXE_NAME).is_file() or not (package / "_internal").is_dir():
        raise UpdateError("the zip does not contain a complete Mouse Keeper")
    return package


def download(release: Release, folder: Path | None = None,
             cancelled: Callable[[], bool] = lambda: False) -> Path:
    """Fetch, verify and unpack ``release``. Returns the unpacked folder holding
    the new MouseKeeper.exe. Raises UpdateError (or OSError) on any problem."""
    if not (release.zip_url and release.sha_url):
        raise UpdateError("the release has no zip or checksum")
    folder = folder or work_dir()
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    zip_name = release.zip_url.rsplit("/", 1)[-1]

    with _open(release.sha_url) as resp:
        expected = parse_checksum(resp.read(4096).decode("utf-8", "replace"), zip_name)

    archive = folder / zip_name
    digest = hashlib.sha256()
    size = 0
    with _open(release.zip_url) as resp, open(archive, "wb") as out:
        while True:
            if cancelled():
                raise UpdateError("cancelled")
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise UpdateError("the download is far larger than expected")
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != expected:
        raise UpdateError("checksum mismatch")
    _log(f"downloaded {zip_name} ({size} bytes), checksum ok")

    package = _safe_extract(archive, folder / "package")
    archive.unlink()
    result = subprocess.run([str(package / EXE_NAME), "--smoke-test"], cwd=package,
                            env=_child_env(), creationflags=CREATE_NO_WINDOW,
                            timeout=SMOKE_TEST_SEC, capture_output=True)
    if result.returncode != 0:
        raise UpdateError(f"the new version failed its self-test ({result.returncode})")
    _log(f"{release.version} unpacked and self-tested")
    return package


# ---------------------------------------------------------------------------
# 2. Hand over to the new exe
# ---------------------------------------------------------------------------
def _child_env() -> dict[str, str]:
    """An environment for starting another packaged Mouse Keeper: without
    this, PyInstaller's bootloader in the child would pick up the parent's
    unpacking details and load the wrong files."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("_PYI") and k != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _spawn(args: list[str], cwd: Path) -> None:
    subprocess.Popen(args, cwd=cwd, env=_child_env(), close_fds=True,
                     creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)


def launch_apply(package: Path, target: Path, pid: int, *, paused: bool) -> None:
    """Start the new exe in apply mode; the caller quits right after."""
    args = [str(package / EXE_NAME), "--apply-update", str(target), str(pid)]
    if paused:
        args.append("--start-paused")
    _log(f"handing over to {args[0]}")
    _spawn(args, package)


# ---------------------------------------------------------------------------
# 3. Swap the files (runs in the new exe, from the work folder)
# ---------------------------------------------------------------------------
SYNCHRONIZE = 0x00100000


def wait_for_exit(pid: int, timeout: float = WAIT_FOR_EXIT_SEC) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return True                      # already gone
    try:
        return kernel32.WaitForSingleObject(handle, int(timeout * 1000)) == 0
    finally:
        kernel32.CloseHandle(handle)


def _retry(action: Callable[[], None], seconds: float = 10.0) -> None:
    """Files of a process that just exited can stay locked for a moment
    (antivirus scans, the loader letting go): keep trying briefly."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            action()
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.25)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def swap(source: Path, target: Path) -> None:
    """Replace the package's top-level entries in ``target`` with those in
    ``source``, keeping the old ones in BACKUP_DIR. Puts everything back and
    re-raises if any step fails."""
    entries = sorted(p.name for p in source.iterdir())
    backup = target / BACKUP_DIR
    if backup.exists():
        _retry(lambda: _remove(backup))
    backup.mkdir()
    moved: list[str] = []
    copied: list[str] = []
    try:
        for name in entries:
            if (target / name).exists():
                _retry(lambda n=name: os.replace(target / n, backup / n))
                moved.append(name)
        for name in entries:
            copied.append(name)
            src, dst = source / name, target / name
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
    except BaseException:
        for name in copied:
            try:
                _remove(target / name)
            except OSError:
                pass
        for name in moved:
            try:
                os.replace(backup / name, target / name)
            except OSError:
                pass
        raise


def apply(target: Path, pid: int, *, paused: bool = False,
          source: Path | None = None) -> int:
    """Entry point of ``--apply-update``. Returns the process exit code."""
    source = source or Path(sys.executable).resolve().parent
    target = target.resolve()
    exe = target / EXE_NAME
    extra = ["--start-paused"] if paused else []
    _log(f"applying {__version__} to {target}")
    if not wait_for_exit(pid):
        _log("the old version did not exit; giving up")
        return 1
    try:
        if not exe.is_file() or source == target:
            raise UpdateError(f"{target} is not a Mouse Keeper folder")
        swap(source, target)
    except Exception as exc:
        _log(f"update failed, old version restored: {exc!r}")
        if exe.is_file():
            _spawn([str(exe), "--update-failed", *extra], target)
        return 1
    _log("files replaced, starting the new version")
    _spawn([str(exe), "--updated", *extra], target)
    return 0


# ---------------------------------------------------------------------------
# 4. Tidy up after a successful update
# ---------------------------------------------------------------------------
def cleanup(target: Path | None = None) -> threading.Thread:
    """Remove the old files and the download in the background. The apply
    process may still be exiting from the work folder, so keep trying for a
    little while."""
    target = target or install_dir()

    def run() -> None:
        for _ in range(60):
            leftovers = [work_dir()]
            if target is not None:
                leftovers.append(target / BACKUP_DIR)
            for path in leftovers:
                shutil.rmtree(path, ignore_errors=True)
            if not any(p.exists() for p in leftovers):
                return
            time.sleep(1)

    thread = threading.Thread(target=run, name="update-cleanup", daemon=True)
    thread.start()
    return thread
