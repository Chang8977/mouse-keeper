"""Tk-independent timing and sprite composition for the status card cat."""

from __future__ import annotations

import math
import random
import sys
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

SCENE_WIDTH, SCENE_HEIGHT = 132, 94
DISPLAY_WIDTH, DISPLAY_HEIGHT = 116, 83
GRIP_IN, GRIP_OUT, NUDGE_TIME = .39, .31, .42
NUDGE_INTERVAL = (5., 10.)
AMBIENT = {"blink": (3., 7., .21), "tail": (8., 16., .8)}
GESTURES = {"tilt": 1.35, "paw": 1.25, "yawn": 1.85}
GESTURE_DELAY = (9., 18.)
GESTURE_STILLNESS = 2.2
NAP_DELAY = (45., 75.)
PAUSED_MIN_X, PAUSED_MAX_X = 24., 37.5
PAUSED_MOUSE_UP, PAUSED_MOUSE_DOWN = 13., 1.6
MOUSE_X, MOUSE_Y = 39.5, 82.


def _ease(progress: float) -> float:
    progress = max(0., min(1., progress))
    return progress**2 * (3. - 2. * progress)


def _follow(position: tuple[float, float], target: tuple[float, float],
            elapsed: float, rate: float) -> tuple[float, float]:
    blend = 1. - math.exp(-elapsed * rate)
    return tuple(
        goal if abs(current - goal) < .008 else current + (goal - current) * blend
        for current, goal in zip(position, target)
    )


@dataclass(frozen=True)
class Gesture:
    kind: str
    progress: float
    direction: int = 1


@dataclass(frozen=True)
class Frame:
    pose: str
    pointer_x: float = 0.
    pointer_y: float = 0.
    grip: float = 0.
    slide: float = 0.
    blink: float = 0.
    tail: float = 0.
    button: int = 0
    pressure: float = 0.
    pupils: tuple[float, float] = (0., 0.)
    head: tuple[float, float] = (0., 0.)
    nap_age: float | None = None
    gesture: Gesture | None = None


