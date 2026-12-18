


def test_jiggle_leaves_the_pointer_where_it_was_at_the_right_edge(desktop):
    """Moving right first at the right edge would be clamped while the move
    back is not, shifting the pointer by a pixel: go left first there."""
    from mouse_keeper.config import Config
    from mouse_keeper.engine import Engine
    e = Engine(Config())
    e._jiggle()
    assert desktop.moves == [1, -1]
    desktop.moves.clear()
    desktop.cursor = (1919, 540)
    e._jiggle()
    assert desktop.moves == [-1, 1]
