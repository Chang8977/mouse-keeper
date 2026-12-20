"""Transparent, non-activating Win32 surfaces for the cat."""

from __future__ import annotations

import ctypes as c
import time
from ctypes import wintypes as w
from dataclasses import dataclass

from PIL import Image

from . import mascot, roam, winapi, winui

user32 = c.WinDLL("user32", use_last_error=True)
gdi32 = c.WinDLL("gdi32", use_last_error=True)
comctl32 = c.WinDLL("comctl32", use_last_error=True)

# A floating popup, absent from the taskbar.
WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
SW_HIDE, SW_SHOWNA = 0, 8
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0001, 0x0002, 0x0010, 0x0040
ULW_ALPHA = 2
AC_SRC_ALPHA = 1
Bounds = tuple[int, int, int, int]
Point = tuple[int, int]
DESKTOP_MOTION_GAIN = .28
DESKTOP_MOTION_PIXELS = 20.
DESKTOP_MOTION_HOLD = .13

WM_CANCELMODE, WM_SETCURSOR, WM_MOUSEACTIVATE, WM_NCHITTEST = 0x001F, 0x0020, 0x0021, 0x0084
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202
WM_RBUTTONDOWN, WM_RBUTTONUP = 0x0204, 0x0205
HTCLIENT, MA_NOACTIVATE, IDC_SIZEALL = 1, 3, 32646
SM_SWAPBUTTON, VK_LBUTTON, VK_RBUTTON = 23, 1, 2
SM_CXDOUBLECLK, SM_CYDOUBLECLK, SM_CXDRAG, SM_CYDRAG = 36, 37, 68, 69
#: What the desktop cat reports besides drags: a double-click on it, and a
#: right-click (with the screen point it happened at)
TOGGLE, MENU = "toggle", "menu"
PM_REMOVE = 1
SUBCLASSPROC = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM,
                             c.c_size_t, c.c_size_t)


@dataclass(frozen=True)
class PetDrag:
    cursor: Point
    position: Point
    finished: bool


class BitmapHeader(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("width", w.LONG), ("height", w.LONG),
        ("planes", w.WORD), ("bit_count", w.WORD), ("compression", w.DWORD),
        ("size_image", w.DWORD), ("x_pixels_per_meter", w.LONG),
        ("y_pixels_per_meter", w.LONG), ("colors", w.DWORD), ("important_colors", w.DWORD),
    ]


class Blend(c.Structure):
    _fields_ = [
        ("operation", w.BYTE), ("flags", w.BYTE),
        ("opacity", w.BYTE), ("format", w.BYTE),
    ]


user32.CreateWindowExW.argtypes = (
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_int, c.c_int, c.c_int, c.c_int,
    w.HWND, w.HMENU, w.HINSTANCE, c.c_void_p,
)
user32.CreateWindowExW.restype = w.HWND
user32.UpdateLayeredWindow.argtypes = (
    w.HWND, w.HDC, c.POINTER(w.POINT), c.POINTER(w.SIZE), w.HDC, c.POINTER(w.POINT),
    w.DWORD, c.POINTER(Blend), w.DWORD,
)
user32.UpdateLayeredWindow.restype = w.BOOL
user32.DestroyWindow.argtypes = (w.HWND,)
user32.DestroyWindow.restype = w.BOOL
user32.ShowWindow.argtypes = (w.HWND, c.c_int)
user32.ShowWindow.restype = w.BOOL
user32.SetWindowPos.argtypes = (w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
user32.SetWindowPos.restype = w.BOOL
user32.GetAsyncKeyState.argtypes = (c.c_int,)
user32.GetAsyncKeyState.restype = c.c_short
user32.GetSystemMetrics.argtypes = (c.c_int,)
user32.GetSystemMetrics.restype = c.c_int
user32.GetDoubleClickTime.argtypes = ()
user32.GetDoubleClickTime.restype = w.UINT
user32.LoadCursorW.argtypes = (w.HINSTANCE, c.c_void_p)
user32.LoadCursorW.restype = w.HANDLE
user32.SetCursor.argtypes = (w.HANDLE,)
user32.SetCursor.restype = w.HANDLE
user32.PeekMessageW.argtypes = (c.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT)
user32.PeekMessageW.restype = w.BOOL
user32.DispatchMessageW.argtypes = (c.POINTER(w.MSG),)
user32.DispatchMessageW.restype = c.c_ssize_t
comctl32.SetWindowSubclass.argtypes = (w.HWND, SUBCLASSPROC, c.c_size_t, c.c_size_t)
comctl32.SetWindowSubclass.restype = w.BOOL
comctl32.RemoveWindowSubclass.argtypes = (w.HWND, SUBCLASSPROC, c.c_size_t)
comctl32.RemoveWindowSubclass.restype = w.BOOL
comctl32.DefSubclassProc.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM)
comctl32.DefSubclassProc.restype = c.c_ssize_t
gdi32.CreateCompatibleDC.argtypes = (w.HDC,)
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateDIBSection.argtypes = (
    w.HDC, c.POINTER(BitmapHeader), w.UINT, c.POINTER(c.c_void_p), w.HANDLE, w.DWORD,
)
gdi32.CreateDIBSection.restype = w.HBITMAP
gdi32.SelectObject.argtypes = (w.HDC, w.HGDIOBJ)
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.DeleteObject.argtypes = (w.HGDIOBJ,)
gdi32.DeleteObject.restype = w.BOOL
gdi32.DeleteDC.argtypes = (w.HDC,)
gdi32.DeleteDC.restype = w.BOOL