class Animation:
    """Drive the decorative motion of a visible status card."""

    def __init__(self, now: float, state: str, *, random_delay=random.uniform):
        self.state = state
        self._random_delay = random_delay
        self._grip_from = self._grip_to = float(state == "running")
        self._grip_start = self._grip_end = now
        self._nudge_at: float | None = None
        self._next_nudge = now + random_delay(*NUDGE_INTERVAL) if state == "running" else None
        self._ambient: tuple[str, float] | None = None
        self._last_gesture: str | None = None
        self._tilt_direction = -1
        self._due = {kind: now + random_delay(low, high)
                     for kind, (low, high, _) in AMBIENT.items()}
        self._target = self._mouse_position = (0., 0.)
        self._pupils = self._head = (0., 0.)
        self._last_frame = now
        self._last_pointer = -math.inf
        self._click: tuple[int, float] | None = None
        self._nap_started: float | None = None
        self._reset_nap(now)

    def pointer(self, x: float, y: float, now: float, *, moved: bool = True) -> None:
        if self.state != "paused":
            return
        self._target = (max(-1., min(1., x)), max(-1., min(1., y)))
        if moved:
            self.activity(now)

    def pointer_left(self) -> None:
        self._target = (0., 0.)

    def click(self, button: int, now: float) -> None:
        if self.state == "paused" and button in (1, 3):
            self.activity(now)
            self._click = (button, now)

    def activity(self, now: float) -> None:
        if self._nap_started is not None:
            self._reset_nap(now)
        self._idle_since = self._last_pointer = now
        if self._ambient and self._ambient[0] != "blink":
            self._ambient = None

    def _reset_nap(self, now: float) -> None:
        self._idle_since = now
        self._nap_started = None
        self._nap_after = self._random_delay(*NAP_DELAY)
        self._next_gesture = now + self._random_delay(*GESTURE_DELAY)

    def _nap_age(self, now: float) -> float | None:
        if now - self._idle_since < self._nap_after:
            return None
        if self._nap_started is None:
            self._nap_started = now
            self._ambient = None
        return round(now - self._nap_started, 1)

    def _grip(self, now: float) -> float:
        if now >= self._grip_end:
            return self._grip_to
        t = _ease((now - self._grip_start) / (self._grip_end - self._grip_start))
        return self._grip_from + t * (self._grip_to - self._grip_from)

    def _change_state(self, now: float, state: str) -> None:
        self._grip_from = self._grip(now)
        self._grip_to = float(state == "running")
        self._grip_start = now
        duration = GRIP_IN if self._grip_to else GRIP_OUT
        self._grip_end = now + duration * abs(self._grip_to - self._grip_from)
        self.state = state
        self._ambient = self._nudge_at = self._click = None
        self._next_nudge = now + self._random_delay(*NUDGE_INTERVAL) if state == "running" else None
        self.pointer_left()
        self._pupils = self._head = (0., 0.)
        self._reset_nap(now)

    def _idle_motion(self, now: float) -> tuple[float, float, Gesture | None]:
        if self._ambient:
            kind, start = self._ambient
            duration = GESTURES[kind] if kind in GESTURES else AMBIENT[kind][2]
            t = (now - start) / duration
            if t < 1:
                if kind == "tail":
                    return 0., .22 * math.sin(2 * math.pi * t) * math.sin(math.pi * t), None
                if kind == "blink":
                    blink = _ease(t / .38) if t < .38 else 1. if t < .52 else _ease((1 - t) / .48)
                    return blink, 0., None
                return 0., 0., Gesture(kind, round(t, 2), self._tilt_direction)
            self._ambient = None
        if (self.state == "paused" and now >= self._next_gesture
                and now - self._idle_since >= GESTURE_STILLNESS
                and now + max(GESTURES.values()) < self._idle_since + self._nap_after):
            options = [name for name in GESTURES if name != self._last_gesture]
            index = min(len(options) - 1, int(self._random_delay(0., len(options))))
            kind = self._last_gesture = options[index]
            if kind == "tilt":
                self._tilt_direction *= -1
            self._ambient = kind, now
            self._next_gesture = now + GESTURES[kind] + self._random_delay(*GESTURE_DELAY)
            return 0., 0., Gesture(kind, 0., self._tilt_direction)
        for kind in sorted(self._due, key=self._due.get):
            low, high, span = AMBIENT[kind]
            if now < self._due[kind] or (kind == "tail" and now - self._last_pointer < .5):
                continue
            if self._next_nudge is not None and now + span + .05 >= self._next_nudge:
                continue
            self._ambient = (kind, now)
            self._due[kind] = now + self._random_delay(low, high)
            break
        return 0., 0., None

    def frame(self, now: float, state: str) -> Frame:
        if state != self.state:
            self._change_state(now, state)

        elapsed = max(0., now - self._last_frame)
        self._last_frame = now
        self._mouse_position = _follow(self._mouse_position, self._target, elapsed, 11.)
        if state == "paused":
            self._pupils = _follow(self._pupils, self._target, elapsed, 26.)
            self._head = _follow(self._head, self._pupils, elapsed, 3.7)

        grip = self._grip(now)
        reaching = now < self._grip_end
        if self._nudge_at is not None and now - self._nudge_at >= NUDGE_TIME:
            self._nudge_at = None
        if self._next_nudge is not None and now >= self._next_nudge and not reaching:
            self._nudge_at = now
            self._next_nudge = now + self._random_delay(*NUDGE_INTERVAL)
            self._ambient = None
        slide = 0.
        if self._nudge_at is not None:
            slide = -3.6 * math.sin(math.pi * (now - self._nudge_at) / NUDGE_TIME)

        nap_age = self._nap_age(now) if state == "paused" and not reaching else None
        blink = tail = 0.
        gesture = None
        if reaching or self._nudge_at is not None or state == "locked":
            self._ambient = None
        elif nap_age is None:
            blink, tail, gesture = self._idle_motion(now)
        button, pressure = 0, 0.
        if self._click:
            button, started = self._click
            t = now - started
            if t >= .23:
                self._click = None
                button = 0
            else:
                pressure = max(0., min(1., t / .028, (.23 - t) / .060))
        pose = "reach" if grip >= .82 else "lift" if grip >= .11 else (
            "rest" if reaching or state == "locked" else "paused")
        pupils = tuple(round(value, 2) for value in self._pupils)
        head = tuple(round(value, 2) for value in self._head)
        return Frame(pose, round(self._mouse_position[0], 2), round(self._mouse_position[1], 2),
                     round(grip, 2), round(slide, 2), round(blink, 2), round(tail, 3),
                     button, round(pressure, 2), pupils=pupils, head=head, nap_age=nap_age,
                     gesture=gesture)


