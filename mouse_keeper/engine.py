"""The keep-alive engine: one long-lived background thread.

The thread stays alive even while paused, for two reasons:
  * the sleep-blocking state from ``SetThreadExecutionState`` is per-thread and
    evaporates the moment that thread exits;
  * pause/resume is just a flag flip, which is simpler and more reliable than
    starting and stopping a thread over and over.

The main loop deliberately avoids ``WM_TIMER``-style message timers: on Modern
Standby (S0 low-power idle) machines those messages can stop being delivered
once the display turns off, and a message-driven jiggler then stalls forever
(arkane-systems/mousejiggler#130). This uses a dedicated thread plus
``Event.wait``, with a stall watchdog on top so it recovers by itself after the
machine has been frozen.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from . import clock, winapi
from .config import MODE_AWAKE, MODE_SMART, Config
from .i18n import t

#: Main-loop heartbeat. Smaller means faster reaction to pause/exit.
TICK_SEC = 1.0
#: Gap between the "move out" and "move back" halves of one jiggle.
JIGGLE_GAP_SEC = 0.05
#: A tick that really took longer than this means the system was frozen/asleep.
STALL_THRESHOLD_SEC = 10.0


@dataclass
class Stats:
    jiggles: int = 0
    #: Wall-clock start of the current "running" stretch (for the uptime shown)
    started_at: float = 0.0
    last_jiggle_at: float = 0.0
    auto_stopped: bool = False   # stopped because the auto-stop time came
    input_failed: bool = False
    power_failed: bool = False
    stalls: int = 0              # how many freeze/wake events were detected
    blocked: bool = False        # currently unable to inject (locked session)
    #: When a timed pause ("pause until 13:30") ends; None when there is none
    resume_at: datetime | None = None
    relative_pause: bool = False
    # A one-off limit survives timed breaks. stop_at is the effective deadline.
    run_until: datetime | None = None
    stop_at: datetime | None = None
    stopped_at: datetime | None = None
    #: Set when a timed pause ends by itself, so the UI can say so. The UI
    #: consumes it -- resets it to False -- so it shows exactly once.
    resumed: bool = False

    @property
    def active_seconds(self) -> float:
        if not self.started_at:
            return 0.0
        # A clock change (NTP sync, manual edit) can make this negative; clamp it.
        return max(0.0, time.time() - self.started_at)


class Engine:
    def __init__(self, config: Config, on_change: Callable[[], None] | None = None,
                 log: Callable[[str], None] | None = None):
        self.config = config
        self.stats = Stats()
        self._on_change = on_change or (lambda: None)
        self._log = log or (lambda _msg: None)

        self._active = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._awake_asserted = False
        self._retry_at = 0.0
        self._last_force_jiggle = float("-inf")
        self._thread = threading.Thread(target=self._run, name="engine", daemon=True)

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self.config.start_active:
            self.set_active(True)
        self._thread.start()

    def shutdown(self) -> None:
        self._stop.set()
        self._thread.join(timeout=3.0)

    @property
    def active(self) -> bool:
        return self._active

    def _transition(self, active: bool, *, resume_at: datetime | None = None,
                    stop_at: datetime | None = None, stopped_at: datetime | None = None,
                    resumed: bool = False) -> None:
        """Apply one whole transition while holding _lock. Notify after unlocking."""
        self._active = active
        self.stats.started_at = time.time() if active else 0.0
        self.stats.resume_at = resume_at
        self.stats.relative_pause = False
        self.stats.stop_at = stop_at
        self.stats.run_until = None
        self.stats.stopped_at = stopped_at
        self.stats.auto_stopped = stopped_at is not None
        self.stats.resumed = resumed
        self.stats.blocked = False
        self.stats.input_failed = False
        self.stats.power_failed = False
        self._last_force_jiggle = float("-inf")
        self._retry_at = 0.0

    def _manual(self, value: bool | None) -> bool:
        with self._lock:
            if value is None:
                value = not self._active
            if value == self._active and self.stats.resume_at is None:
                return value
            if value and self.stats.stop_at is not None:
                self._resume_limited(datetime.now(), automatic=False)
                value = self._active
            else:
                self._transition(value, stop_at=self._deadline(datetime.now()) if value else None)
        self._log("keep-alive started" if value else "keep-alive paused")
        self._on_change()
        return value

    def set_active(self, value: bool) -> None:
        self._manual(value)

    def toggle(self) -> bool:
        return self._manual(None)

    @staticmethod
    def _duration(minutes: int) -> timedelta:
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            raise ValueError("duration must be 1 to 1440 whole minutes")
        return timedelta(minutes=minutes)

    def _effective_stop(self, now: datetime, limit: datetime | None) -> datetime | None:
        daily = self._deadline(now)
        if daily and limit:
            return min(daily, limit)
        return daily or limit

    def preview_stop(self, minutes: int) -> datetime:
        now = datetime.now()
        limit = now + self._duration(minutes)
        return self._effective_stop(now, limit) or limit

    def run_for(self, minutes: int) -> None:
        duration = self._duration(minutes)
        with self._lock:
            now = datetime.now()
            limit = now + duration
            self._transition(True, stop_at=self._effective_stop(now, limit))
            self.stats.run_until = limit
        self._log(f"timed run: {minutes} min")
        self._on_change()

    def cancel_limit(self) -> None:
        """Remove only the one-off limit, keeping a scheduled pause intact."""
        with self._lock:
            if self.stats.run_until is None:
                return
            self.stats.run_until = None
            self.stats.stop_at = (self._deadline(datetime.now())
                                  if self._active or self.stats.relative_pause else None)
        self._on_change()

    def pause_for(self, minutes: int) -> datetime:
        when = datetime.now() + self._duration(minutes)
        # A relative break never moves today's stop to tomorrow. An explicit
        # "Pause until" can still schedule a new run after the daily stop.
        self.pause_until(when, relative=True)
        return when

    def pause_until(self, when: datetime, *, relative: bool = False) -> None:
        with self._lock:
            limit = self.stats.run_until
            stop = self.stats.stop_at if limit or relative else None
            if relative and stop is None:
                stop = self._deadline(datetime.now())
            self._transition(False, resume_at=when, stop_at=stop)
            self.stats.relative_pause = relative
            self.stats.run_until = limit
        self._log(f"paused until {when:%Y-%m-%d %H:%M}")
        self._on_change()

    def auto_stop_changed(self) -> None:
        with self._lock:
            if self._active or self.stats.run_until or self.stats.relative_pause:
                self.stats.stop_at = self._effective_stop(datetime.now(), self.stats.run_until)
        self._on_change()

    def _deadline(self, start: datetime) -> datetime | None:
        if not self.config.auto_stop_enabled:
            return None
        return clock.next_occurrence(self.config.auto_stop_at, start, clock.DEFAULT_AUTO_STOP)

    def _resume_limited(self, now: datetime, automatic: bool = True) -> None:
        limit, stop = self.stats.run_until, self.stats.stop_at
        if stop is not None and now >= stop:
            self._transition(False, stopped_at=stop)
            return
        self._transition(True, stop_at=stop, resumed=automatic)
        self.stats.run_until = limit

    def countdown(self) -> str:
        """Next event, including when a timer expires during a break."""
        with self._lock:
            resume, stop = self.stats.resume_at, self.stats.stop_at
        if stop and (not resume or stop <= resume):
            when = stop
            label = t("stop_at", when=self.when_text(stop))
        elif resume:
            when = resume
            label = t("detail_resume_at", when=self.when_text(resume))
        else:
            return ""
        left = max(0, math.ceil((when - datetime.now()).total_seconds()))
        hours, rem = divmod(left, 3600)
        minutes, seconds = divmod(rem, 60)
        duration = f"{hours:02}:{minutes:02}:{seconds:02}"
        return label + " · " + t("remaining", d=duration)

    # -- Read-only views for the UI --------------------------------
    def state(self) -> str:
        """paused | locked | running"""
        if not self._active:
            return "paused"
        return "locked" if self.stats.blocked else "running"

    def state_text(self) -> str:
        state = self.state()
        if state == "paused" and self.stats.auto_stopped:
            return t("state_stopped")
        if state == "running":
            if self.stats.input_failed:
                return t("input_failed")
            if self.stats.power_failed:
                return t("power_failed")
        return t(f"state_{state}")

    def status_text(self) -> str:
        """The detail line on the status card."""
        if not self._active:
            when = self.stats.resume_at
            if when is not None:
                return t("detail_resume_at", when=self.when_text(when))
            return t("detail_limit") if self.stats.auto_stopped else t("detail_start")
        if self.stats.blocked:
            return t("detail_locked")
        if self.config.mode == MODE_AWAKE:
            return t("detail_uptime", d=_fmt_duration(self.stats.active_seconds))
        parts = [t("detail_uptime", d=_fmt_duration(self.stats.active_seconds)),
                 t("detail_injections", n=self.stats.jiggles)]
        if self.config.mode == MODE_SMART:
            parts.append(t("detail_idle", n=f"{winapi.get_idle_seconds():.0f}"))
        return " · ".join(parts)

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def _run(self) -> None:
        last_tick = time.monotonic()
        last_wall = time.time()
        try:
            while not self._stop.is_set():
                try:
                    self._tick()
                except Exception as exc:  # one bad tick must not kill keep-alive
                    self._log(f"tick failed: {exc!r}")

                self._stop.wait(TICK_SEC)

                now, now_wall = time.monotonic(), time.time()
                # Consult both clocks: on Windows monotonic can pause in some
                # sleep states, while the wall clock can jump on a time sync.
                # The larger gap is the honest estimate of the real stall.
                gap = max(now - last_tick, now_wall - last_wall)
                last_tick, last_wall = now, now_wall
                if gap >= STALL_THRESHOLD_SEC:
                    self._on_resume(gap)
        finally:
            winapi.release_awake()

    def _on_resume(self, gap: float) -> None:
        """The system was just frozen or asleep; bring everything back up.

        This is where Modern Standby machines fall over: after waking, the power
        request may no longer be in effect, and the ordinary next-tick logic
        does not necessarily restore it.
        """
        self.stats.stalls += 1
        self._log(f"system stall of ~{gap:.0f}s detected")
        # The next tick checks the deadline and desktop before requesting power.
        self._last_force_jiggle = float("-inf")
        self._on_change()

    @staticmethod
    def when_text(when: datetime) -> str:
        """'13:30' if it is today, else with the weekday: 'Mo 13:30'."""
        hhmm = when.strftime("%H:%M")
        if when.date() == datetime.now().date():
            return hhmm
        return f"{t('days_short').split()[when.weekday()]} {hhmm}"

    def _check_schedule(self) -> None:
        with self._lock:
            now = datetime.now()
            when = self.stats.resume_at
            stop = self.stats.stop_at
            if stop is not None and now >= stop:
                self._transition(False, stopped_at=stop)
            elif when is not None and now >= when and stop is not None:
                self._resume_limited(now)
            elif when is not None and now >= when:
                # Sleep may have covered the entire scheduled run.
                deadline = self._deadline(when)
                if deadline is None or now < deadline:
                    self._transition(True, stop_at=deadline, resumed=True)
                else:
                    self._transition(False, stopped_at=deadline)
            else:
                return
            resumed = self.stats.resumed
        self._log("timed pause over" if resumed else "auto-stop time reached")
        self._on_change()

    def _power(self, requested: bool, display: bool = True) -> None:
        failed = False
        if requested:
            failed = winapi.keep_awake(display=display) is False
            if not failed:
                self._awake_asserted = True
        elif self._awake_asserted:
            failed = winapi.release_awake() is False
            self._awake_asserted = failed
        if failed != self.stats.power_failed:
            self.stats.power_failed = failed
            self._log("power request failed" if failed else "power state restored")
            self._on_change()

    def _tick(self) -> None:
        self._check_schedule()
        if not self._active:
            self._power(False)
            return

        blocked = winapi.is_session_locked()
        awake_only = self.config.mode == MODE_AWAKE
        self._power(self._active and not blocked and (awake_only or self.config.keep_display_on),
                    display=not awake_only)
        if blocked != self.stats.blocked:
            self.stats.blocked = blocked
            self._log("session locked" if blocked else "session unlocked")
            self._on_change()
        if not blocked and self._active and self._should_jiggle():
            self._jiggle()

    def set_mode(self, mode: str) -> None:
        with self._lock:
            self.config.mode = mode
            self.stats.input_failed = False
            self._retry_at = 0.0
        self._on_change()

    def _should_jiggle(self) -> bool:
        if self.config.mode == MODE_AWAKE or time.monotonic() < self._retry_at:
            return False
        if self.config.mode == MODE_SMART:
            # The events we inject refresh the idle timer too, so once the user
            # walks away this condition naturally becomes true once every
            # idle_threshold_sec. While they are using the PC the idle value
            # keeps resetting, so it never fires and never steals the cursor.
            return winapi.get_idle_seconds() >= self.config.idle_threshold_sec
        now = time.monotonic()
        return (now - self._last_force_jiggle) >= self.config.interval_sec

    def _jiggle(self) -> None:
        # Finish an in-flight pair before a mode change can take effect.
        with self._lock:
            if not self._active or self.config.mode == MODE_AWAKE:
                return
            self._move_pair()
            failed = self.stats.input_failed
        if failed:
            self._log("SendInput refused by the system (foreground window may be elevated)")
        self._on_change()

    def _move_pair(self) -> None:
        px = self.config.move_pixels
        ok = winapi.send_mouse_move(px, 0)
        if ok:
            time.sleep(JIGGLE_GAP_SEC)
            ok = winapi.send_mouse_move(-px, 0)

        self._last_force_jiggle = time.monotonic()
        self.stats.input_failed = not ok
        self._retry_at = 0.0 if ok else self._last_force_jiggle + 10.0
        if ok:
            self.stats.jiggles += 1
            self.stats.last_jiggle_at = time.time()


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return t("dur_hm", h=h, m=m)
    if m:
        return t("dur_ms", m=m, s=s)
    return t("dur_s", s=s)
