import pytest

from mouse_keeper import mascot, roam

HOME = (1500, 700, 264, 188)      # two screen pixels per scene unit
FLOOR = (0, 1920, 1040)           # bottom taskbar on a 1920-wide screen
SCALE = HOME[2] / mascot.SCENE_WIDTH


def first(low, high):
    return low


def run(cat, start, end, step=.05, floor=FLOOR):
    frames, now = [], start
    while now < end:
        frames.append((now, cat.frame(now, HOME, floor)))
        now += step
    return frames


def test_stays_home_until_left_alone_long_enough():
    cat = roam.Roam(0., random_delay=first)
    assert cat.frame(roam.ROAM_AFTER[0] - .1, HOME, FLOOR) is None
    assert not cat.away
    assert cat.frame(roam.ROAM_AFTER[0], HOME, FLOOR).cell == roam.FALL
    assert cat.away and cat.moving


def test_never_leaves_without_somewhere_to_go():
    cat = roam.Roam(0., random_delay=first)
    assert cat.frame(1000., HOME, None) is None


def test_jumps_down_lands_then_walks_along_the_floor():
    cat = roam.Roam(0., random_delay=first)
    start = roam.ROAM_AFTER[0]
    frames = [f for _, f in run(cat, start, start + 6.)]
    falling = [f for f in frames if f.cell == roam.FALL]
    home_x, home_feet = roam.feet(HOME)
    assert min(f.y for f in falling) < home_feet     # a little hop up first
    assert all(f.y < FLOOR[2] for f in falling)
    landed = frames[len(falling)]
    assert landed.cell == roam.LAND and landed.y == FLOOR[2]
    walking = [f for f in frames if f.cell == roam.WALK]
    phases = [f.phase for f in walking]
    assert walking and max(phases) > .9 and min(phases) < .1
    assert all(f.y == FLOOR[2] for f in frames[len(falling):])
    half = HOME[2] / 2
    assert all(FLOOR[0] + half <= f.x <= FLOOR[1] - half for f in frames)
    # Walking moves at a steady pace, facing the way it goes.
    a, b = walking[0], walking[10]
    assert (b.x - a.x) * a.facing > 0
    assert abs(b.x - a.x) == pytest.approx(roam.WALK_SPEED * SCALE * .5, rel=.05)


def test_plays_then_curls_up_and_sleeps():
    cat = roam.Roam(0., random_delay=first)
    start = roam.ROAM_AFTER[0]
    frames = [f for _, f in run(cat, start, start + roam.ROAM_FOR[0] + 30., step=.1)]
    cells = {f.cell for f in frames}
    assert {roam.SIT, roam.SLEEP} <= cells
    asleep = [f for f in frames if f.cell == roam.SLEEP]
    assert asleep[0].sleep_age == 0. and asleep[-1].sleep_age > 5.
    assert frames[-1].cell == roam.SLEEP and not cat.moving


def test_any_mouse_activity_beams_it_home():
    cat = roam.Roam(0., random_delay=first)
    start = roam.ROAM_AFTER[0]
    run(cat, start, start + 3.)
    now = start + 3.
    cat.activity(now)
    gone = cat.frame(now + .05, HOME, FLOOR)
    # It fades out where it was on the taskbar...
    assert gone.cell != roam.HOME and gone.y == FLOOR[2] and 0. < gone.beam < 1.
    assert cat.moving
    # ...more mouse movement does not start it over...
    cat.activity(now + .1)
    assert cat.frame(now + .2, HOME, FLOOR).beam > gone.beam
    # ...then comes out of the light at home.
    back = cat.frame(now + roam.VANISH_TIME + .1, HOME, FLOOR)
    assert back.cell == roam.HOME and (back.x, back.y) == roam.feet(HOME) and 0. < back.beam < 1.
    done = now + roam.VANISH_TIME + roam.APPEAR_TIME
    assert cat.frame(done + .01, HOME, FLOOR) is None and not cat.away
    later = now + .1 + roam.ROAM_AFTER[0]
    assert cat.frame(later - .1, HOME, FLOOR) is None
    assert cat.frame(later, HOME, FLOOR).cell == roam.FALL