# All sprites are 2x renders of the approved prototype. Faces are laid out
# by blink, vertical turn, then horizontal turn. Each eyes tile stores the
# visible left iris in red and the visible right iris in green.
SHEETS = {
    "seated": (6, 132, 94),
    "face": (9, 62, 48),
    "eyes": (9, 62, 48),
    "working": (6, 132, 94),
    "mouse": (7, 28, 24),
}


@lru_cache(maxsize=len(SHEETS))
def _sheet(name: str) -> Image.Image:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    with Image.open(root / "assets" / "status-cat" / (name + ".png")) as image:
        return image.convert("RGBA")


@lru_cache(maxsize=96)
def _sprite(name: str, index: int) -> Image.Image:
    columns, width, height = SHEETS[name]
    width, height = width * 2, height * 2
    x, y = index % columns * width, index // columns * height
    return _sheet(name).crop((x, y, x + width, y + height))


def _tail_index(angle: float) -> int:
    return max(0, min(10, round(angle / .036) + 5))


@lru_cache(maxsize=225)
def _eye_masks(index: int) -> tuple[Image.Image, Image.Image]:
    eye_art = _sprite("eyes", index)
    red, green, _, alpha = eye_art.split()
    return ImageChops.multiply(red, alpha), ImageChops.multiply(green, alpha)


def _paused_face(frame: Frame, blink: int) -> Image.Image:
    yaw, pitch = frame.head
    x, y = round((yaw + 1) * 4), round((pitch + 1) * 2)
    turn = y * 9 + x
    index = blink * 45 + turn
    face = _sprite("face", index)
    if blink == 4:
        return face

    composed = face.copy()
    look_x, look_y = frame.pupils
    for iris, opening in zip(_eye_masks(turn), _eye_masks(index)):
        left, top, right, bottom = iris.getbbox()
        width, height = right - left, bottom - top
        px = (left + right) / 2 + width * (-.16 + .16 * look_x)
        py = (top + bottom) / 2 + height * (.07 + .115 * look_y)
        rx, ry = width * .135, height * .35
        eye = Image.new("RGBA", face.size)
        draw = ImageDraw.Draw(eye)
        draw.ellipse((px - rx, py - ry, px + rx, py + ry), fill="#211f16")
        highlight = rx * .54
        hx, hy = px - rx * .85, py - ry * .69
        draw.ellipse((hx - highlight, hy - highlight, hx + highlight, hy + highlight),
                     fill="#f4f2cb")
        eye.putalpha(ImageChops.multiply(eye.getchannel("A"), opening))
        composed.alpha_composite(eye)
    return composed


def _sleeping_cat(out: Image.Image, frame: Frame, age: float, dark: bool) -> None:
    doze = _ease(age / 1.9)
    breath = (.5 + .5 * math.sin(age * 1.65)) * doze
    body = _sprite("seated", _tail_index(0.))
    drop = round(2 * breath)
    if drop:
        body = body.resize((body.width, body.height - drop), Image.Resampling.BICUBIC)
    out.alpha_composite(body, (0, drop))

    sleepy = replace(frame, pupils=(0., .28), head=(frame.head[0] * (1. - doze), doze * .60))
    lids = min(1., doze + math.sin(doze * 2 * math.pi) ** 2 * .15)
    out.alpha_composite(_paused_face(sleepy, round(lids * 4)), (78, round(doze * 5 + breath)))
    if age < 1.9:
        return

    draw = ImageDraw.Draw(out)
    for delay, size in ((0., 4), (.65, 6)):
        progress = ((age - 1.9 + delay) / 2.2) % 1.
        opacity = round(225 * math.sin(math.pi * progress))
        ink = (224, 239, 230, opacity) if dark else (56, 89, 78, opacity)
        x, y = 194 + round(15 * progress), 67 - round(21 * progress)
        draw.line((x, y, x + size, y, x, y + size, x + size, y + size), fill=ink, width=2)


