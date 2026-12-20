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
NAP_DELAY = (40., 40.)
WAKE_TIME = 1.4             # seconds to open its eyes and sit up from a nap
PAUSED_MIN_X, PAUSED_MAX_X = 24., 37.5
PAUSED_MOUSE_UP, PAUSED_MOUSE_DOWN = 13., 1.6
MOUSE_X, MOUSE_Y = 39.5, 82.
# Between the paused cat's eyes, in scene units.
EYES_X, EYES_Y = 72., 26.
# How far the paused head leans toward where it looks, beyond the turned
# face sprites: roll in degrees, and shift in 2x scene pixels. The lean
# bends the head over the neck: nothing moves at the chin, where the face
# meets the body, and the full amount applies at the top of the head.
HEAD_ROLL = 6.
HEAD_SHIFT = (4., 1.)
HEAD_PIVOT = (65., 80.)
HEAD_TOP_Y, HEAD_FIXED_Y = 10., 74.
# Closer than this share of the cat's width, the gaze turns only partly.
GAZE_REACH = .6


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


def gaze(pointer: tuple[int, int], bounds: tuple[int, int, int, int]) -> tuple[float, float]:
    """Where the cat drawn at ``bounds`` should look to see the real pointer:
    the direction from its eyes, scaled so the head turns all the way unless
    the pointer is right next to the face."""
    x, y, width, height = bounds
    dx = pointer[0] - (x + width * EYES_X / SCENE_WIDTH)
    dy = pointer[1] - (y + height * EYES_Y / SCENE_HEIGHT)
    scale = 1. / max(abs(dx), abs(dy), GAZE_REACH * width, 1.)
    return dx * scale, dy * scale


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
    wake: float = 0.            # waking from the nap: 0 asleep, 1 awake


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
        self._gaze: tuple[float, float] | None = None
        self._last_frame = now
        self._last_pointer = -math.inf
        self._click: tuple[int, float] | None = None
        self._nap_started: float | None = None
        self._waking: float | None = None
        self._reset_nap(now)

    def pointer(self, x: float, y: float, now: float, *, moved: bool = True) -> None:
        if self.state != "paused":
            return
        self._target = (max(-1., min(1., x)), max(-1., min(1., y)))
        if moved:
            self.activity(now)

    def look(self, x: float, y: float) -> None:
        """Point the eyes and head somewhere other than the little mouse."""
        if self.state == "paused":
            self._gaze = (max(-1., min(1., x)), max(-1., min(1., y)))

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

    def wake(self, now: float) -> None:
        """Wake from a nap, without the mouse moving (it stays awake until
        it does)."""
        if self._nap_started is not None and self._waking is None:
            self._waking = now

    def _wake(self, now: float) -> float:
        return 0. if self._waking is None else max(0., min(1., (now - self._waking) / WAKE_TIME))

    def _reset_nap(self, now: float) -> None:
        self._idle_since = now
        self._nap_started = None
        self._waking = None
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
        self._gaze = None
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
            gaze = self._target if self._gaze is None else self._gaze
            self._pupils = _follow(self._pupils, gaze, elapsed, 26.)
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
        wake = round(self._wake(now), 2) if nap_age is not None else 0.
        if wake >= 1.:
            nap_age, wake = None, 0.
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
                     gesture=gesture, wake=round(wake, 2))


# All sprites are 2x renders of the approved prototype. Faces are laid out
# by blink, vertical turn, then horizontal turn. Each eyes tile stores the
# visible left iris in red and the visible right iris in green.
SHEETS = {
    "seated": (6, 132, 94),
    "face": (9, 62, 48),
    "eyes": (9, 62, 48),
    "working": (6, 132, 94),
    "mouse": (7, 28, 24),
    "roam": (6, 132, 94),
}
# Every roam cell stands its cat on this line, in scene units.
ROAM_GROUND = 88.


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


# The face is warped on top of the turned sprites so the features slide
# further toward where the cat looks while the outline and ears stay put:
# centre and radii of the head in the 2x face sprite, and the most the
# features move, in 2x pixels.
FACE_CENTER, FACE_RADII = (71., 50.), (37., 36.)
FACE_TURN = (8., 10.)