def test_leaving_pause_brings_it_home_at_once():
    cat = roam.Roam(0., random_delay=first)
    start = roam.ROAM_AFTER[0]
    run(cat, start, start + 3.)
    cat.activity(start + 3., instant=True)
    assert cat.frame(start + 3.05, HOME, FLOOR) is None and not cat.away


def test_teleport_squeezes_and_fades_the_cat():
    art = mascot.render_roam(roam.RoamFrame(roam.SIT, 1, 0., 0.), (174, 124))
    ground = round(124 * mascot.ROAM_GROUND / mascot.SCENE_HEIGHT)
    def width(a):   # across the paws, below where the sparks fly
        box = a.getchannel("A").crop((0, ground - 8, 174, ground)).point(lambda v: 255 if v > 120 else 0).getbbox()
        return 0 if box is None else box[2] - box[0]
    half = mascot.teleport(art, .5)
    assert half.size == art.size and width(half) < width(art) / 2
    assert mascot.teleport(art, 1.).getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox() is None
    assert mascot.teleport(art, 0.) is art


def test_window_stands_the_cat_on_the_floor():
    frame = roam.RoamFrame(roam.WALK, 1, 900., 1040.)
    x, y = roam.window_origin(frame, (264, 188))
    assert (x, y) == (900 - 132, 1040 - 176)
    home_x, home_y = roam.feet(HOME)
    assert (home_x, home_y) == (1500 + 132, 700 + 176)


def test_roaming_art_faces_its_way_and_keeps_the_window_size():
    right = mascot.render_roam(roam.RoamFrame(roam.SIT, 1, 0., 0.), (174, 124))
    left = mascot.render_roam(roam.RoamFrame(roam.SIT, -1, 0., 0.), (174, 124))
    assert right.size == left.size == (174, 124)
    rb, lb = right.getchannel("A").getbbox(), left.getchannel("A").getbbox()
    assert rb[0] == pytest.approx(174 - lb[2], abs=2)
    sleeping = roam.RoamFrame(roam.SLEEP, 1, 0., 0., sleep_age=1.)
    assert mascot.render_roam(sleeping, (174, 124)).size == (174, 124)


def test_stops_walking_when_it_is_time_to_sleep():
    cat = roam.Roam(0., random_delay=first)
    start = roam.ROAM_AFTER[0]
    frames = run(cat, start, start + 1.)            # jumped down and landed
    cat._sleep_at = start + 1.5
    cat._action, cat._target, cat._facing = "walk", 1800., 1
    after = [f for _, f in run(cat, start + 1., start + 1.5 + roam.SETTLE_TIME + .5)]
    assert after[-1].cell == roam.SLEEP


def test_walking_puppet_keeps_its_paws_on_the_ground_and_swings_its_tail():
    ground = round(2 * mascot.ROAM_GROUND)
    tails = []
    for step in range(8):
        cat = mascot._walking_cat(step / 8)
        solid = cat.getchannel("A").point(lambda a: 255 if a > 128 else 0)
        assert solid.getbbox()[3] == ground
        tails.append(solid.crop((0, 0, 110, 60)).getbbox())
    assert len(set(tails)) > 2


def test_walking_poses_are_drawn_once_per_step():
    mascot._walking_frame.cache_clear()
    for i in range(200):
        frame = roam.RoamFrame(roam.WALK, 1 if i % 2 else -1, 0., 0., phase=(i * .37) % 1.)
        assert mascot.render_roam(frame, (174, 124)).size == (174, 124)
    assert mascot._walking_frame.cache_info().currsize <= 2 * mascot.WALK_STEPS


def test_it_wakes_at_home_just_before_jumping_down():
    cat = roam.Roam(0., random_delay=first)
    start = roam.ROAM_AFTER[0]
    assert not cat.waking(start - roam.WAKE_LEAD - .1, FLOOR)
    assert cat.waking(start - roam.WAKE_LEAD, FLOOR)
    assert not cat.waking(start, None)          # nowhere to go: keeps napping
    assert mascot.NAP_DELAY[1] < start - roam.WAKE_LEAD