def _lifted_paw(body: Image.Image, amount: float) -> Image.Image:
    # Warp just the front paw and lower foreleg, with the shoulder and
    # neighboring paws fixed at the edges of the mesh.
    xs = (145, 151, 159, 167, 175)
    ys = (112, 132, 149, 163, 178, 188)
    horizontal = (0., .38, 1., .8, 0.)
    vertical = (0., .13, .58, 1., .56, 0.)
    points = {}
    for x, width_weight in zip(xs, horizontal):
        for y, height_weight in zip(ys, vertical):
            stretch = width_weight * height_weight * amount
            points[x, y] = (x - 3.4 * stretch, y + 14. * stretch)
    left, top = xs[0], ys[0]
    mesh = []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            box = (x0 - left, y0 - top, x1 - left, y1 - top)
            quad = (*points[x0, y0], *points[x0, y1], *points[x1, y1], *points[x1, y0])
            mesh.append((box, quad))
    region = body.transform((xs[-1] - left, ys[-1] - top), Image.Transform.MESH,
                            mesh, Image.Resampling.BICUBIC)
    posed = body.copy()
    posed.paste(region, (left, top))
    return posed


def _yawning_face(frame: Frame, amount: float) -> Image.Image:
    yaw = frame.head[0] * (1. - .82 * amount)
    pitch = frame.head[1] * (1. - amount) - .22 * amount
    yawn = replace(frame, head=(yaw, pitch))
    face = _paused_face(yawn, round(3.6 * amount)).copy()
    x, y = 64. + 6. * yaw, 68.5 + 4. * pitch
    rx, ry = 2.2 + 3. * amount, 6.5 * amount
    alpha = round(245 * _ease(amount / .38))
    mouth = Image.new("RGBA", face.size)
    draw = ImageDraw.Draw(mouth)
    draw.ellipse((x - rx, y - ry, x + rx, y + ry), fill=(67, 38, 37, alpha))
    if amount > .42:
        draw.ellipse((x - rx * .68, y + ry * .1, x + rx * .68, y + ry * .75),
                     fill=(181, 112, 114, alpha))
    face.alpha_composite(mouth)
    return face


def _awake_cat(out: Image.Image, frame: Frame, blink: int) -> None:
    body = _sprite("seated", _tail_index(frame.tail))
    face = _paused_face(frame, blink)
    y = 0
    if frame.gesture:
        kind, progress = frame.gesture.kind, frame.gesture.progress
        amount = _ease(min(progress / .30, (1. - progress) / .38))
        if amount > 0.:
            if kind == "tilt":
                angle = 11. * amount * frame.gesture.direction
                face = face.rotate(angle, center=(65, 80), resample=Image.Resampling.BICUBIC)
            elif kind == "paw":
                body = _lifted_paw(body, amount)
            elif kind == "yawn":
                face = _yawning_face(frame, amount)
                y = -round(2. * amount)
    out.alpha_composite(body)
    out.alpha_composite(face, (78, y))


def render(frame: Frame, size: tuple[int, int], *, dark: bool = False) -> Image.Image:
    """Composite only the small status card scene, leaving panel repaint to Tk."""
    out = Image.new("RGBA", (SCENE_WIDTH * 2, SCENE_HEIGHT * 2))
    shade = (24, 33, 35, 100) if dark else (120, 154, 133, 60)

    mouse_x = PAUSED_MIN_X + (PAUSED_MAX_X - PAUSED_MIN_X) * (frame.pointer_x + 1) / 2
    mouse_x += (MOUSE_X - mouse_x) * frame.grip + frame.slide
    vertical_range = PAUSED_MOUSE_UP if frame.pointer_y < 0 else PAUSED_MOUSE_DOWN
    mouse_y = MOUSE_Y + frame.pointer_y * vertical_range * (1 - frame.grip)

    ImageDraw.Draw(out).ellipse((30, 162, 246, 172), fill=shade)
    pressure = round(frame.pressure * 3)
    button = (3 if frame.button == 3 else 0) + pressure if pressure else 0
    out.alpha_composite(_sprite("mouse", button), (round(2 * mouse_x - 28), round(2 * mouse_y - 24)))

    blink = round(frame.blink * 4)
    if frame.nap_age is not None:
        _sleeping_cat(out, frame, frame.nap_age, dark)
    elif frame.pose == "paused":
        _awake_cat(out, frame, blink)
    else:
        if frame.pose == "reach":
            slide = max(0, min(12, round(-frame.slide * 12 / 3.6)))
            index = 16 + slide if slide else 12 + blink if blink else 2 + _tail_index(frame.tail)
        else:
            index = 0 if frame.pose == "lift" else 1
        out.alpha_composite(_sprite("working", index))
    return out.resize(size, Image.Resampling.LANCZOS)