def _face_bump(x: float, y: float) -> float:
    r2 = ((x - FACE_CENTER[0]) / FACE_RADII[0]) ** 2 + ((y - FACE_CENTER[1]) / FACE_RADII[1]) ** 2
    return 0. if r2 >= 1. else (1. - r2) ** 1.5


@lru_cache(maxsize=1)
def _face_grid() -> tuple[tuple[int, ...], tuple[int, ...]]:
    width, height = SHEETS["face"][1] * 2, SHEETS["face"][2] * 2
    return tuple(range(0, width + 1, 8)), tuple(range(0, height + 1, 8))


def _turn_face(face: Image.Image, yaw: float, pitch: float) -> Image.Image:
    dx, dy = FACE_TURN[0] * yaw, FACE_TURN[1] * pitch
    if abs(dx) < .3 and abs(dy) < .3:
        return face
    xs, ys = _face_grid()
    angle = math.radians(HEAD_ROLL * yaw)
    cos, sin = math.cos(angle), math.sin(angle)
    shift_x, shift_y = HEAD_SHIFT[0] * yaw, HEAD_SHIFT[1] * pitch
    px, py = HEAD_PIVOT

    def source(x: int, y: int) -> tuple[float, float]:
        bump = _face_bump(x, y)
        lean = _ease((HEAD_FIXED_Y - y) / (HEAD_FIXED_Y - HEAD_TOP_Y))
        # Clockwise on screen for a positive yaw: the head leans right.
        roll_x = px + (x - px) * cos - (y - py) * sin - x
        roll_y = py + (x - px) * sin + (y - py) * cos - y
        return (x - dx * bump - (roll_x + shift_x) * lean,
                y - dy * bump - (roll_y + shift_y) * lean)

    mesh = []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            quad = (*source(x0, y0), *source(x0, y1), *source(x1, y1), *source(x1, y0))
            mesh.append(((x0, y0, x1, y1), quad))
    return face.transform(face.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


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
    doze = _ease(min(1., age / 1.9)) * (1. - _ease(frame.wake))
    breath = (.5 + .5 * math.sin(age * 1.65)) * doze
    body = _sprite("seated", _tail_index(0.))
    drop = round(2 * breath)
    if drop:
        body = body.resize((body.width, body.height - drop), Image.Resampling.BICUBIC)
    out.alpha_composite(body, (0, drop))

    sleepy = replace(frame, pupils=(0., .28), head=(frame.head[0] * (1. - doze), doze * .60))
    lids = min(1., doze + math.sin(doze * 2 * math.pi) ** 2 * .15)
    out.alpha_composite(_paused_face(sleepy, round(lids * 4)), (78, round(doze * 5 + breath)))
    if age < 1.9 or frame.wake > 0.:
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
    face = _turn_face(_paused_face(frame, blink), *frame.head)
    angle, y = 0., 0
    if frame.gesture:
        kind, progress = frame.gesture.kind, frame.gesture.progress
        amount = _ease(min(progress / .30, (1. - progress) / .38))
        if amount > 0.:
            if kind == "tilt":
                angle += 11. * amount * frame.gesture.direction
            elif kind == "paw":
                body = _lifted_paw(body, amount)
            elif kind == "yawn":
                face = _yawning_face(frame, amount)
                y -= round(2. * amount)
    if abs(angle) >= .25:
        face = face.rotate(angle, center=(65, 80), resample=Image.Resampling.BICUBIC)
    out.alpha_composite(body)
    out.alpha_composite(face, (78, y))


def _draw_sleep_marks(out: Image.Image, age: float, x: int, y: int, direction: int,
                      dark: bool) -> None:
    draw = ImageDraw.Draw(out)
    for delay, size in ((0., 4), (.65, 6)):
        progress = (age / 2.2 + delay / 2.2) % 1.
        opacity = round(225 * math.sin(math.pi * progress))
        ink = (224, 239, 230, opacity) if dark else (56, 89, 78, opacity)
        zx, zy = x + direction * round(15 * progress), y - round(21 * progress)
        if direction < 0:
            zx -= size
        draw.line((zx, zy, zx + size, zy, zx, zy + size, zx + size, zy + size), fill=ink, width=2)


# The walking cat is a cut-out puppet (assets/status-cat/walk.png, at the 2x
# scene scale): a body with the head, one front leg, one hind leg and the
# tail. The far legs are darker copies drawn behind the body. Per piece: its
# box in the sheet, and the joint it turns around, in the piece.
WALK_PIECES = {
    "body": ((0, 0, 125, 103), (0., 0.)),
    "hind": ((127, 0, 176, 76), (30., 22.)),
    "front": ((178, 0, 212, 76), (17., 10.)),
    "tail": ((214, 0, 252, 82), (30., 77.)),
}
# Where those joints sit on the body, in the body piece; the paws reach the
# ground at WALK_GROUND.
WALK_JOINTS = {
    "far hind": (33., 84.8), "far front": (92.4, 73.),
    "near hind": (26., 86.), "near front": (86., 74.),
    "tail": (5., 74.),
}
WALK_GROUND = 139.8
WALK_BODY_AT = (2 * 66. - 62.4, 2 * ROAM_GROUND - WALK_GROUND)   # body origin in the cell
# A lateral-sequence walk: each leg a quarter cycle after the one before.
WALK_LEGS = (("far hind", .5), ("far front", .75), ("near hind", 0.), ("near front", .25))
WALK_STANCE = .62          # share of the cycle a paw spends on the ground
WALK_REACH = 20.4          # half the ground a planted paw covers, 2x pixels
WALK_LIFT = 4.             # how high a paw lifts as it swings forward
WALK_BOB = .8              # the body dips this much as its weight shifts
TAIL_SWAY = 15.            # degrees at the tip
WALK_STEPS = 24            # distinct poses per cycle, each drawn once and kept


@lru_cache(maxsize=8)
def _walk_piece(name: str, far: bool = False) -> Image.Image:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    with Image.open(root / "assets" / "status-cat" / "walk.png") as sheet:
        piece = sheet.convert("RGBA").crop(WALK_PIECES[name][0])
    if far:
        r, g, b, a = piece.split()
        shade = Image.merge("RGB", (r, g, b)).point(lambda v: round(v * .8))
        piece = Image.merge("RGBA", (*shade.split(), a))
    return piece


def _posed_leg(size: tuple[int, int], piece: Image.Image, pivot: tuple[float, float],
               joint: tuple[float, float], angle: float, stretch: float) -> Image.Image:
    """A leg hanging from ``joint``, turned by ``angle`` (radians, paw
    forward when positive) and lengthened by ``stretch``."""
    cos, sin = math.cos(angle), math.sin(angle)
    jx, jy = joint
    px, py = pivot
    data = (cos, -sin, -cos * jx + sin * jy + px,
            sin / stretch, cos / stretch, -(sin * jx + cos * jy) / stretch + py)
    return piece.transform(size, Image.Transform.AFFINE, data, Image.Resampling.BICUBIC)


def _paw_bottom(layer: Image.Image) -> float:
    box = layer.getchannel("A").point(lambda a: 255 if a > 128 else 0).getbbox()
    return box[3] if box else 0.


def _swaying_tail(phase: float) -> tuple[Image.Image, tuple[float, float]]:
    """The tail bent into a wave that runs from the base to the tip, on a
    padded canvas, and where its base sits on that canvas."""
    tail = _walk_piece("tail")
    pad = 24
    canvas = Image.new("RGBA", (tail.width + 2 * pad, tail.height + 2 * pad))
    canvas.alpha_composite(tail, (pad, pad))
    bx, by = WALK_PIECES["tail"][1]
    bx, by = bx + pad, by + pad
    length = math.hypot(bx - pad, by - pad)
    xs = tuple(range(0, canvas.width + 1, 6))
    ys = tuple(range(0, canvas.height + 1, 6))

    def source(x: float, y: float) -> tuple[float, float]:
        along = min(1., math.hypot(x - bx, y - by) / length)
        angle = math.radians(TAIL_SWAY) * along * math.sin(2 * math.pi * phase - 1.8 * along)
        cos, sin = math.cos(-angle), math.sin(-angle)
        return bx + (x - bx) * cos - (y - by) * sin, by + (x - bx) * sin + (y - by) * cos

    mesh = []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            quad = (*source(x0, y0), *source(x0, y1), *source(x1, y1), *source(x1, y0))
            mesh.append(((x0, y0, x1, y1), quad))
    return canvas.transform(canvas.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC), (bx, by)


@lru_cache(maxsize=2 * WALK_STEPS)
def _walking_frame(step: int, facing: int, size: tuple[int, int]) -> Image.Image:
    cell = _walking_cat(step / WALK_STEPS)
    if facing < 0:
        cell = cell.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return cell.resize(size, Image.Resampling.LANCZOS)


def _walking_cat(phase: float) -> Image.Image:
    """One moment of the walk, facing right, in a 2x scene cell."""
    out = Image.new("RGBA", (SCENE_WIDTH * 2, SCENE_HEIGHT * 2))
    ox, oy = WALK_BODY_AT
    # The body dips twice a cycle, as each pair of legs takes the weight.
    bob = WALK_BOB * (.5 - .5 * math.cos(4 * math.pi * phase))
    ground = oy + WALK_GROUND

    def leg(name: str, offset: float) -> None:
        kind = name.split()[1]
        piece = _walk_piece(kind, far=name.startswith("far"))
        pivot = WALK_PIECES[kind][1]
        jx, jy = WALK_JOINTS[name]
        joint = (ox + jx, oy + jy + bob)
        q = (phase - offset) % 1.
        if q < WALK_STANCE:            # planted: the body passes over the paw
            reach, lift = WALK_REACH * (1. - 2. * q / WALK_STANCE), 0.
        else:                          # swinging forward, paw lifted
            s = _ease((q - WALK_STANCE) / (1. - WALK_STANCE))
            reach, lift = WALK_REACH * (2. * s - 1.), WALK_LIFT * math.sin(math.pi * s)
        rest = ground - (oy + jy)      # the leg's own length, joint to ground
        drop = ground - lift - joint[1]
        angle = math.atan2(reach, drop)
        stretch = math.hypot(reach, drop) / rest
        layer = _posed_leg(out.size, piece, pivot, joint, angle, stretch)
        # The paw is not straight under the joint, so turning the leg moves
        # it up or down a little: plant it exactly (or keep it clear while
        # it swings) by sliding the leg along the body.
        error = _paw_bottom(layer) - (ground - lift)
        if abs(error) >= .5 and (q < WALK_STANCE or error > 0):
            layer = _posed_leg(out.size, piece, pivot, (joint[0], joint[1] - error), angle, stretch)
        out.alpha_composite(layer)

    for name, offset in WALK_LEGS[:2]:
        leg(name, offset)
    tail, (bx, by) = _swaying_tail(phase)
    tx, ty = WALK_JOINTS["tail"]
    out.alpha_composite(tail, (round(ox + tx - bx), round(oy + ty + bob - by)))
    out.alpha_composite(_walk_piece("body"), (round(ox), round(oy + bob)))
    for name, offset in WALK_LEGS[2:]:
        leg(name, offset)
    return out


BEAM_LIGHT = ((196, 224, 250), (236, 246, 255))   # what the cat fades into: light, dark theme
BEAM_GLOW = (120, 190, 255)
HOME_CAT_X = 84.            # the middle of the home cat, in scene units
SPARKS = ((-.32, .62, 1.), (.28, .48, .7), (-.12, .3, .85), (.36, .78, .55),
          (.05, .7, .95), (-.4, .4, .6), (.18, .18, .8))


def teleport(art: Image.Image, beam: float, *, dark: bool = False,
             center: float | None = None) -> Image.Image:
    """The cat slipping into (``beam`` rising to 1) or out of (falling to 0)
    a column of light: squeezed thin around ``center`` (by default the middle
    of the art), washed with light and faded, with a few sparks drifting up.
    ``art`` stands on the roam ground line."""
    if beam <= 0.:
        return art
    width, height = art.size
    ground = height * ROAM_GROUND / SCENE_HEIGHT
    box = art.getchannel("A").getbbox()
    if box is None:
        return art
    if center is None:
        center = (box[0] + box[2]) / 2
    squeeze = _ease(min(1., beam * 1.25))
    # Thin and a little taller, standing on the same spot.
    sx, sy = 1. - .9 * squeeze, 1. + .25 * squeeze
    body = art.transform(art.size, Image.Transform.AFFINE,
                         (1 / sx, 0., center - center / sx, 0., 1 / sy, ground - ground / sy),
                         Image.Resampling.BICUBIC)
    r, g, b, a = body.split()
    wash = min(1., beam * 1.8)
    light = Image.new("RGB", art.size, BEAM_LIGHT[dark])
    rgb = Image.blend(Image.merge("RGB", (r, g, b)), light, wash)
    fade = 1. - _ease(max(0., beam - .45) / .55)
    a = a.point(lambda v: round(v * fade))
    out = Image.new("RGBA", art.size)
    # The column: brightest halfway through, a soft-edged vertical band.
    glow = math.sin(math.pi * min(1., beam * 1.1))
    if glow > .02:
        half = max(4., (box[2] - box[0]) * (.22 + .18 * (1. - squeeze)))
        column = Image.new("L", (width, 1))
        column.putdata([round(255 * glow * (.55 if dark else .45) * math.exp(-((x - center) / half) ** 2 * 2.2))
                        for x in range(width)])
        column = column.resize(art.size)
        # Fade the column out toward the top of the window.
        ramp = Image.linear_gradient("L").resize(art.size)
        column = ImageChops.multiply(column, ramp.point(lambda v: min(255, round(v * 1.4))))
        top = Image.new("RGBA", art.size, (*BEAM_GLOW, 0))
        top.putalpha(column)
        out.alpha_composite(top)
    out.alpha_composite(Image.merge("RGBA", (*rgb.split(), a)))
    draw = ImageDraw.Draw(out)
    span = box[2] - box[0]
    for dx, dy, size in SPARKS:
        rise = beam * height * .35
        x = center + dx * span
        y = ground - dy * (ground - box[1]) - rise
        bright = math.sin(math.pi * min(1., beam * 1.15)) * size
        if bright < .1 or y < 2:
            continue
        r = max(1.5, width / 60 * bright)
        color = (*BEAM_GLOW, round(230 * bright))
        draw.polygon(((x, y - 2.2 * r), (x + .5 * r, y - .5 * r), (x + 2.2 * r, y),
                      (x + .5 * r, y + .5 * r), (x, y + 2.2 * r), (x - .5 * r, y + .5 * r),
                      (x - 2.2 * r, y), (x - .5 * r, y - .5 * r)), fill=color)
        draw.ellipse((x - .6 * r, y - .6 * r, x + .6 * r, y + .6 * r), fill=(255, 255, 255, round(255 * bright)))
    return out


def render_roam(frame, size: tuple[int, int], *, dark: bool = False) -> Image.Image:
    """The cat away on the taskbar (a roam.RoamFrame), in a window of the
    same size as at home."""
    art = _roam_art(frame, size, dark)
    return teleport(art, frame.beam, dark=dark) if frame.beam > 0. else art


def _roam_art(frame, size: tuple[int, int], dark: bool) -> Image.Image:
    if frame.cell == -1:
        return _walking_frame(round(frame.phase * WALK_STEPS) % WALK_STEPS, frame.facing, size)
    cell = _sprite("roam", frame.cell)
    if frame.sleep_age is not None:
        breath = .5 + .5 * math.sin(frame.sleep_age * 1.65)
        drop = round(2 * breath)
        if drop:
            left, top, right, bottom = cell.getbbox()
            body = cell.crop((left, top, right, bottom))
            body = body.resize((body.width, body.height - drop), Image.Resampling.BICUBIC)
            cell = Image.new("RGBA", cell.size)
            cell.alpha_composite(body, (left, bottom - body.height))
    if frame.facing < 0:
        cell = cell.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if frame.sleep_age is not None:
        cell = cell.copy()
        head_x = 186 if frame.facing > 0 else 2 * SCENE_WIDTH - 186
        _draw_sleep_marks(cell, frame.sleep_age, head_x, 92, frame.facing, dark)
    return cell.resize(size, Image.Resampling.LANCZOS)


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

