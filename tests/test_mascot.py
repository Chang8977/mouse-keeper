import json

import pytest
from PIL import Image

from mouse_keeper import mascot
from mouse_keeper.config import Config, config_path


def test_grip_retract_and_random_animation_are_separate():
    cat = mascot.Animation(0, "paused", random_delay=lambda low, high: low)
    assert cat.frame(0, "running").pose == "rest"
    assert cat.frame(.2, "running").pose == "lift"
    held = cat.frame(.5, "running")
    assert held.pose == "reach" and held.grip == 1 and held.slide == 0
    assert cat.frame(1.5, "running") == held
    cat.frame(5., "running")
    assert cat.frame(5.2, "running").slide < 0
    assert cat.frame(5.5, "running").grip == 1
    cat.frame(6, "paused")
    assert cat.frame(6.14, "paused").pose == "lift"
    assert cat.frame(6.4, "paused").pose == "paused"


def test_random_nudges_use_their_own_clock():
    intervals = iter((5., 10., 7.))
    chosen = []

    def choose(low, high):
        if (low, high) == mascot.NUDGE_INTERVAL:
            value = next(intervals)
            chosen.append(value)
            return value
        return high

    cat = mascot.Animation(0, "running", random_delay=choose)
    assert cat.frame(4.99, "running").slide == 0
    cat.frame(5., "running")
    assert cat.frame(5.2, "running").slide < 0
    assert cat.frame(5.5, "running").slide == 0
    assert cat.frame(14.99, "running").slide == 0
    cat.frame(15., "running")
    assert cat.frame(15.2, "running").slide < 0
    assert chosen == [5., 10., 7.]


def test_no_nudges_while_locked_and_no_catchup_after_delay():
    cat = mascot.Animation(0, "running", random_delay=lambda low, high: low)
    cat.frame(.2, "locked")
    assert cat.frame(12., "locked").pose == "rest"
    assert cat.frame(12., "locked").blink == 0
    cat.frame(12.1, "running")
    assert cat.frame(13., "running").slide == 0
    cat.frame(50., "running")
    assert cat.frame(50.2, "running").slide < 0
    assert cat.frame(50.5, "running").slide == 0


def test_blink_and_tail_yield_to_a_visual_nudge():
    cat = mascot.Animation(0, "running", random_delay=lambda low, high: low)
    cat.frame(3., "running")
    assert cat.frame(3.09, "running").blink > .8
    cat.frame(5., "running")
    frame = cat.frame(5.2, "running")
    assert frame.slide < 0 and frame.blink == frame.tail == 0
    cat.frame(5.5, "running")
    cat.frame(6., "running")
    cat.frame(8., "running")
    assert cat.frame(8.22, "running").tail != 0.


def test_paused_pointer_and_click_then_return():
    cat = mascot.Animation(0, "paused")
    cat.pointer(1, -1, .1)
    cat.click(3, .1)
    frame = cat.frame(.2, "paused")
    assert frame.pointer_x > 0 > frame.pointer_y
    assert frame.button == 3 and frame.pressure > .9
    cat.pointer_left()
    frame = cat.frame(2., "paused")
    assert frame.pointer_x == frame.pointer_y == frame.pressure == 0.


def test_paused_pupils_move_before_the_head():
    cat = mascot.Animation(0, "paused")
    cat.pointer(1., -1., 0.)
    early = cat.frame(.05, "paused")
    assert early.pupils[0] > .65 and early.pupils[1] < -.65
    assert 0. < early.head[0] < .125 and -.125 < early.head[1] < 0.
    assert early.pointer_x == .42 and early.pointer_y == -.42
    later = cat.frame(.5, "paused")
    assert later.head[0] > .8 and later.head[1] < -.8
    started = cat.frame(.6, "running")
    assert started.pupils == started.head == (0., 0.)


def test_gaze_points_from_the_eyes_to_the_real_pointer():
    bounds = (1000, 500, 132, 94)  # one screen pixel per scene unit
    eyes = (1000 + mascot.EYES_X, 500 + mascot.EYES_Y)
    right = mascot.gaze((eyes[0] + 2000, eyes[1]), bounds)
    assert right == pytest.approx((1., 0.))
    assert mascot.gaze((eyes[0] - 900, eyes[1] - 900), bounds) == pytest.approx((-1., -1.))
    assert mascot.gaze((eyes[0] + 900, eyes[1] - 450), bounds) == pytest.approx((1., -.5))
    reach = mascot.GAZE_REACH * 132
    near = mascot.gaze((eyes[0] + reach / 4, eyes[1] + reach / 2), bounds)
    assert near == pytest.approx((.25, .5))
    assert mascot.gaze((round(eyes[0]), round(eyes[1])), bounds) == (0., 0.)


