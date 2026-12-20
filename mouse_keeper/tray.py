"""The tray app: glue holding the tray icon, the Fluent panel and the engine.

The threading model is simple: **all UI lives on the main thread.** tkinter's
mainloop runs there, tray messages are drained by pump() from an after loop, and
the engine runs on its own background thread but only mutates data and never
touches the UI -- when a refresh is needed it just sets a flag that the
main-thread timer picks up.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from datetime import datetime
from pathlib import Path

from . import APP_NAME, __version__, autostart, clock, i18n, icon as icon_art, selfupdate, winapi, winui
from .selfupdate import Release
from .updates import UpdateChecker
from .config import MODE_FORCE, MODE_SMART, Config, config_path, log_path
from .engine import Engine
from .i18n import t
from .mascot_window import MENU, TOGGLE, Bounds, MascotView, Point, desktop_bounds
from .menu import FluentMenu, Item, separator
from .trayicon import TrayIcon

#: Cadences offered in the panel. Capped below 300 s, the point at which Teams
#: decides you are away.
CADENCE_CHOICES = (30, 45, 60, 90, 120, 180)
#: How often tray messages are drained
PUMP_MS = 50
DRAG_PUMP_MS = 16
ROAM_PUMP_MS = 33          # the desktop cat falling or walking on the taskbar
#: How often the icon / tooltip are refreshed
REFRESH_MS = 2000
#: How often to ask Windows whether something full-screen is in front
QUIET_CHECK_SEC = 0.5
#: How often the open panel refreshes. The detail line is only accurate to the
#: second, so 1 s is plenty, and Panel.refresh compares content first and skips
#: the repaint when nothing changed.
PANEL_REFRESH_MS = 1000


class App:
    #: Whether the display is on (WM_POWERBROADCAST keeps this current)
    _display_on = True
    #: The desktop cat is hidden because nobody can see it or something
    #: full-screen is in front; see _pet_is_quiet
    _pet_quiet = False
    _pet_suppressed = False
    _quiet_checked_at = float("-inf")
    #: Last tooltip handed to the tray, to skip identical updates
    _tip = ""
    #: Installing an update: downloading now / the download's outcome (a
    #: folder or an exception, handed over by the download thread) / whether
    #: it failed this session, after which the row opens the release page
    _installing = False
    _install_result: Path | BaseException | None = None
    _install_failed = False

    def __init__(self, config: Config | None = None, *, start_paused: bool = False,
                 after_update: str | None = None) -> None:
        """``start_paused``: begin paused whatever start_active says (an
        update restarting a paused app). ``after_update``: "updated" or
        "failed" when started by the updater."""
        winui.enable_dpi_awareness()   # must happen before any window exists

        self._start_paused = start_paused
        self._after_update = after_update
        self.config = config if config is not None else Config.load()
        self._pause_time = self.config.pause_until
        self._log_lock = threading.Lock()
        self._failure = None
        self._panel_timer = None
        self._quitting = False
        i18n.set_language(self.config.language)
        self.engine = Engine(self.config, on_change=self._mark_dirty, log=self._log)

        self.root = tk.Tk()
        self.root.withdraw()

        self._icon_dir = Path(tempfile.gettempdir()) / "mouse-keeper-icons"
        self._icon_paths = icon_art.export_all(self._icon_dir)   # {variant: {state: path}}

        self.tray = TrayIcon(self._tooltip(), on_left=self._on_left_click,
                             on_right=self._on_right_click,
                             on_close=lambda: self.root.after_idle(self._quit),
                             on_mouse_click=self._on_desktop_mouse_click,
                             on_display=self._on_display)
        self.menu = FluentMenu(self.root, self._build_items, on_closed=self._on_panel_closed)
        self._desktop_pet = MascotView(interactive=True,
                                      draggable=not self.config.desktop_pet_locked,
                                      track_desktop=True)
        self._desktop_placement: tuple[Bounds, bool] | None = None
        self._desktop_floor: tuple[int, int, int] | None = None

        self.hotkey: winapi.HotKeyListener | None = None
        #: True while the hotkey row is waiting for a new key combination
        self._capturing = False
        #: The newer release, once one has been seen.
        #: Written by the update thread, read on the main thread; a tuple is
        #: swapped in atomically, so no lock is needed.
        self._update: Release | None = None
        self._update_notified: str | None = None
        self.updater = UpdateChecker(enabled=lambda: self.config.check_updates,
                                     on_found=self._on_update_found, log=self._log)
        self._icon_state: str | None = None
        #: Which artwork set (light/dark taskbar) is currently shown. Tracked
        #: separately from the panel's own theme -- Windows lets the taskbar
        #: and app themes differ, see winui.taskbar_uses_dark_theme.
        self._icon_variant: str | None = None
        self._auto_stop_notified = False
        self._dirty = True
        #: Which page the panel shows: "main", "language", or "pet".
        self._page = "main"

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def run(self) -> None:
        self._icon_variant = self._current_icon_variant()
        self._icon_state = icon_art.PAUSED
        if not self.tray.show(self._icon_paths[self._icon_variant][self._icon_state]):
            # Usually the taskbar is not up yet (starting with Windows);
            # _refresh_loop keeps retrying until it is.
            self._log("tray icon not added yet, will retry")
        self.engine.start(active=False if self._start_paused else None)
        self._start_hotkey(self.config.hotkey)
        self.updater.start()
        if self._after_update == "updated":
            self._log(f"updated to {__version__}")
            selfupdate.cleanup()
            self.root.after(1500, lambda: self._notify(t("notify_updated", v=__version__)))
        elif self._after_update == "failed":
            self._install_failed = True
            self._log("update failed, still on this version (see update.log)")
            self.root.after(1500, lambda: self._notify(t("notify_update_failed")))
        self.root.after(PUMP_MS, self._pump_loop)
        self.root.after(REFRESH_MS, self._refresh_loop)
        self._log(f"{APP_NAME} {__version__} started, lang={i18n.current()}, "
                  f"config={config_path()}")
        self.root.mainloop()

    def _save(self) -> None:
        try:
            self.config.save()
        except OSError as exc:
            self._log(f"settings save failed: {exc}")
            self._notify(t("save_failed"))

    def _quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._capturing = False
        try:
            self._stop_hotkey()
            self.updater.stop()
            self.engine.shutdown()
            self._save()
            self._log("exit")
        finally:
            try:
                self.menu.close()
            finally:
                try:
                    self._desktop_pet.close()
                finally:
                    try:
                        self.tray.close()
                    finally:
                        self.root.quit()

    def _start_hotkey(self, spec: str, quiet: bool = False) -> str | None:
        """Register ``spec`` as the global hotkey. Returns the error, if any.

        An empty spec means "no hotkey" and is not an error.
        """
        self.hotkey = None
        if not spec:
            return None
        listener = winapi.HotKeyListener(spec, self._on_hotkey)
        listener.start()
        listener.wait_ready()
        if listener.error:
            self._log(f"hotkey unavailable: {listener.error}")
            if not quiet:
                self._notify(t("notify_hotkey_fail", err=listener.error))
            return listener.error
        self.hotkey = listener
        return None

    def _stop_hotkey(self) -> None:
        if self.hotkey:
            self.hotkey.stop()
            # Wait for UnregisterHotKey to have run, or re-registering the same
            # combination straight away would fail as "already taken".
            self.hotkey.join(timeout=1.0)
            self.hotkey = None

    def _on_hotkey(self) -> None:
        # The hotkey callback arrives on the hotkey thread and must not touch the
        # UI directly, so hand it back to the main thread.
        self.root.after(0, self._toggle_from_hotkey)

    def _toggle_from_hotkey(self) -> None:
        active = self.engine.toggle()
        self._notify(t("notify_started") if active else t("notify_paused"))

    # ------------------------------------------------------------------
    # Main-thread timers
    # ------------------------------------------------------------------
    def _pump_loop(self) -> None:
        self.tray.pump()
        if self._quitting:
            return
        dragging = self._tick_pet()
        self.tray.set_mouse_clicks(self._desktop_pet_is_paused())
        if self._install_result is not None:
            result, self._install_result = self._install_result, None
            self._finish_install(result)
            if self._quitting:
                return
        delay = (DRAG_PUMP_MS if dragging else
                 ROAM_PUMP_MS if self._uses_desktop_pet() and self._desktop_pet.roaming else PUMP_MS)
        self.root.after(delay, self._pump_loop)

    def _desktop_pet_is_paused(self) -> bool:
        return self._uses_desktop_pet() and self.engine.state() == "paused"

    def _uses_desktop_pet(self) -> bool:
        return self.config.show_pet and self.config.desktop_pet

    def _on_desktop_mouse_click(self, button: int) -> None:
        if self._desktop_pet_is_paused():
            self._desktop_pet.click(button)

    def _on_display(self, on: bool) -> None:
        self._display_on = on
        self._quiet_checked_at = float("-inf")      # re-check on the next tick

    def _pet_is_quiet(self) -> bool:
        """Screen off, session locked, or a full-screen app / presentation in
        front: the desktop cat would be unseen or in the way, so it hides and
        stops animating. Checked at most twice a second."""
        now = time.monotonic()
        if now - self._quiet_checked_at >= QUIET_CHECK_SEC:
            self._quiet_checked_at = now
            self._pet_quiet = not self._display_on or winui.user_is_busy()
        return self._pet_quiet

    def _tick_pet(self) -> bool:
        panel = self.menu.panel if self.menu.visible else None
        if self._uses_desktop_pet():
            if self._pet_is_quiet():
                if not self._pet_suppressed:
                    self._pet_suppressed = True
                    self._desktop_pet.hide()
                return False
            self._pet_suppressed = False
            if self._desktop_placement is None:
                self._refresh_desktop_placement()
            saved_bounds, dark = self._desktop_placement
            drag = self._desktop_pet.drag()
            bounds = self._desktop_bounds(drag.cursor, drag.position) if drag else saved_bounds
            self._desktop_pet.tick(self.engine.state(), bounds, dark=dark,
                                   behind=panel.hwnd if panel is not None else None,
                                   floor=None if drag else self._desktop_floor)
            if drag and drag.finished and bounds[:2] != saved_bounds[:2]:
                self.config.desktop_pet_position = bounds[:2]
                self._desktop_placement = bounds, dark
                self._desktop_floor = self._floor_below(bounds)
                self._save()
            for kind, (x, y) in self._desktop_pet.events():
                # Double-click: start / pause, like the tray icon's left click.
                # Right-click: the panel, opening next to the cat.
                if kind == TOGGLE:
                    self.root.after_idle(self._on_left_click)
                elif kind == MENU:
                    self.root.after_idle(self._open_panel, x, y)
            return drag is not None and not drag.finished
        self._desktop_pet.hide()
        if panel is not None:
            panel.tick_mascot()
        return False

    def _refresh_desktop_placement(self) -> None:
        position = self.config.desktop_pet_position
        bounds = self._desktop_bounds(position or (0, 0), position)
        self._desktop_placement = bounds, winui.system_uses_dark_theme()
        self._desktop_floor = self._floor_below(bounds)

    @staticmethod
    def _floor_below(bounds: Bounds) -> tuple[int, int, int] | None:
        """Where the paused cat can wander: the bottom of its monitor's work
        area, which is the top edge of a bottom taskbar."""
        x, y, width, height = bounds
        monitor = winui.monitor_at(x + width // 2, y + height // 2)
        if monitor is None:
            return None
        left, _, right, bottom = monitor[0]
        return left, right, bottom

    def _desktop_bounds(self, monitor_point: Point, position: Point | None) -> Bounds:
        monitor = winui.monitor_at(*monitor_point)
        if monitor is None:
            monitor = ((0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()),
                       winui.dpi_of(self.root))
        area, dpi = monitor
        return desktop_bounds(area, dpi, position)

    def _refresh_loop(self) -> None:
        if not self.tray.added and self.tray.ensure():
            self._log("tray icon added")
        self.tray.refresh_scale()
        # Lock state and the taskbar theme are both polled rather than pushed,
        # so compare unconditionally here regardless of the dirty flag.
        if (self._dirty or self.engine.state() != self._icon_state
                or self._current_icon_variant() != self._icon_variant):
            self._dirty = False
            self._apply_state()
        else:
            # The remaining time in the tooltip ticks down by the minute
            self._update_tooltip()
        if self._uses_desktop_pet():
            self._refresh_desktop_placement()
        self.root.after(REFRESH_MS, self._refresh_loop)

    def _panel_loop(self) -> None:
        self._panel_timer = None
        if self.menu.visible:
            self.menu.refresh()
            self._panel_timer = self.root.after(PANEL_REFRESH_MS, self._panel_loop)

    def _mark_dirty(self) -> None:
        """Called from the engine thread: sets a flag only. The actual UI update
        happens on the main thread."""
        self._dirty = True

    def _current_icon_variant(self) -> str:
        return icon_art.DARK if winui.taskbar_uses_dark_theme() else icon_art.LIGHT

    def _apply_state(self) -> None:
        state = self.engine.state()
        variant = self._current_icon_variant()
        if state != self._icon_state or variant != self._icon_variant:
            self._icon_state = state
            self._icon_variant = variant
            self.tray.set_icon(self._icon_paths[variant][state])
        self._update_tooltip()

        if self.engine.stats.auto_stopped and not self._auto_stop_notified:
            self._auto_stop_notified = True
            self._notify(t("notify_autostop", when=self.config.auto_stop_at))
        elif self.engine.active:
            self._auto_stop_notified = False

        if self.engine.stats.resumed:
            self.engine.stats.resumed = False
            self._notify(t("notify_resumed"))

        failure = ("input_failed" if self.engine.stats.input_failed else
                   "power_failed" if self.engine.stats.power_failed else None)
        if failure and failure != self._failure:
            self._notify(t(failure))
        self._failure = failure
        update = self._update if self.config.check_updates else None
        if update and update.version != self._update_notified:
            self._update_notified = update.version
            self._notify(t("notify_update_install" if self._can_install(update)
                           else "notify_update", v=update.version))
            # The "Update available" row is part of the item list, so a panel
            # that is open right now needs its list rebuilt to show it.
            if self.menu.visible and self._page == "main":
                self._rebuild_panel()

    def _tooltip(self, now: datetime | None = None) -> str:
        """'Mouse Keeper · Running · Stop at 18:00 · 2:13 left' while a stop or
        resume time is coming up, otherwise the mode and interval."""
        stats = self.engine.stats
        resume = stats.resume_at
        when = resume if resume is not None else (stats.stop_at if self.engine.active else None)
        head = f"{APP_NAME} · {self.engine.state_text()}"
        if when is None:
            mode = t("opt_smart") if self.config.mode == MODE_SMART else t("opt_force")
            return f"{head} · {mode} · {self.config.cadence_sec}s"
        now = now or datetime.now()
        # Whole minutes, rounded up: "0:01 left" until the very end, never "0:00"
        minutes = max(0, -(-int((when - now).total_seconds()) // 60))
        label = t("detail_resume_at" if resume is not None else "stop_at",
                  when=self.engine.when_text(when))
        left = t("remaining", d=f"{minutes // 60}:{minutes % 60:02d}")
        return f"{head} · {label} · {left}"

    def _update_tooltip(self) -> None:
        tip = self._tooltip()
        if tip != self._tip:
            self._tip = tip
            self.tray.set_tooltip(tip)

    def _notify(self, message: str) -> None:
        try:
            self.tray.notify(message, APP_NAME)
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Tray clicks
    # ------------------------------------------------------------------
    def _on_left_click(self) -> None:
        self.menu.close()
        self.engine.toggle()
        self._apply_state()

    def _on_right_click(self) -> None:
        self._open_panel(*winapi.get_cursor_pos())

    def _open_panel(self, x: int, y: int) -> None:
        """Open (or, if open, close) the panel with its corner at (x, y)."""
        if self._quitting:
            return
        # Always start on the main page rather than wherever we were left
        self._page = "main"
        self._freshen_pause_time()
        # The message window has to come to the foreground first, otherwise the
        # popup cannot take focus and will never get the FocusOut that dismisses
        # it when you click elsewhere.
        self.tray.foreground()
        self.menu.popup(x, y)
        if self.menu.visible and self._panel_timer is None:
            self._panel_loop()

    # ------------------------------------------------------------------
    # Panel contents
    # ------------------------------------------------------------------
    def _build_items(self) -> list[Item]:
        if self._page == "language":
            return self._language_items()
        if self._page == "pet":
            return self._pet_items()
        update_rows: list[Item] = []
        release = self._update
        if self.config.check_updates and release:
            v = release.version
            if self._installing:
                row = Item(kind="label", text=lambda: t("row_update_downloading", v=v))
            elif self._can_install(release):
                row = Item(text=lambda: t("row_update_install", v=v), action=self._install_update)
            else:
                row = Item(text=lambda: t("row_update_available", v=v), action=self._open_update)
            update_rows = [row, separator()]
        return [
            Item(kind="status",
                 text=self.engine.state_text,
                 detail=self._status_detail,
                 countdown=self.engine.countdown,
                 state=self.engine.state,
                 show_mascot=self.config.show_pet and not self.config.desktop_pet,
                 action=self._toggle_active),
            separator(),
            Item(kind="segmented", text=lambda: t("row_pause_until"),
                 options=self._pause_options,
                 value=lambda: "go" if self.engine.stats.resume_at else None,
                 on_select=self._on_pause_row),
            Item(kind="segmented", text=lambda: t("row_mode"),
                 options=[(t("opt_smart"), MODE_SMART), (t("opt_force"), MODE_FORCE)],
                 value=lambda: self.config.mode, on_select=self._set_mode),
            Item(kind="segmented", text=lambda: t("row_cadence"),
                 options=[(str(s), s) for s in CADENCE_CHOICES],
                 value=lambda: self.config.cadence_sec, on_select=self._set_cadence),
            # A toggle and a -/+ stepper in one row: the check mark and label
            # switch auto-stop on and off, the chips move the time.
            Item(kind="segmented", text=lambda: t("row_autostop"),
                 options=self._auto_stop_options,
                 checked=lambda: self.config.auto_stop_enabled,
                 action=self._toggle_auto_stop,
                 on_select=self._shift_auto_stop),
            Item(kind="toggle", text=lambda: t("row_keep_display"),
                 action=self._toggle_display,
                 checked=lambda: self.config.keep_display_on),
            separator(),
            Item(kind="toggle",
                 text=lambda: (t("row_autostart_stale") if autostart.is_stale()
                               else t("row_autostart")),
                 action=self._toggle_autostart, checked=autostart.is_enabled),
            Item(text=self._hotkey_row_text, action=self._begin_hotkey_capture),
            Item(kind="toggle", text=lambda: t("row_check_updates"),
                 action=self._toggle_updates, checked=lambda: self.config.check_updates),
            Item(kind="toggle", text=lambda: t("row_logging"), action=self._toggle_log,
                 checked=lambda: self.config.log_enabled),
            Item(text=lambda: f"{t('row_language')} · {i18n.LANGUAGES[i18n.current()][0]}",
                 action=self._open_page("language")),
            Item(text=lambda: f"{t('row_pet_settings')}  ›", action=self._open_page("pet")),
            Item(text=lambda: t("row_open_config"), action=self._open_config_dir),
            separator(),
            *update_rows,
            Item(text=lambda: t("row_quit"), action=self._quit),
            Item(kind="label", text=f"{APP_NAME} {__version__}"),
        ]

    def _status_detail(self) -> str:
        # During a timed pause the countdown already includes the resume time.
        if self.engine.stats.resume_at is not None:
            return t("opt_smart") if self.config.mode == MODE_SMART else t("opt_force")
        return self.engine.status_text()

    def _language_items(self) -> list[Item]:
        items: list[Item] = [
            Item(text=lambda: f"‹  {t('row_back')}", action=self._open_page("main")),
            separator(),
        ]
        for code, name in [("auto", t("system_language")), *i18n.available()]:
            items.append(Item(kind="toggle", text=name, action=self._set_language(code),
                              checked=self._language_is(code)))
        return items

    def _pet_items(self) -> list[Item]:
        desktop_visible = self.config.show_pet and self.config.desktop_pet
        return [
            Item(text=lambda: f"‹  {t('row_back')}", action=self._open_page("main")),
            separator(),
            Item(kind="toggle", text=lambda: t("row_show_pet"), action=self._toggle_pet,
                 checked=lambda: self.config.show_pet),
            Item(kind="toggle", text=lambda: t("row_desktop_pet"),
                 action=self._toggle_desktop_pet if self.config.show_pet else None,
                 checked=lambda: self.config.show_pet and self.config.desktop_pet),
            Item(kind="toggle", text=lambda: t("row_lock_pet_position"),
                 action=self._toggle_desktop_pet_lock if desktop_visible else None,
                 checked=lambda: desktop_visible and self.config.desktop_pet_locked),
        ]

    def _pause_options(self) -> list[tuple[str, object]]:
        step = clock.STEP_MINUTES
        timed = self.engine.stats.resume_at is not None
        go = t("opt_resume_now") if timed else t("opt_pause")
        return [("−", -step), (self._pause_time, None), ("+", step), (go, "go")]

    def _auto_stop_options(self) -> list[tuple[str, object]]:
        step = clock.STEP_MINUTES
        return [("−", -step), (self.config.auto_stop_at, None), ("+", step)]

    def _hotkey_row_text(self) -> str:
        if self._capturing:
            return t("row_hotkey_capture")
        key = winapi.format_hotkey(self.config.hotkey) if self.config.hotkey else t("opt_off")
        return f"{t('row_hotkey')} · {key}"

    # -- Panel callbacks ------------------------------------------------
    # Segmented controls and toggles are "change it and keep looking" actions,
    # so they repaint the panel instead of dismissing it.
    def _toggle_active(self) -> None:
        self.engine.toggle()
        self._after_change()

    def _set_mode(self, mode: str) -> None:
        self.config.mode = mode
        self._after_change(save=True)

    def _set_cadence(self, seconds: int) -> None:
        self.config.set_cadence(seconds)
        self._after_change(save=True)

    def _toggle_auto_stop(self) -> None:
        self.config.auto_stop_enabled = not self.config.auto_stop_enabled
        self._auto_stop_edited()

    def _shift_auto_stop(self, delta: int) -> None:
        self.config.auto_stop_at = clock.shift(self.config.auto_stop_at, delta,
                                               clock.DEFAULT_AUTO_STOP)
        # Setting a time is a clear sign of wanting it, so it switches on too
        self.config.auto_stop_enabled = True
        self._auto_stop_edited()

    def _auto_stop_edited(self) -> None:
        self.engine.auto_stop_changed()
        self._save()
        self._after_change()

    def _toggle_display(self) -> None:
        self.config.keep_display_on = not self.config.keep_display_on
        self._after_change(save=True)

    def _toggle_log(self) -> None:
        self.config.log_enabled = not self.config.log_enabled
        self._after_change(save=True)

    def _toggle_pet(self) -> None:
        self.config.show_pet = not self.config.show_pet
        self._pet_settings_changed()

    def _toggle_desktop_pet(self) -> None:
        self.config.desktop_pet = not self.config.desktop_pet
        self._pet_settings_changed()

    def _toggle_desktop_pet_lock(self) -> None:
        self.config.desktop_pet_locked = not self.config.desktop_pet_locked
        self._desktop_pet.set_draggable(not self.config.desktop_pet_locked)
        self._pet_settings_changed()

    def _pet_settings_changed(self) -> None:
        self._desktop_placement = None
        self._desktop_pet.hide()
        self._save()
        self._rebuild_panel()

    def _after_change(self, save: bool = False) -> None:
        if save:
            self._save()
        self._apply_state()
        # The user just clicked, so this must show immediately and not go down
        # the "skip when unchanged" path.
        self.menu.refresh(force=True)

    def _open_page(self, page: str):
        def handler():
            self._page = page
            self._rebuild_panel()
        return handler

    # -- Pause until ----------------------------------------------------
    def _freshen_pause_time(self) -> None:
        """If the remembered time has already gone by today, offer one shortly
        ahead instead -- otherwise a quick click would pause until tomorrow."""
        self._pause_time = self.config.pause_until
        if self.engine.stats.resume_at is not None:
            return
        now = datetime.now()
        if clock.next_occurrence(self.config.pause_until, now).date() != now.date():
            self._pause_time = clock.suggest_resume(now)

    def _on_pause_row(self, value) -> None:
        self.config.pause_until = self._pause_time
        if value == "go":
            if self.engine.stats.resume_at is not None:
                self.engine.set_active(True)          # "Resume now"
            else:
                when = clock.next_occurrence(self.config.pause_until, datetime.now())
                self.engine.pause_until(when)
                self._notify(t("notify_paused_until", when=self.engine.when_text(when)))
            self._after_change(save=True)
            return
        self.config.pause_until = clock.shift(self.config.pause_until, value,
                                              clock.DEFAULT_PAUSE_UNTIL)
        self._pause_time = self.config.pause_until
        if self.engine.stats.resume_at is not None:
            # Adjusting while a timed pause runs moves its end
            self.engine.pause_until(
                clock.next_occurrence(self.config.pause_until, datetime.now()))
        self._after_change(save=True)

    # -- Hotkey ---------------------------------------------------------
    def _begin_hotkey_capture(self) -> None:
        if self._capturing:
            return
        self._capturing = True
        # Release the current hotkey first: while it is registered, pressing it
        # again would toggle keep-alive instead of reaching the panel.
        self._stop_hotkey()
        self.menu.key_handler = self._on_capture_key
        self._after_change()

    def _on_capture_key(self, event) -> bool:
        if not self._capturing:
            return False
        # Tk on Windows reports the Win32 virtual-key code as the keycode
        vk = event.keycode
        if winapi.is_modifier_vk(vk):
            return True                       # wait for the main key
        mods = winapi.held_modifiers()
        if not mods and event.keysym == "Escape":
            self._end_hotkey_capture(None)
            return True
        if not mods and event.keysym == "BackSpace":
            self._end_hotkey_capture("")
            return True
        spec = winapi.hotkey_spec(mods, vk)
        if spec is None:
            return True                       # not a bindable key; keep waiting
        if not winapi.valid_combination(mods, vk):
            self._notify(t("notify_hotkey_needs_mod"))
            return True
        self._end_hotkey_capture(spec)
        return True

    def _end_hotkey_capture(self, spec: str | None) -> None:
        """spec: the new hotkey, "" to turn it off, None to cancel."""
        if not self._capturing:
            return
        self._capturing = False
        self.menu.key_handler = None
        old = self.config.hotkey
        if spec is None or spec == old:
            self._start_hotkey(old)
        elif spec == "":
            self.config.hotkey = ""
            self._save()
            self._log("hotkey turned off")
            self._notify(t("notify_hotkey_off"))
        else:
            err = self._start_hotkey(spec, quiet=True)
            if err:
                self._notify(t("notify_hotkey_fail", err=err))
                self._start_hotkey(old)
            else:
                self.config.hotkey = spec
                self._save()
                self._log(f"hotkey set to {spec}")
                self._notify(t("notify_hotkey_set", combo=winapi.format_hotkey(spec)))
        self._after_change()

    def _on_panel_closed(self) -> None:
        if self._panel_timer is not None:
            self.root.after_cancel(self._panel_timer)
            self._panel_timer = None
        # Clicking away mid-capture means "never mind"
        if self._capturing:
            self._end_hotkey_capture(None)

    # -- Updates --------------------------------------------------------
    def _toggle_updates(self) -> None:
        self.config.check_updates = not self.config.check_updates
        if self.config.check_updates:
            self.updater.poke()
        else:
            self._update = None
            self._update_notified = None
            self._rebuild_panel()
        self._after_change(save=True)

    def _on_update_found(self, release: Release) -> None:
        """Called on the update thread: store and flag only."""
        if not self.config.check_updates:
            return
        self._update = release
        self._dirty = True

    def _open_update(self) -> None:
        if self._update:
            self.menu.close()
            webbrowser.open(self._update.page)

    def _can_install(self, release: Release) -> bool:
        return not self._install_failed and selfupdate.can_install(release)

    def _install_update(self) -> None:
        """Download, check and unpack the new version in the background; the
        pump loop picks up the result (_finish_install)."""
        release = self._update
        if self._installing or release is None:
            return
        self._installing = True
        self._log(f"installing update {release.version}")
        self._rebuild_panel()

        def work() -> None:
            try:
                result: Path | BaseException = selfupdate.download(
                    release, cancelled=lambda: self._quitting)
            except BaseException as exc:      # noqa: BLE001 - reported on the main thread
                result = exc
            self._install_result = result

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _finish_install(self, result: Path | BaseException) -> None:
        self._installing = False
        if not isinstance(result, BaseException):
            try:
                self._save()
                selfupdate.launch_apply(result, selfupdate.install_dir(), os.getpid(),
                                        paused=not self.engine.active)
            except OSError as exc:
                result = exc
            else:
                self._log("update downloaded, restarting into the new version")
                self._quit()
                return
        self._log(f"update failed: {result!r}")
        self._install_failed = True
        self._notify(t("notify_update_failed"))
        self._rebuild_panel()

    def _language_is(self, code: str):
        return lambda: self.config.language == code

    def _set_language(self, code: str):
        def handler():
            self.config.language = code
            self._save()
            i18n.set_language(code)
            # Fonts are chosen per language, so they must be rebuilt after a
            # switch or some scripts render as tofu boxes.
            self.menu.rebuild_fonts()
            self._page = "main"
            self._apply_state()
            self._rebuild_panel()
        return handler

    def _rebuild_panel(self) -> None:
        """Switching page or language replaces the whole item list, so a plain
        repaint is not enough."""
        if self.menu.panel is not None:
            self.menu.panel.set_items(self._build_items())
        self.menu.refresh(force=True)

    def _toggle_autostart(self) -> None:
        try:
            # If the path changed, is_enabled() is false and this rewrites the
            # entry with the correct one.
            enabled = autostart.toggle()
        except OSError as exc:
            self._log(f"failed to change startup entry: {exc}")
            self._notify(t("notify_autostart_fail", err=exc))
            return
        self._log(f"startup entry: {'on' if enabled else 'off'}")
        self._notify(t("notify_autostart_on") if enabled else t("notify_autostart_off"))

    def _open_config_dir(self) -> None:
        path = config_path().parent
        path.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(path)  # noqa: S606 - opens Explorer on a path we built
        except Exception:
            subprocess.Popen(["explorer", str(path)])

    # ------------------------------------------------------------------
    def _log(self, message: str) -> None:
        if not self.config.log_enabled:
            return
        try:
            path = log_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            stamp = time.strftime("%Y-%m-%d %H:%M:%S")
            with self._log_lock:
                if path.exists() and path.stat().st_size >= 1024 * 1024:
                    path.replace(path.with_suffix(".log.1"))
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(f"[{stamp}] {message}\n")
        except OSError:
            pass