def above_panel(
    panel_x: int,
    panel_y: int,
    panel_width: int,
    area: tuple[int, int, int, int],
    preferred: tuple[int, int],
    inset: int,
    perch: int,
) -> tuple[int, int, int, int] | None:
    """Fit the scene above the panel, with a small overlap at the bottom of its bitmap."""
    left, top, right, _ = area
    pref_w, pref_h = preferred
    available = panel_y - top + perch
    factor = min(1., available / pref_h, (right - left) / pref_w, panel_width / pref_w)
    if factor < .55:
        return None
    width, height = round(pref_w * factor), round(pref_h * factor)
    x = max(left, min(panel_x + panel_width - inset - width, right - width))
    return x, panel_y + perch - height, width, height


def desktop_bounds(area: Bounds, dpi: int, position: Point | None = None) -> Bounds:
    """Fit the saved position inside the monitor's current work area."""
    left, top, right, bottom = area
    scale = min(dpi / 96, (right - left) / (mascot.DISPLAY_WIDTH + 24),
                (bottom - top) / (mascot.DISPLAY_HEIGHT + 24))
    width = max(1, round(mascot.DISPLAY_WIDTH * scale))
    height = max(1, round(mascot.DISPLAY_HEIGHT * scale))
    max_x, max_y = right - width, bottom - height
    if position is None:
        inset = round(12 * scale)
        return max_x - inset, max_y - inset, width, height
    x, y = position
    return max(left, min(x, max_x)), max(top, min(y, max_y)), width, height


class PetClicks:
    """Turns presses and releases on the desktop cat into drags, double-clicks
    and right-clicks, using the system's own drag and double-click limits.

    Kept apart from the window so the rules can be tested without one."""

    def __init__(self) -> None:
        self.events: list[tuple[str, Point]] = []
        self._last_click: tuple[Point, float] | None = None

    @staticmethod
    def beyond(a: Point, b: Point, cx: int, cy: int) -> bool:
        return abs(a[0] - b[0]) > cx // 2 or abs(a[1] - b[1]) > cy // 2

    def moved(self, pressed_at: Point, cursor: Point) -> bool:
        """Whether a press has turned into a drag: the pointer left the
        system drag rectangle, so a little jitter never moves the cat."""
        return self.beyond(pressed_at, cursor, user32.GetSystemMetrics(SM_CXDRAG),
                           user32.GetSystemMetrics(SM_CYDRAG))

    def click(self, at: Point, when: float) -> None:
        last, self._last_click = self._last_click, (at, when)
        if last is None:
            return
        where, then = last
        limit = user32.GetDoubleClickTime() / 1000
        if when - then <= limit and not self.beyond(
                where, at, user32.GetSystemMetrics(SM_CXDOUBLECLK),
                user32.GetSystemMetrics(SM_CYDOUBLECLK)):
            self._last_click = None          # a third click starts over
            self.events.append((TOGGLE, at))

    def menu(self, at: Point) -> None:
        self._last_click = None
        self.events.append((MENU, at))

    def take(self) -> list[tuple[str, Point]]:
        events, self.events = self.events, []
        return events

    def reset(self) -> None:
        self.events.clear()
        self._last_click = None