def test_paused_eyes_follow_the_gaze_not_the_little_mouse():
    cat = mascot.Animation(0, "paused")
    cat.pointer(-1., 1., 0.)   # little mouse goes to the lower left
    cat.look(1., -1.)          # the real pointer is up and to the right
    frame = cat.frame(.5, "paused")
    assert frame.pointer_x < 0 and frame.pointer_y > 0
    assert frame.pupils == (1., -1.) and frame.head[0] > .8 and frame.head[1] < -.8
    restarted = cat.frame(.6, "running")
    assert restarted.pupils == (0., 0.)
    cat.look(1., 1.)           # ignored while running
    cat.frame(.7, "paused")
    cat.pointer(-1., 0., .7)
    assert cat.frame(1.5, "paused").pupils[0] < -.9


@pytest.mark.parametrize("pick, nap_delay", [
    (min, mascot.NAP_DELAY[0]),
    (max, mascot.NAP_DELAY[1]),
])
def test_paused_pet_keeps_napping_when_left_idle(pick, nap_delay):
    cat = mascot.Animation(0., "paused", random_delay=pick)
    cat.pointer(.5, -.5, 15.)
    assert cat.frame(15. + nap_delay - .1, "paused").nap_age is None
    assert cat.frame(15. + nap_delay, "paused").nap_age == 0.
    for moment in (120., 180., 210., 600.):
        sleeping = cat.frame(moment, "paused")
        assert sleeping.nap_age == moment - (15. + nap_delay)
        assert sleeping.pose == "paused"
        assert (sleeping.pointer_x, sleeping.pointer_y) == (.5, -.5)


@pytest.mark.parametrize("interruption", ["move", "click", "run"])
def test_nap_yields_to_user_action(interruption):
    cat = mascot.Animation(0., "paused", random_delay=min)
    moment = mascot.NAP_DELAY[0]
    assert cat.frame(moment, "paused").nap_age == 0.
    when = moment + 2.1
    if interruption == "move":
        cat.pointer(1., 0., when)
    elif interruption == "click":
        cat.click(3, when)
    active = "running" if interruption == "run" else "paused"
    response = cat.frame(when + .06, active)
    assert response.nap_age is None
    if interruption == "move":
        assert response.pointer_x > .7
    elif interruption == "click":
        assert response.button == 3 and response.pressure > .8


def test_napping_keeps_the_mouse_in_place():
    size = mascot.DISPLAY_WIDTH, mascot.DISPLAY_HEIGHT
    awake = mascot.render(mascot.Frame("paused", pointer_x=-.5), size)
    sleeping = mascot.render(mascot.Frame("paused", pointer_x=-.5, nap_age=200.), size)
    assert sleeping.tobytes() != awake.tobytes()
    mouse_area = (5, 60, 34, 83)
    assert sleeping.crop(mouse_area).tobytes() == awake.crop(mouse_area).tobytes()


def test_paused_gestures_are_spaced_and_do_not_repeat_in_a_row():
    cat = mascot.Animation(0., "paused", random_delay=min)
    first = mascot.GESTURE_DELAY[0]
    assert cat.frame(first - 1., "paused").gesture is None
    assert cat.frame(first, "paused").gesture.kind == "tilt"
    midpoint = cat.frame(first + .6, "paused")
    assert .35 < midpoint.gesture.progress < .55 and midpoint.blink == midpoint.tail == 0.
    end = first + mascot.GESTURES["tilt"]
    assert cat.frame(end + .1, "paused").gesture is None
    second = cat.frame(end + mascot.GESTURE_DELAY[0] + .01, "paused")
    assert second.gesture.kind == "paw"


@pytest.mark.parametrize("interruption", ["move", "click", "run", "nap"])
def test_small_gestures_yield_to_input_and_other_states(interruption):
    cat = mascot.Animation(0., "paused", random_delay=min)
    start = mascot.GESTURE_DELAY[0]
    assert cat.frame(start, "paused").gesture
    now = start + .2
    if interruption == "move":
        cat.pointer(1., 0., now)
    elif interruption == "click":
        cat.click(3, now)
    elif interruption == "nap":
        now = mascot.NAP_DELAY[0]
    state = "running" if interruption == "run" else "paused"
    interrupted = cat.frame(now + .05, state)
    assert interrupted.gesture is None
    if interruption == "nap":
        assert interrupted.nap_age == 0.


@pytest.mark.parametrize("kind", mascot.GESTURES)
def test_small_gestures_move_the_cat_without_shifting_the_mouse(kind):
    size = mascot.DISPLAY_WIDTH, mascot.DISPLAY_HEIGHT
    base = mascot.render(mascot.Frame("paused", pointer_x=-.5), size)
    posed = mascot.render(mascot.Frame("paused", pointer_x=-.5,
                                      gesture=mascot.Gesture(kind, .5)), size)
    assert base.tobytes() != posed.tobytes()
    mouse_area = (5, 60, 34, 83)
    assert base.crop(mouse_area).tobytes() == posed.crop(mouse_area).tobytes()


