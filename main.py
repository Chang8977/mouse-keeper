"""Mouse Keeper entry point.

Usage:
    python main.py            # normal launch (lives in the tray)
    python main.py --check    # self-test: does SendInput really reset the
                              # system idle timer on this machine?

Used by the packaged app itself: --smoke-test, --close-instance PID,
--apply-update DIR PID (installing an update), --updated / --update-failed /
--start-paused (the restart after one).
"""

from __future__ import annotations

import ctypes
import sys

from mouse_keeper import APP_NAME, __version__


def _message_box(text: str, title: str = APP_NAME) -> None:
    """Say something even with no console attached (a --noconsole exe)."""
    try:
        ctypes.WinDLL("user32").MessageBoxW(None, text, title, 0x40)
    except Exception:
        print(text)


def run_self_check() -> int:
    """Verify the premise the whole tool rests on: that an injected mouse event
    resets the idle timer.

    If this fails, SendInput is being blocked by the system or by security
    software, and running anyway will not stop Teams from going away.

    Output is English regardless of the UI language -- this is a diagnostic
    aimed at whoever is troubleshooting, and the README quotes it verbatim.
    """
    import time

    from mouse_keeper import autostart, winapi

    print(f"{APP_NAME} {__version__} self-check")
    print("-" * 52)

    locked = winapi.is_session_locked()
    print(f"Session lock probe : {'locked (injection cannot land)' if locked else 'unlocked'}")
    print(f"Start with Windows : {'on' if autostart.is_enabled() else 'off'}")
    print(f"Startup command    : {autostart.launch_command()}")

    print("\nWaiting 3 s to build up some idle time - please do not touch the mouse or keyboard ...")
    time.sleep(3)

    # Read the cursor position at the last possible moment. Taking it before the
    # wait would misreport "cursor did not return" whenever the user nudges the
    # mouse during those 3 seconds.
    x, y = winapi.get_cursor_pos()
    before = winapi.get_idle_seconds()
    print(f"Cursor before      : ({x}, {y})")
    print(f"Idle before        : {before:.2f}s")

    if before < 1.0:
        print()
        print("! Input was detected during the check, so this result is not trustworthy.")
        print("  Let go of the mouse and keyboard, wait a few seconds, and run --check again.")
        return 1

    ok = winapi.send_mouse_move(1, 0)
    if ok:
        time.sleep(0.05)
        ok = winapi.send_mouse_move(-1, 0)
    time.sleep(0.1)

    after = winapi.get_idle_seconds()
    x2, y2 = winapi.get_cursor_pos()
    print(f"SendInput returned : {'ok' if ok else 'failed'}")
    print(f"Idle after         : {after:.2f}s")
    print(f"Cursor after       : ({x2}, {y2})")

    print("-" * 52)
    passed = ok and after < before and (x, y) == (x2, y2)
    if not ok:
        print("x SendInput failed - it may be blocked by security software.")
    elif after >= before:
        print("x The idle timer was not reset; this approach does not work on this machine.")
    elif (x, y) != (x2, y2):
        print("x The cursor did not return to its original spot. Either you touched the")
        print("  mouse during the check, or it sat against a screen edge (where the")
        print("  return move gets clamped). Both are harmless.")
    else:
        print("+ Self-check passed: injection works and the cursor returned exactly.")
    return 0 if passed else 1


def main() -> int:
    if "--smoke-test" in sys.argv:
        # Offline package check: no tray, input, settings, or background workers.
        try:
            from mouse_keeper import icon, mascot, tray
            from mouse_keeper.trayicon import TrayIcon

            window = TrayIcon(APP_NAME, lambda: None, lambda: None)
            window.close()
            for variant in icon.VARIANTS:
                for state in icon.STATES:
                    icon.icon_for(state, variant).close()
            # Exercise all bundled sprite sheets without sending input.
            import tkinter as tk
            from mouse_keeper import winui
            from mouse_keeper.mascot_window import MascotWindow

            root = tk.Tk()
            root.withdraw()
            try:
                layer = MascotWindow(winui.hwnd_of(root))
                try:
                    for frame in (mascot.Frame("paused", blink=.5, pupils=(1., 0.), head=(-.5, 0.)),
                                  mascot.Frame("paused", nap_age=2.5),
                                  mascot.Frame("paused", gesture=mascot.Gesture("tilt", .5)),
                                  mascot.Frame("paused", gesture=mascot.Gesture("paw", .5)),
                                  mascot.Frame("paused", gesture=mascot.Gesture("yawn", .5)),
                                  mascot.Frame("reach", grip=1.0, slide=-3.6)):
                        art = mascot.render(frame, (mascot.DISPLAY_WIDTH, mascot.DISPLAY_HEIGHT))
                        if art.getbbox() is None:
                            return 1
                        layer.draw(art, 0, 0)
                finally:
                    layer.close()
                desktop = MascotWindow(draggable=True)
                try:
                    desktop.draw(art, 0, 0)
                finally:
                    desktop.close()
            finally:
                root.destroy()
            return 0 if tray.__version__ == __version__ else 1
        except Exception:
            return 1
    if "--close-instance" in sys.argv:
        from mouse_keeper.trayicon import request_close

        try:
            pid = int(sys.argv[sys.argv.index("--close-instance") + 1])
        except (IndexError, ValueError):
            return 2
        return 0 if pid > 0 and request_close(pid) else 1
    if "--apply-update" in sys.argv:
        # Started by the previous version, from the downloaded copy: swap the
        # files once that version has exited, then start the installed exe.
        from pathlib import Path

        from mouse_keeper import selfupdate

        try:
            i = sys.argv.index("--apply-update")
            target, pid = Path(sys.argv[i + 1]), int(sys.argv[i + 2])
        except (IndexError, ValueError):
            return 2
        return selfupdate.apply(target, pid, paused="--start-paused" in sys.argv)
    if "--check" in sys.argv:
        return run_self_check()

    from mouse_keeper import i18n, winapi
    from mouse_keeper.config import Config

    try:
        if not winapi.acquire_single_instance():
            i18n.set_language("auto")
            _message_box(i18n.t("msg_already_running", app=APP_NAME))
            return 0
        config = Config.load()
        i18n.set_language(config.language)
        from mouse_keeper.tray import App

        after_update = ("updated" if "--updated" in sys.argv else
                        "failed" if "--update-failed" in sys.argv else None)
        App(config, start_paused="--start-paused" in sys.argv,
            after_update=after_update).run()
    except Exception as exc:
        _message_box(i18n.t("msg_crashed", app=APP_NAME, err=repr(exc)))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
