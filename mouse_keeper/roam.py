"""The desktop cat's trips down to the taskbar while Mouse Keeper is paused.

Left alone for a while, the paused desktop cat naps at home, then wakes up
and jumps down to the bottom of the screen (the top edge of a bottom
taskbar), walks back and forth, sits, stretches and bats at the air, and
finally curls up there and sleeps. Any
mouse movement or click beams it back to where it was placed: it fades into
a column of light where it is and comes out of another one at home.

Pure timing and geometry: no Tk, no Win32. Positions are screen pixels;
speeds and distances are given in scene units (the cat's own 132 x 94 scene)
and scaled by the size the cat is drawn at.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from . import mascot

Bounds = tuple[int, int, int, int]
# Where the cat can walk: the bottom edge of the monitor's work area, from
# its left to its right end (left, right, ground y).
Floor = tuple[int, int, int]

# Cells of assets/status-cat/roam.png, every one facing right; WALK is the
# cut-out puppet in walk.png instead, posed by the frame's phase.
FALL, LAND, SIT, STRETCH, BAT, SLEEP = range(6)
WALK = -1
HOME = -2           # the cat back in its home scene, coming out of the light

ROAM_AFTER = (90., 90.)       # idle seconds at home before jumping down
WAKE_LEAD = 2.                # it wakes from its nap at home this long before
ROAM_FOR = (60., 90.)         # seconds of play before curling up to sleep
WALK_SPEED = 40.              # scene units per second
STRIDE = 33.                  # scene units per walk cycle (matches the paws)
HOP_SPEED = 220.              # scene units per second, up, as it jumps off
LEAP_SPEED = 45.              # scene units per second, sideways, in the air
GRAVITY = 1400.               # scene units per second squared
LAND_TIME = .32
SIT_TIME = (2., 5.)
STRETCH_TIME = 1.7
PLAY_TIME = (1.6, 2.8)
SETTLE_TIME = 1.2
MIN_WALK = 60.                # scene units
VANISH_TIME = .35             # seconds to fade into the light on the taskbar
APPEAR_TIME = .4              # and to come out of it at home


@dataclass(frozen=True)
class RoamFrame:
    """One picture of the roaming cat: a roam.png cell, which way it faces
    (1 right, -1 left), and the screen point under the middle of its feet."""
    cell: int
    facing: int
    x: float
    y: float
    sleep_age: float | None = None
    phase: float = 0.
    beam: float = 0.            # how far into the light: 0 solid, 1 gone


def feet(bounds: Bounds) -> tuple[float, float]:
    """The point under the middle of the home cat's feet."""
    x, y, width, height = bounds
    return x + width / 2, y + height * mascot.ROAM_GROUND / mascot.SCENE_HEIGHT


def window_origin(frame: RoamFrame, size: tuple[int, int]) -> tuple[int, int]:
    width, height = size
    return (round(frame.x - width / 2),
            round(frame.y - height * mascot.ROAM_GROUND / mascot.SCENE_HEIGHT))


