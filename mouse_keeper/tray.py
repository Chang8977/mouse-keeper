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

from . import APP_NAME, __version__, autostart, clock, i18n, icon as icon_art, winapi, winui
from .updates import UpdateChecker
from .config import MODE_AWAKE, MODE_FORCE, MODE_SMART, Config, config_path, log_path
from .engine import Engine
from .i18n import t
from .menu import FluentMenu, Item, separator
from .trayicon import TrayIcon

#: Cadences offered in the panel. Capped below 300 s, the point at which Teams
#: decides you are away.
MODE_KEYS = {MODE_SMART: "opt_smart", MODE_FORCE: "opt_force", MODE_AWAKE: "opt_awake"}
PRESETS = {"run_for": (30, 60, 120), "pause_for": (15, 30, 60)}
CADENCE_CHOICES = (30, 45, 60, 90, 120, 180)
#: How often tray messages are drained
PUMP_MS = 50
#: How often the icon / tooltip are refreshed
REFRESH_MS = 2000
#: How often the open panel refreshes. The detail line is only accurate to the
#: second, so 1 s is plenty, and Panel.refresh compares content first and skips
#: the repaint when nothing changed.
PANEL_REFRESH_MS = 1000


class App:
    def __init__(self, config: Config | None = None) -> None:
        winui.enable_dpi_awareness()   # must happen before any window exists

        self.config = config if config is not None else Config.load()
        self._pause_time = self.config.pause_until
        self._minutes = 30
        self._showing_limit = False
        self._log_lock = threading.Lock()
        self._failure = None
        self._panel_timer = None
        i18n.set_language(self.config.language)
        self.engine = Engine(self.config, on_change=self._mark_dirty, log=self._log)

        self.root = tk.Tk()
        self.root.withdraw()

        self._icon_dir = Path(tempfile.gettempdir()) / "mouse-keeper-icons"
        self._icon_paths = icon_art.export_all(self._icon_dir)   # {variant: {state: path}}

        self.tray = TrayIcon(self._tooltip(), on_left=self._on_left_click,
                             on_right=self._on_right_click)
        self.menu = FluentMenu(self.root, self._build_items, on_closed=self._on_panel_closed)

        self.hotkey: winapi.HotKeyListener | None = None
        #: True while the hotkey row is waiting for a new key combination
        self._capturing = False
        #: (version, release page URL) once a newer release has been seen.
        #: Written by the update thread, read on the main thread; a tuple is
        #: swapped in atomically, so no lock is needed.
        self._update: tuple[str, str] | None = None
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
        #: Main, language or a custom timer page. Ten languages do
        #: not fit on one row, and the panel deliberately has no cascading
        #: submenus (see menu.py), so the list is a second page of the panel.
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
        self.engine.start()
        self._start_hotkey(self.config.hotkey)
        self.updater.start()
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
        self.root.after(PUMP_MS, self._pump_loop)

    def _refresh_loop(self) -> None:
        if not self.tray.added and self.tray.ensure():
            self._log("tray icon added")
        # Lock state and the taskbar theme are both polled rather than pushed,
        # so compare unconditionally here regardless of the dirty flag.
        if (self._dirty or self.engine.stats.stop_at or self.engine.stats.resume_at
                or self.engine.state() != self._icon_state
                or self._current_icon_variant() != self._icon_variant):
            self._dirty = False
            self._apply_state()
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
        self.tray.set_tooltip(self._tooltip())

        if (self.menu.visible and self._page == "main"
                and self._showing_limit != bool(self.engine.stats.run_until)):
            self._rebuild_panel()

        stopped = self.engine.stats.stopped_at
        if stopped and not self._auto_stop_notified:
            self._auto_stop_notified = True
            self._freshen_pause_time()
            self._notify(t("notify_autostop", when=self.engine.when_text(stopped)))
        elif not stopped:
            self._auto_stop_notified = False

        if self.engine.stats.resumed:
            self._freshen_pause_time()
            self.engine.stats.resumed = False
            self._notify(t("notify_resumed"))

        failure = ("input_failed" if self.engine.stats.input_failed else
                   "power_failed" if self.engine.stats.power_failed else None)
        if failure and failure != self._failure:
            self._notify(t(failure))
        self._failure = failure
        update = self._update if self.config.check_updates else None
        if update and update[0] != self._update_notified:
            self._update_notified = update[0]
            self._notify(t("notify_update", v=update[0]))
            # The "Update available" row is part of the item list, so a panel
            # that is open right now needs its list rebuilt to show it.
            if self.menu.visible and self._page == "main":
                self._rebuild_panel()

    def _tooltip(self) -> str:
        parts = [APP_NAME, self.engine.state_text(), t(MODE_KEYS[self.config.mode])]
        if self.config.mode != MODE_AWAKE:
            parts.append(f"{self.config.cadence_sec}s")
        countdown = self.engine.countdown()
        if countdown:
            parts.append(countdown)
        return " · ".join(parts)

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
        # Always start on the main page rather than wherever we were left
        self._page = "main"
        self._freshen_pause_time()
        # The message window has to come to the foreground first, otherwise the
        # popup cannot take focus and will never get the FocusOut that dismisses
        # it when you click elsewhere.
        self.tray.foreground()
        x, y = winapi.get_cursor_pos()
        self.menu.popup(x, y)
        if self.menu.visible and self._panel_timer is None:
            self._panel_loop()

    # ------------------------------------------------------------------
    # Panel contents
    # ------------------------------------------------------------------
    def _build_items(self) -> list[Item]:
        if self._page == "language":
            return self._language_items()
        if self._page in PRESETS:
            return self._custom_items()
        self._showing_limit = self.engine.stats.run_until is not None
        timer_rows = [self._preset_row(key) for key in PRESETS]
        if self._showing_limit:
            timer_rows.append(Item(text=t("cancel_limit"), action=self._cancel_limit))
        mouse_rows = []
        if self.config.mode != MODE_AWAKE:
            mouse_rows = [
                Item(kind="segmented", text=t("row_cadence"),
                     options=[(str(s), s) for s in CADENCE_CHOICES],
                     value=lambda: self.config.cadence_sec, on_select=self._set_cadence),
                Item(kind="toggle", text=t("row_keep_display"),
                     action=self._toggle_display, checked=lambda: self.config.keep_display_on),
            ]
        update_rows: list[Item] = []
        if self.config.check_updates and self._update:
            version, _url = self._update
            update_rows = [Item(text=lambda: t("row_update_available", v=version),
                                action=self._open_update), separator()]
        return [
            Item(kind="status",
                 text=self.engine.state_text,
                 detail=self._status_detail,
                 countdown=self.engine.countdown,
                 state=self.engine.state,
                 action=self._toggle_active),
            separator(),
            *timer_rows,
            Item(kind="segmented", text=lambda: t("row_pause_until"),
                 options=self._pause_options,
                 value=lambda: "go" if self.engine.stats.resume_at else None,
                 on_select=self._on_pause_row),
            Item(kind="segmented", text=lambda: t("row_mode"),
                 options=[(t(key), mode) for mode, key in MODE_KEYS.items()],
                 value=lambda: self.config.mode, on_select=self._set_mode),
            *mouse_rows,
            # A toggle and a -/+ stepper in one row: the check mark and label
            # switch auto-stop on and off, the chips move the time.
            Item(kind="segmented", text=lambda: t("row_autostop"),
                 options=self._auto_stop_options,
                 checked=lambda: self.config.auto_stop_enabled,
                 action=self._toggle_auto_stop,
                 on_select=self._shift_auto_stop),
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
            Item(text=lambda: t("row_open_config"), action=self._open_config_dir),
            separator(),
            *update_rows,
            Item(text=lambda: t("row_quit"), action=self._quit),
            Item(kind="label", text=f"{APP_NAME} {__version__}"),
        ]

    def _status_detail(self) -> str:
        if self.engine.stats.resume_at:
            return t(MODE_KEYS[self.config.mode])
        return self.engine.status_text()

    def _preset_row(self, key: str) -> Item:
        options = [(t("minutes", n=n), n) for n in PRESETS[key]]
        return Item(kind="segmented", text=t(key), options=[*options, (t("custom"), 0)],
                    on_select=lambda n: self._choose_timer(key, n))

    def _choose_timer(self, key: str, minutes: int) -> None:
        if not minutes:
            self._minutes = 30
            self._open_page(key)()
            return
        if key == "run_for":
            self.engine.run_for(minutes)
            self._freshen_pause_time()
        else:
            self._pause_time = self.engine.pause_for(minutes).strftime("%H:%M")
        self._page = "main"
        self._rebuild_panel()
        self._after_change()

    def _cancel_limit(self) -> None:
        self.engine.cancel_limit()
        self._after_change()

    def _custom_items(self) -> list[Item]:
        key = self._page
        run = key == "run_for"
        items = [
            Item(text=f"‹  {t('row_back')}", action=self._open_page("main")),
            separator(),
            Item(kind="segmented", text=t(key), options=lambda: [
                ("−15", -15), ("−1", -1), (t("minutes", n=self._minutes), None),
                ("+1", 1), ("+15", 15)], on_select=self._adjust_minutes),
        ]
        if run:
            items.append(Item(kind="label", text=lambda: t("planned_stop",
                when=self.engine.when_text(self.engine.preview_stop(self._minutes)))))
        items.append(Item(text=t("start_run") if run else t("opt_pause"),
                          action=lambda: self._choose_timer(key, self._minutes)))
        return items

    def _adjust_minutes(self, delta: int) -> None:
        self._minutes = max(1, min(1440, self._minutes + delta))
        self.menu.refresh(force=True)

    def _language_items(self) -> list[Item]:
        items: list[Item] = [
            Item(text=lambda: f"‹  {t('row_back')}", action=self._open_page("main")),
            separator(),
        ]
        for code, name in [("auto", t("system_language")), *i18n.available()]:
            items.append(Item(kind="toggle", text=name, action=self._set_language(code),
                              checked=self._language_is(code)))
        return items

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
        self.engine.set_mode(mode)
        self._rebuild_panel()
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
        resume = self.engine.stats.resume_at
        if resume is not None:
            self._pause_time = resume.strftime("%H:%M")
            return
        now = datetime.now()
        if clock.next_occurrence(self.config.pause_until, now).date() != now.date():
            self._pause_time = clock.suggest_resume(now)

    def _on_pause_row(self, value) -> None:
        if value == "go":
            if self.engine.stats.resume_at is not None:
                self.engine.set_active(True)          # "Resume now"
                self._freshen_pause_time()
            else:
                self.config.pause_until = self._pause_time
                when = clock.next_occurrence(self.config.pause_until, datetime.now())
                self.engine.pause_until(when)
                self._notify(t("notify_paused_until", when=self.engine.when_text(when)))
            self._after_change(save=True)
            return
        self.config.pause_until = clock.shift(self._pause_time, value,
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

    def _on_update_found(self, version: str, url: str) -> None:
        """Called on the update thread: store and flag only."""
        if not self.config.check_updates:
            return
        self._update = (version, url)
        self._dirty = True

    def _open_update(self) -> None:
        if self._update:
            self.menu.close()
            webbrowser.open(self._update[1])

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
