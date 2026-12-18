"""Our own tray icon implementation (Shell_NotifyIcon).

Why not pystray: its context menu is a native Win32 HMENU (CreatePopupMenu +
TrackPopupMenuEx) drawn by the system, with no owner-draw hook whatsoever, so
rounded corners and hover highlights are impossible. It also does not expose a
right-click callback we could use to pop up a window of our own. Hence this
layer is hand-rolled, and right-click goes to our Fluent panel.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path
from typing import Callable

from . import winapi, winui

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_CLOSE = 0x0010

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x01, 0x02, 0x04, 0x10
NIIF_NONE = 0x00

LRESULT = ctypes.c_longlong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_long
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)

# Without argtypes ctypes treats LPARAM as a 32-bit int, and the large values
# the system passes raise OverflowError -- silently, from inside the callback.
user32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT,
                                  wintypes.WPARAM, wintypes.LPARAM)
user32.DefWindowProcW.restype = LRESULT
kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
user32.CreateWindowExW.argtypes = (
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p)
user32.CreateWindowExW.restype = wintypes.HWND
user32.PeekMessageW.argtypes = (ctypes.c_void_p, wintypes.HWND,
                                wintypes.UINT, wintypes.UINT, wintypes.UINT)
user32.RegisterWindowMessageW.argtypes = (wintypes.LPCWSTR,)
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
user32.FindWindowExW.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
user32.PostMessageW.restype = wintypes.BOOL

TRAY_CLASS = "MouseKeeperTray"

# Display on / off notifications (WM_POWERBROADCAST), so the desktop cat can
# stop animating while nobody can see it.
WM_POWERBROADCAST = 0x0218
PBT_POWERSETTINGCHANGE = 0x8013
DEVICE_NOTIFY_WINDOW_HANDLE = 0


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

    def __eq__(self, other):
        return isinstance(other, GUID) and bytes(self) == bytes(other)


#: GUID_CONSOLE_DISPLAY_STATE {6FE69556-704A-47A0-8F24-C28D936FDA47}:
#: data is 0 = off, 1 = on, 2 = dimmed
GUID_CONSOLE_DISPLAY_STATE = GUID(0x6FE69556, 0x704A, 0x47A0,
                                  (ctypes.c_ubyte * 8)(0x8F, 0x24, 0xC2, 0x8D,
                                                       0x93, 0x6F, 0xDA, 0x47))


class POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [("PowerSetting", GUID), ("DataLength", wintypes.DWORD),
                ("Data", ctypes.c_ubyte * 1)]


user32.RegisterPowerSettingNotification.argtypes = (wintypes.HANDLE, ctypes.POINTER(GUID),
                                                    wintypes.DWORD)
user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
user32.UnregisterPowerSettingNotification.argtypes = (wintypes.HANDLE,)
user32.UnregisterPowerSettingNotification.restype = wintypes.BOOL


def request_close(pid: int) -> bool:
    """Ask the tray window owned by this process ID to close."""
    hwnd = None
    owner = wintypes.DWORD()
    while hwnd := user32.FindWindowExW(None, hwnd, TRAY_CLASS, None):
        if user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner)) and owner.value == pid:
            return bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))
    return False

#: Broadcast to every top-level window when the taskbar is (re)created --
#: Explorer restarting after a crash, an update or a manual restart. All tray
#: icons vanish with the old taskbar, and each program has to add its own back.
WM_TASKBARCREATED = user32.RegisterWindowMessageW("TaskbarCreated")


class WNDCLASS(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
    ]


class TrayIcon:
    """One tray icon plus one hidden message window.

    Messages are drained by ``pump()``: the caller just ticks it from tkinter's
    ``after`` loop. No extra thread, and therefore no cross-thread UI updates to
    worry about.
    """

    def __init__(self, tooltip: str, on_left: Callable[[], None],
                 on_right: Callable[[], None], class_name: str = TRAY_CLASS, *,
                 on_close: Callable[[], None] | None = None,
                 on_mouse_click: Callable[[int], None] | None = None,
                 on_display: Callable[[bool], None] | None = None):
        self._on_left = on_left
        self._on_right = on_right
        self._on_close = on_close
        self._on_mouse_click = on_mouse_click
        self._on_display = on_display
        self._display_notify = None
        self._mouse_registered = False
        self._pending: list[Callable[[], None]] = []
        self._hicon = 0
        self._icon_path: str | Path | None = None
        self._icon_size = 0
        #: Whether the icon is currently in the notification area
        self._added = False
        #: Whether it should be: set by show(), cleared by close()
        self._wanted = False
        self._msg = wintypes.MSG()

        # The WNDPROC reference must be kept alive; once it is garbage collected
        # the system callback would jump into a dangling pointer.
        self._proc = WNDPROC(self._wndproc)
        hinst = kernel32.GetModuleHandleW(None)

        wc = WNDCLASS()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        self._atom = user32.RegisterClassW(ctypes.byref(wc))
        self._wc = wc  # likewise has to stay referenced

        self.hwnd = user32.CreateWindowExW(0, class_name, class_name, 0,
                                           0, 0, 0, 0, None, None, hinst, None)
        if not self.hwnd:
            raise OSError(f"could not create the tray message window: "
                          f"{ctypes.get_last_error()}")

        self._nid = NOTIFYICONDATA()
        self._nid.cbSize = ctypes.sizeof(NOTIFYICONDATA)
        self._nid.hWnd = self.hwnd
        self._nid.uID = 1
        self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self._nid.uCallbackMessage = WM_TRAYICON
        self._nid.szTip = tooltip[:127]

        if on_display is not None:
            # Windows answers straight away with the current state, then on
            # every change. Failing to register just means "assume it is on".
            self._display_notify = user32.RegisterPowerSettingNotification(
                wintypes.HANDLE(self.hwnd), ctypes.byref(GUID_CONSOLE_DISPLAY_STATE),
                DEVICE_NOTIFY_WINDOW_HANDLE) or None

    # ------------------------------------------------------------------
    def _wndproc(self, hwnd, msg, wparam, lparam):
        if (msg == WM_POWERBROADCAST and wparam == PBT_POWERSETTINGCHANGE
                and self._on_display and lparam):
            try:
                setting = ctypes.cast(ctypes.c_void_p(lparam),
                                      ctypes.POINTER(POWERBROADCAST_SETTING)).contents
                if setting.PowerSetting == GUID_CONSOLE_DISPLAY_STATE and setting.DataLength:
                    self._on_display(setting.Data[0] != 0)   # dimmed still counts as on
            except Exception:
                pass
            return 1
        # Callbacks that touch the UI are queued and run by pump(), never from
        # here: this procedure is often called from inside Tk's own event loop
        # (it dispatches every message of the thread), and calling into
        # tkinter from there corrupts its interpreter state -- Python then dies
        # with "PyEval_RestoreThread ... thread state is NULL" on the next Tk
        # callback. That is exactly what a WM_CLOSE from --close-instance did.
        if msg == WM_CLOSE and self._on_close:
            self._pending.append(self._on_close)
            return 0
        if msg == WM_TASKBARCREATED and WM_TASKBARCREATED:
            # Without this the icon is simply gone after Explorer restarts,
            # while the app keeps running with no way to reach it.
            self._added = False
            self.ensure()
            return 0
        if msg == WM_TRAYICON:
            if lparam == WM_LBUTTONUP:
                self._pending.append(self._on_left)
            elif lparam == WM_RBUTTONUP:
                self._pending.append(self._on_right)
            return 0
        if msg == winapi.WM_INPUT and self._mouse_registered and self._on_mouse_click:
            for button in winapi.raw_mouse_clicks(lparam):
                self._on_mouse_click(button)
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def set_mouse_clicks(self, enabled: bool) -> None:
        if self._on_mouse_click and enabled != self._mouse_registered:
            if winapi.register_mouse_input(self.hwnd if enabled else None):
                self._mouse_registered = enabled

    # ------------------------------------------------------------------
    def show(self, icon_path: str | Path) -> bool:
        """Add the icon. False if the taskbar refused -- typically because it
        does not exist yet, when starting with Windows. ensure() keeps trying."""
        self.set_icon(icon_path)
        self._wanted = True
        return self.ensure()

    def ensure(self) -> bool:
        """Add the icon if it should be there but is not. Cheap; call it on a
        timer."""
        if self._wanted and not self._added:
            self._added = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(self._nid)))
        return self._added

    @property
    def added(self) -> bool:
        return self._added

    def set_icon(self, icon_path: str | Path) -> None:
        size = winui.small_icon_size(self.hwnd)
        new_icon = winui.load_icon(icon_path, size)
        if not new_icon:
            return
        self._icon_path, self._icon_size = icon_path, size
        old, self._hicon = self._hicon, new_icon
        self._nid.hIcon = new_icon
        if self._added:
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
        winui.destroy_icon(old)

    def refresh_scale(self) -> None:
        """Reload the icon if the display scaling changed since it was loaded."""
        if self._icon_path and winui.small_icon_size(self.hwnd) != self._icon_size:
            self.set_icon(self._icon_path)

    def set_tooltip(self, text: str) -> None:
        self._nid.szTip = text[:127]
        if self._added:
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))

    def notify(self, message: str, title: str) -> None:
        self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_INFO
        self._nid.szInfo = message[:255]
        self._nid.szInfoTitle = title[:63]
        self._nid.dwInfoFlags = NIIF_NONE
        if self._added:
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
        self._nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        self._nid.szInfo = ""

    def foreground(self) -> None:
        """Bring the message window to the foreground before showing the panel.

        Otherwise Windows does not consider us the foreground process, the popup
        never gains focus, and clicking elsewhere never produces the focus-out
        that dismisses it -- the panel just sits there.
        """
        user32.SetForegroundWindow(wintypes.HWND(self.hwnd))

    def pump(self) -> None:
        """Dispatch messages for **this window**.

        tkinter's mainloop makes no promise about dispatching messages for
        windows we created ourselves, so Peek/Dispatch them here.

        The second argument must be our own hwnd, as a filter. Passing None
        drains the entire thread queue -- tkinter's messages included -- and
        DispatchMessage outside Tk's notifier does not make Tk generate the
        corresponding Tk events. The result is that mouse moves and clicks are
        silently swallowed and the UI looks dead.
        """
        hwnd = wintypes.HWND(self.hwnd)
        while user32.PeekMessageW(ctypes.byref(self._msg), hwnd, 0, 0, 1):  # PM_REMOVE
            user32.TranslateMessage(ctypes.byref(self._msg))
            user32.DispatchMessageW(ctypes.byref(self._msg))
        # Clicks and close requests queued by _wndproc, run here in ordinary
        # Python context where calling tkinter is safe.
        while self._pending:
            callback = self._pending.pop(0)
            try:
                callback()
            except Exception:
                pass  # one failing callback must not stop the pump

    def close(self) -> None:
        self.set_mouse_clicks(False)
        if self._display_notify:
            user32.UnregisterPowerSettingNotification(self._display_notify)
            self._display_notify = None
        self._wanted = False
        if self._added:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
            self._added = False
        winui.destroy_icon(self._hicon)
        self._hicon = 0
        if self.hwnd:
            user32.DestroyWindow(wintypes.HWND(self.hwnd))
            self.hwnd = 0