class MascotWindow:
    """A window that presents a small alpha bitmap without activating.

    ``interactive`` windows (the desktop cat) take mouse input: they can be
    double-clicked and right-clicked, and dragged while ``draggable``. Others
    (the cat above the panel) let every click through to what is underneath."""

    def __init__(self, owner: int | None = None, *, interactive: bool = False,
                 draggable: bool = False) -> None:
        flags = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
        if not interactive:
            flags |= WS_EX_TRANSPARENT
        self.hwnd = user32.CreateWindowExW(
            flags, "Static", None, WS_POPUP, 0, 0, 0, 0, owner, None, None, None
        )
        if not self.hwnd:
            raise c.WinError(c.get_last_error())
        self._dc = gdi32.CreateCompatibleDC(None)
        if not self._dc:
            error = c.WinError(c.get_last_error())
            user32.DestroyWindow(self.hwnd)
            raise error
        self._size = (0, 0)
        self._bitmap = self._original = None
        self._bits = c.c_void_p()
        self._visible = False
        self.draggable = draggable
        self._press: Point | None = None
        self._pressed_at: Point | None = None
        self._release: tuple[Point, float] | None = None
        self._dragging = False
        self.clicks = PetClicks()
        self._subclass = None
        if interactive:
            self._move_cursor = user32.LoadCursorW(None, IDC_SIZEALL)
            self._message = w.MSG()
            callback = SUBCLASSPROC(self._handle_mouse)
            if not comctl32.SetWindowSubclass(self.hwnd, callback, 1, 0):
                self.close()
                raise OSError("Cannot attach desktop pet input")
            self._subclass = callback

    def _handle_mouse(self, hwnd, message, wparam, lparam, _id, _ref) -> int:
        if message == WM_NCHITTEST:
            return HTCLIENT
        if message == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        if message == WM_SETCURSOR and self.draggable and self._move_cursor:
            user32.SetCursor(self._move_cursor)
            return 1
        if message == WM_LBUTTONDOWN:
            self._press = c.c_short(lparam).value, c.c_short(lparam >> 16).value
            self._pressed_at = winapi.get_cursor_pos()
            self._release = None
            self._dragging = False
            return 0
        if message == WM_LBUTTONUP and self._press is not None:
            self._release = winapi.get_cursor_pos(), time.monotonic()
            return 0
        if message == WM_RBUTTONDOWN:
            return 0
        if message == WM_RBUTTONUP:
            self.clicks.menu(winapi.get_cursor_pos())
            return 0
        if message == WM_CANCELMODE:
            self._press = self._release = None
        return comctl32.DefSubclassProc(hwnd, message, wparam, lparam)

    def drag(self) -> PetDrag | None:
        """Process input on the cat. Returns the drag in progress, if any;
        clicks are collected in ``clicks`` for take_events."""
        if self._subclass is None or not self._visible:
            return None
        while user32.PeekMessageW(c.byref(self._message), self.hwnd, 0, 0, PM_REMOVE):
            user32.DispatchMessageW(c.byref(self._message))
        if self._press is None:
            return None
        # The pet stays inactive. Poll the primary button after a local press
        # so dragging still works if the pointer outruns the shaped window.
        button = VK_RBUTTON if user32.GetSystemMetrics(SM_SWAPBUTTON) else VK_LBUTTON
        release = self._release
        finished = release is not None or user32.GetAsyncKeyState(button) >= 0
        cursor = release[0] if release is not None else winapi.get_cursor_pos()
        if not self._dragging and self.clicks.moved(self._pressed_at, cursor):
            self._dragging = True
        x, y = self._press
        dragging = self._dragging
        if finished:
            self._press = self._release = None
            self._dragging = False
            if not dragging:
                self.clicks.click(cursor, release[1] if release else time.monotonic())
        if not dragging or not self.draggable:
            return None
        return PetDrag(cursor, (cursor[0] - x, cursor[1] - y), finished)

    def take_events(self) -> list[tuple[str, Point]]:
        return self.clicks.take()

    def _resize(self, width: int, height: int) -> None:
        header = BitmapHeader(c.sizeof(BitmapHeader), width, -height, 1, 32)
        bits = c.c_void_p()
        bitmap = gdi32.CreateDIBSection(None, c.byref(header), 0, c.byref(bits), None, 0)
        if not bitmap or not bits:
            raise c.WinError(c.get_last_error())
        previous = gdi32.SelectObject(self._dc, bitmap)
        if not previous or previous == c.c_void_p(-1).value:
            error = c.WinError(c.get_last_error())
            gdi32.DeleteObject(bitmap)
            raise error
        if self._bitmap:
            gdi32.DeleteObject(self._bitmap)
        else:
            self._original = previous
        self._bitmap, self._bits = bitmap, bits
        self._size = width, height

    def draw(self, art: Image.Image, x: int, y: int) -> None:
        width, height = art.size
        if self._size != art.size:
            self._resize(width, height)
        data = art.convert("RGBa").tobytes("raw", "BGRa")
        c.memmove(self._bits, data, len(data))
        destination, source = w.POINT(x, y), w.POINT(0, 0)
        size = w.SIZE(width, height)
        blend = Blend(0, 0, 255, AC_SRC_ALPHA)
        if not user32.UpdateLayeredWindow(
            self.hwnd, None, c.byref(destination), c.byref(size), self._dc,
            c.byref(source), 0, c.byref(blend), ULW_ALPHA,
        ):
            raise c.WinError(c.get_last_error())

    def show(self, *, behind: int | None = None) -> None:
        if self._visible:
            return
        # The panel stays clickable even if a desktop pet is enabled at a
        # saved position that overlaps it.
        flags = SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW
        if behind is None or not user32.SetWindowPos(self.hwnd, behind, 0, 0, 0, 0, flags):
            user32.ShowWindow(self.hwnd, SW_SHOWNA)
        self._visible = True

    def hide(self) -> None:
        self._press = self._release = None
        self._dragging = False
        self.clicks.reset()
        if self._visible:
            user32.ShowWindow(self.hwnd, SW_HIDE)
            self._visible = False

    def close(self) -> None:
        if not self.hwnd:
            return
        self.hide()
        if self._subclass is not None:
            comctl32.RemoveWindowSubclass(self.hwnd, self._subclass, 1)
            self._subclass = None
        if self._bitmap:
            gdi32.SelectObject(self._dc, self._original)
            gdi32.DeleteObject(self._bitmap)
        gdi32.DeleteDC(self._dc)
        user32.DestroyWindow(self.hwnd)
        self.hwnd = None