class Roam:
    def __init__(self, now: float, *, random_delay=random.uniform) -> None:
        self._random = random_delay
        self.activity(now)

    @property
    def away(self) -> bool:
        return self._phase != "home"

    @property
    def moving(self) -> bool:
        """Whether the picture changes every frame (falling or walking)."""
        return (self._phase in ("drop", "vanish", "appear")
                or (self._phase == "play" and self._action == "walk"))

    def waking(self, now: float, floor: Floor | None) -> bool:
        """Time to wake from the nap at home: the jump is coming."""
        return self._phase == "home" and floor is not None and now >= self._start_at - WAKE_LEAD

    def activity(self, now: float, *, instant: bool = False) -> None:
        """The mouse moved or clicked: back home, and wait to roam again.
        Away on the taskbar, the cat beams back unless ``instant``."""
        self._start_at = now + self._random(*ROAM_AFTER)
        phase = getattr(self, "_phase", "home")
        if instant or phase == "home" or getattr(self, "_last", None) is None:
            self._phase = "home"
        elif phase not in ("vanish", "appear"):
            self._phase, self._since = "vanish", now

    def frame(self, now: float, home: Bounds, floor: Floor | None) -> RoamFrame | None:
        """Where the cat is, or None while it sits at home."""
        if self._phase == "vanish":
            t = (now - self._since) / VANISH_TIME
            if t < 1.:
                return replace(self._last, beam=round(t, 2))
            self._phase, self._since = "appear", self._since + VANISH_TIME
        if self._phase == "appear":
            t = (now - self._since) / APPEAR_TIME
            if t < 1.:
                x, y = feet(home)
                return RoamFrame(HOME, 1, x, y, beam=round(1. - t, 2))
            self._phase = "home"
            return None
        self._last = self._away(now, home, floor)
        return self._last

    def _away(self, now: float, home: Bounds, floor: Floor | None) -> RoamFrame | None:
        if self._phase == "home":
            if floor is None or now < self._start_at:
                return None
            self._jump(now, home, floor)
        scale = home[2] / mascot.SCENE_WIDTH
        left, right, ground = floor if floor is not None else self._floor
        half = home[2] / 2
        low, high = left + half, max(left + half, right - half)
        if self._phase == "drop":
            t = now - self._since
            y = self._y0 + (-HOP_SPEED * t + GRAVITY * t * t / 2) * scale
            self._x = min(high, max(low, self._x0 + self._facing * LEAP_SPEED * t * scale))
            if y < ground:
                return RoamFrame(FALL, self._facing, self._x, y)
            self._phase, self._since = "land", now
        if self._phase == "land":
            if now - self._since < LAND_TIME:
                return RoamFrame(LAND, self._facing, self._x, ground)
            self._phase = "play"
            self._sleep_at = now + self._random(*ROAM_FOR)
            self._next_action(now, scale, low, high)
        if self._phase == "play":
            cell = self._play(now, scale, low, high)
            if cell == WALK:
                phase = round(self._walked / (STRIDE * scale) % 1., 3)
                return RoamFrame(WALK, self._facing, self._x, ground, phase=phase)
            if cell is not None:
                return RoamFrame(cell, self._facing, self._x, ground)
            self._phase, self._since = "sleep", now
        return RoamFrame(SLEEP, self._facing, self._x, ground, sleep_age=round(now - self._since, 1))

    def _jump(self, now: float, home: Bounds, floor: Floor) -> None:
        self._floor = floor
        self._x0, self._y0 = feet(home)
        self._x = self._x0
        left, right, _ = floor
        # Leap toward the side with more room.
        self._facing = 1 if right - self._x0 >= self._x0 - left else -1
        self._phase, self._since = "drop", now
        self._action: str | None = None
        self._walked = 0.

    def _next_action(self, now: float, scale: float, low: float, high: float) -> None:
        self._since = now
        if now >= self._sleep_at:
            self._action, self._until = "settle", now + SETTLE_TIME
            return
        if self._action != "walk":
            span = high - low
            if span >= MIN_WALK * scale:
                target = low + self._random(0., 1.) * span
                if abs(target - self._x) < MIN_WALK * scale:
                    # Too close: go the same distance the other way instead.
                    target = self._x - MIN_WALK * scale if target > self._x else self._x + MIN_WALK * scale
                    if not low <= target <= high:
                        target = 2 * self._x - target
                self._target = min(high, max(low, target))
                self._facing = 1 if self._target > self._x else -1
                self._action, self._until = "walk", None
                return
        pick = self._random(0., 1.)
        if pick < .45:
            self._action, self._until = "sit", now + self._random(*SIT_TIME)
        elif pick < .7:
            self._action, self._until = "stretch", now + STRETCH_TIME
        else:
            self._action, self._until = "bat", now + self._random(*PLAY_TIME)

    def _play(self, now: float, scale: float, low: float, high: float) -> int | None:
        """The current play cell, or None once it is time to sleep."""
        for _ in range(4):
            if self._action == "walk":
                step = WALK_SPEED * scale * max(0., now - self._since)
                self._since = now
                distance = abs(self._target - self._x)
                if step < distance and now < self._sleep_at:
                    self._x += self._facing * step
                    self._walked += step
                    return WALK
                if step >= distance:
                    self._x = self._target
                self._next_action(now, scale, low, high)
                continue
            if now >= self._sleep_at and self._action != "settle":
                self._next_action(now, scale, low, high)
                continue
            if now < self._until:
                if self._action == "stretch":
                    return STRETCH
                if self._action == "bat":
                    return BAT if int((now - self._since) / .4) % 2 == 0 else SIT
                return SIT
            if self._action == "settle":
                return None
            self._next_action(now, scale, low, high)
        return SIT