def test_paused_pupil_motion_is_visible_at_native_display_size():
    size = mascot.DISPLAY_WIDTH, mascot.DISPLAY_HEIGHT
    views = [mascot.render(mascot.Frame("paused", pupils=(direction, 0.)), size)
             for direction in (-1., 1.)]
    assert views[0].crop((0, 47, *size)).tobytes() == views[1].crop((0, 47, *size)).tobytes()
    # Measure the pupil within the projected iris, excluding the eye outline.
    for iris, minimum_travel in zip(mascot._eye_masks(22), (1.4, 2.)):
        scene = Image.new("L", (mascot.SCENE_WIDTH * 2, mascot.SCENE_HEIGHT * 2))
        scene.paste(iris, (78, 0))
        visible_iris = scene.resize(size, Image.Resampling.LANCZOS)
        left, top, right, bottom = visible_iris.getbbox()
        pixels = [(x, y) for y in range(top, bottom) for x in range(left, right)
                  if visible_iris.getpixel((x, y)) > 220]
        centers = []
        for view in views:
            darkness = [max(0, 110 - view.getpixel(pixel)[0]) for pixel in pixels]
            centers.append(sum(x * value for (x, _), value in zip(pixels, darkness)) / sum(darkness))
        assert centers[1] - centers[0] >= minimum_travel


def test_previous_trial_random_setting_does_not_change_actual_cadence():
    path = config_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mode": "force", "interval_sec": 90, "random_force_interval": True}),
                    encoding="utf-8")
    config = Config.load()
    assert config.cadence_sec == 90
    config.save()
    assert "random_force_interval" not in json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("frame", [
    mascot.Frame("paused", 1, -1, blink=.5, tail=-.16, button=3, pressure=1,
                 pupils=(1., -1.), head=(.5, -.25)),
    mascot.Frame("reach", grip=1, slide=-3.6),
    mascot.Frame("lift", grip=.5),
])
def test_sheet_geometry_and_visible_frames(frame):
    for name, (ncol, w, h) in mascot.SHEETS.items():
        image = mascot._sheet(name)
        assert image.width == ncol * w * 2
        assert image.height % (2 * h) == 0
    art = mascot.render(frame, (232, 166), dark=True)
    assert art.size == (232, 166) and art.getbbox() is not None



def test_paused_head_leans_over_a_fixed_neck():
    def box(yaw, top, bottom):
        art = mascot.render(mascot.Frame("paused", head=(yaw, -1.)), (264, 188))
        return art.crop((0, top, 264, bottom)).getchannel("A").getbbox()
    ears_left, ears_right = box(-1., 0, 30), box(1., 0, 30)
    assert ears_right[0] - ears_left[0] >= 6 and ears_right[2] - ears_left[2] >= 6
    # Where the chin meets the neck nothing moves, so no gap opens there.
    assert box(-1., 72, 84) == box(0., 72, 84) == box(1., 72, 84)


def test_paused_eyes_rise_and_drop_with_the_head():
    def eye_row(pitch):
        art = mascot.render(mascot.Frame("paused", head=(0., pitch)), (264, 188))
        rows = [y for y in range(art.height) for x in range(110, 210)
                if (lambda r, g, b, a: a > 200 and g > r + 20 and g > b + 60)(*art.getpixel((x, y)))]
        return sum(rows) / len(rows)
    up, level, down = eye_row(-1.), eye_row(0.), eye_row(1.)
    assert level - up >= 8 and down - level >= 8


def test_paused_pet_wakes_from_its_nap_and_stays_awake():
    cat = mascot.Animation(0., "paused", random_delay=lambda low, high: low)
    nap = mascot.NAP_DELAY[0]
    assert cat.frame(nap + 10., "paused").nap_age is not None
    cat.wake(nap + 10.)
    waking = cat.frame(nap + 10. + mascot.WAKE_TIME / 2, "paused")
    assert waking.nap_age is not None and 0. < waking.wake < 1.
    for moment in (nap + 10. + mascot.WAKE_TIME, nap + 60.):
        awake = cat.frame(moment, "paused")
        assert awake.nap_age is None and awake.wake == 0.
    cat.activity(nap + 61.)
    assert cat.frame(nap + 61. + nap, "paused").nap_age == 0.


def test_wake_does_nothing_unless_napping():
    cat = mascot.Animation(0., "paused", random_delay=lambda low, high: low)
    cat.wake(1.)
    assert cat.frame(mascot.NAP_DELAY[0], "paused").nap_age == 0.