class MascotView:
    """Animate and present a cat at the requested screen position."""

    def __init__(self, *, interactive: bool = False, draggable: bool = False,
                 track_desktop: bool = False) -> None:
        self._interactive = interactive
        self._draggable = draggable
        self._track_desktop = track_desktop
        self._window: MascotWindow | None = None
        self._animation: mascot.Animation | None = None
        self._last_draw: tuple[mascot.Frame, Bounds, bool] | None = None
        self._last_pointer: tuple[int, int] | None = None
        self._last_zones: tuple[Bounds, ...] = ()
        self._motion_until: float | None = None
        self._roam: roam.Roam | None = None
        self._unavailable = False

    @property
    def roaming(self) -> bool:
        """Falling or walking along the taskbar: worth drawing more often."""
        return self._roam is not None and self._roam.moving

    def tick(self, state: str, bounds: Bounds, *, dark: bool,
             owner: int | None = None, pointer_zone: Bounds | None = None,
             behind: int | None = None, floor: roam.Floor | None = None) -> None:
        if self._unavailable:
            return
        now = time.monotonic()
        if self._animation is None:
            self._animation = mascot.Animation(now, state)
        if self._track_desktop and self._roam is None:
            self._roam = roam.Roam(now)
        if state == self._animation.state == "paused":
            zones = (bounds, pointer_zone) if pointer_zone else (bounds,)
            self._track_pointer(now, zones)
            # The little mouse mirrors the pointer; the eyes look at the real one.
            self._animation.look(*mascot.gaze(winapi.get_cursor_pos(), bounds))
        else:
            self._last_pointer = None
            self._motion_until = None
            if self._roam is not None:
                self._roam.activity(now, instant=True)
        if (self._roam is not None and state == "paused"
                and self._roam.waking(now, floor)):
            self._animation.wake(now)
        frame = self._animation.frame(now, state)
        away = None
        if self._roam is not None and state == "paused":
            away = self._roam.frame(now, bounds, floor)
        home = away is None or away.cell == roam.HOME
        draw = (away, frame if home else None, bounds, dark)
        if draw == self._last_draw:
            return
        x, y, width, height = bounds
        try:
            if away is not None and away.cell == roam.HOME:
                # Back home, coming out of the light.
                art = mascot.teleport(mascot.render(frame, (width, height), dark=dark),
                                      away.beam, dark=dark,
                                      center=width * mascot.HOME_CAT_X / mascot.SCENE_WIDTH)
            elif away is not None:
                art = mascot.render_roam(away, (width, height), dark=dark)
                x, y = roam.window_origin(away, (width, height))
            else:
                art = mascot.render(frame, (width, height), dark=dark)
            if self._window is None:
                self._window = MascotWindow(owner, interactive=self._interactive,
                                            draggable=self._draggable)
            self._window.draw(art, x, y)
            self._window.show(behind=behind)
        except OSError:
            # The desktop and dashboard controls still work without the layer.
            self.close()
            self._unavailable = True
            return
        self._last_draw = draw

    def drag(self) -> PetDrag | None:
        return self._window.drag() if self._window is not None else None

    def events(self) -> list[tuple[str, Point]]:
        """Double-clicks (TOGGLE) and right-clicks (MENU) since the last call."""
        return self._window.take_events() if self._window is not None else []

    def set_draggable(self, draggable: bool) -> None:
        # A locked cat still takes clicks; it just no longer moves.
        self._draggable = draggable
        if self._window is not None:
            self._window.draggable = draggable

    def _track_pointer(self, now: float, zones: tuple[Bounds, ...]) -> None:
        pointer = winapi.get_cursor_pos()
        if self._track_desktop:
            self._track_desktop_pointer(pointer, now)
            return
        moved = pointer != self._last_pointer
        if not moved and zones == self._last_zones:
            return
        self._last_pointer, self._last_zones = pointer, zones
        px, py = pointer
        for x, y, width, height in zones:
            if x <= px < x + width and y <= py < y + height:
                self._animation.pointer((px - x) * 2 / width - 1,
                                        (py - y) * 2 / height - 1, now, moved=moved)
                return
        self._animation.pointer_left()
        if moved:
            self._animation.activity(now)

    def _track_desktop_pointer(self, pointer: Point, now: float) -> None:
        screen = winui.virtual_screen()
        previous = self._last_pointer
        changed = pointer != previous
        if changed and previous is not None and self._roam is not None:
            self._roam.activity(now)
        if not changed and (screen,) == self._last_zones:
            if self._motion_until is None or now < self._motion_until:
                return
        self._last_pointer, self._last_zones = pointer, (screen,)
        left, top, width, height = screen
        px, py = pointer
        position_gain = 1. - DESKTOP_MOTION_GAIN
        x = (2. * (px - left) / max(1, width - 1) - 1.) * position_gain
        y = (2. * (py - top) / max(1, height - 1) - 1.) * position_gain

        # A brief response to small movements stays visible on large desktops.
        self._motion_until = None
        if changed and previous is not None:
            dx = (px - previous[0]) / DESKTOP_MOTION_PIXELS
            dy = (py - previous[1]) / DESKTOP_MOTION_PIXELS
            x += DESKTOP_MOTION_GAIN * max(-1., min(1., dx))
            y += DESKTOP_MOTION_GAIN * max(-1., min(1., dy))
            self._motion_until = now + DESKTOP_MOTION_HOLD

        # Distribute vertical input across the mouse's whole safe travel range.
        travel = (y + 1.) / 2. * (mascot.PAUSED_MOUSE_UP + mascot.PAUSED_MOUSE_DOWN)
        offset = travel - mascot.PAUSED_MOUSE_UP
        vertical_range = mascot.PAUSED_MOUSE_UP if offset < 0. else mascot.PAUSED_MOUSE_DOWN
        self._animation.pointer(x, offset / vertical_range, now, moved=changed)

    def click(self, button: int) -> None:
        if self._roam is not None:
            self._roam.activity(time.monotonic())
        if self._animation is not None:
            self._animation.click(button, time.monotonic())

    def hide(self) -> None:
        if self._window is not None:
            self._window.hide()
        self._animation = None
        self._roam = None
        self._last_draw = None
        self._last_pointer = None
        self._motion_until = None

    def close(self) -> None:
        self.hide()
        if self._window is not None:
            self._window.close()
            self._window = None

