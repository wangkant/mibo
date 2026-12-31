"""The pen (mibo/cues): strokes out of a box or a few points (pen), characters written by hand (letters), where a mark and its
words go (place), and what shows at each moment (board). Geometry and time alone; no window is made."""
from __future__ import annotations

import math

import pytest

from mibo.cues import letters, pen, place
from mibo.cues.board import DONE_S, NUDGES, Board, Tie, Words

DAY = (803, 463, 32, 30)
FIELD = (672, 320, 228, 40)


def drawn(strokes: list[pen.Stroke], start=(574, 104), rest=None) -> pen.Gesture:
    return pen.gesture(start, strokes, rest)


# --- strokes

@pytest.mark.parametrize("box", [DAY, FIELD, (100, 100, 12, 12)])
def test_a_circle_encloses_the_thing_and_passes_its_own_beginning(box) -> None:
    (one,) = pen.circle(box)
    x, y, wide, high = box
    middle = (x + wide / 2, y + high / 2)
    turned = 0.0
    for a, b in zip(one.points, one.points[1:]):
        turned += math.remainder(math.atan2(b[1] - middle[1], b[0] - middle[0]) - math.atan2(a[1] - middle[1], a[0] - middle[0]), math.tau)
    assert math.degrees(turned) > 400
    inside = [p for p in one.points if abs(p[0] - middle[0]) < 0.42 * wide and abs(p[1] - middle[1]) < 0.36 * high]
    assert not inside, "the ink never lies over what is in it"


@pytest.mark.parametrize("size", [(32, 32), (32, 30), (80, 32), (120, 32), (180, 44), (228, 40)])
@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_a_circle_keeps_its_paint_off_the_corners_of_what_it_rounds(size, seed) -> None:
    """Ink and its white edge cut the corners of a filled button, which read as a fault of drawing (2026-12-28)."""
    x, y = 300, 200
    (one,) = pen.circle((x, y, *size), seed)
    for corner in ((x, y), (x + size[0], y), (x, y + size[1]), (x + size[0], y + size[1])):
        turned = sum(math.remainder(math.atan2(b[1] - corner[1], b[0] - corner[0]) - math.atan2(a[1] - corner[1], a[0] - corner[0]), math.tau)
                     for a, b in zip(one.points, one.points[1:]))
        assert abs(turned) > math.tau, corner
        assert min(math.dist(corner, p) for p in one.points) >= pen.REACH + 3, corner


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_circle_short_of_room_hugs_the_box_and_still_keeps_off_its_corners(seed) -> None:
    """A submit button 26 px under a field (pen_check): a round ring that clears the corners reaches into the field."""
    button, field = (483, 479, 180, 44), (483, 413, 228, 40)
    (near,) = place.strokes("circle", button, [field], seed)
    (free,) = place.strokes("circle", button, [], seed)
    assert min(p[1] for p in near.points) > min(p[1] for p in free.points) + 4
    x, y, wide, high = button
    for corner in ((x, y), (x + wide, y), (x, y + high), (x + wide, y + high)):
        assert min(math.dist(corner, p) for p in near.points) >= pen.REACH + 3, corner


@pytest.mark.parametrize("neighbour", [(483, 413, 228, 40), (695, 479, 100, 44)])
@pytest.mark.parametrize("seed", range(1, 7))
def test_a_circle_keeps_its_paint_off_a_neighbour_as_well_as_off_its_corners(neighbour, seed) -> None:
    """Its end ran out past its beginning onto the field above, and its side onto a button beside it (2026-12-28)."""
    button = (483, 479, 180, 44)
    (ring,) = place.strokes("circle", button, [neighbour], seed)
    assert not any(place.touch(neighbour, (px - pen.REACH, py - pen.REACH, 2 * pen.REACH, 2 * pen.REACH)) for px, py in ring.points)
    x, y, wide, high = button
    for corner in ((x, y), (x + wide, y), (x, y + high), (x + wide, y + high)):
        assert min(math.dist(corner, p) for p in ring.points) >= pen.REACH + 3, corner


def test_the_same_seed_draws_the_same_hand_and_another_does_not() -> None:
    assert pen.circle(DAY, 3)[0].points == pen.circle(DAY, 3)[0].points != pen.circle(DAY, 4)[0].points


def test_one_gesture_takes_the_time_the_drawing_of_it_took() -> None:
    # notes of the drawing: a line under a field in 0.74 s, with the way there from the pill and the way to its rest.
    x, y, wide, high = FIELD
    line = drawn(pen.underline(FIELD, 2), rest=(x + wide + 13, y + high + 5))
    assert line.lasts == pytest.approx(0.74, abs=0.05)
    assert line.times == sorted(line.times) and line.at(0) == (574, 104)
    assert line.at(9) == pytest.approx((x + wide + 13, y + high + 5), abs=0.5)
    far = drawn(pen.route([(0, 0), (900, 0), (900, 900)]))
    assert far.lasts < 3 * line.lasts, "big strokes are drawn faster"


def test_the_pen_is_slow_in_a_turn_touches_down_lightly_and_thins_out_as_it_leaves() -> None:
    ink = drawn(pen.route([(100, 100), (400, 100), (400, 400)])).strokes[0]
    speed = [1 / (b - a) for a, b in zip(ink.times, ink.times[1:])]
    corner = min(range(len(ink.points)), key=lambda i: math.dist(ink.points[i], (391, 109)))
    assert speed[corner] < 0.8 * max(speed)
    (circle,) = drawn(pen.circle(DAY)).strokes
    assert circle.widths[0] < 0.7 * max(circle.widths) and circle.widths[-1] < 0.5 * max(circle.widths)


# --- written characters

@pytest.mark.parametrize("text", ["8", "Exit", "北门", "餐廳", "\u7b2c1\u6b65"])
def test_short_labels_are_written_by_hand(text) -> None:
    assert letters.writes(text)
    strokes = letters.write(text, 100, 50)
    points = [p for one in strokes for p in one.points]
    assert min(p[0] for p in points) > 100 - 3 and max(p[0] for p in points) < 100 + letters.width(text) + 3
    assert min(p[1] for p in points) > 50 - 3 and max(p[1] for p in points) < 50 + 1.3 * letters.TALL


@pytest.mark.parametrize("text", ["", "Export", "さくら", "출구", "a b", "北门入口处"])
def test_what_is_longer_or_not_known_is_left_to_a_note(text) -> None:
    assert not letters.writes(text)


def test_a_character_has_its_strokes_in_their_number() -> None:
    assert [len(letters.glyph(sign)) for sign in "一门北進"] == [1, 3, 5, 11]


# --- where a mark goes

def test_a_circle_among_neighbours_keeps_to_its_half_of_the_way() -> None:
    others = [(DAY[0] + 40, DAY[1], 32, 30), (DAY[0] - 40, DAY[1], 32, 30)]
    (one,) = place.strokes("circle", DAY, others, 1)
    assert max(p[0] for p in one.points[:400]) < others[0][0] + 6
    (free,) = place.strokes("circle", DAY, [], 1)
    assert max(p[0] for p in free.points) > max(p[0] for p in one.points)


def test_the_pointer_and_the_words_rest_off_the_ink_of_a_circle() -> None:
    area, button = (0, 0, 1280, 720), (480, 470, 180, 44)
    ring = place.strokes("circle", button, [], 1)
    spot = place.spot(button, (84, 34), [], area, ink=ring)
    ink = place.inked(button, ring)
    assert spot.rest[0] == pytest.approx(ink[0] + ink[2] + place.REST) and spot.arrow is None
    assert ink[0] + ink[2] >= max(p[0] for p in ring[0].points) + pen.REACH
    note = (spot.words[0], spot.words[1] - 17, 84, 34)
    assert not place.touch(note, ink) and not place.touch((spot.rest[0] - 2, spot.rest[1] - 1, 18, 21), ink)


def test_the_words_stand_beside_the_thing_and_over_nothing_to_be_read() -> None:
    area = (0, 0, 1280, 720)
    spot = place.spot(FIELD, (84, 34), [], area, under=True)
    assert spot.rest[0] == FIELD[0] + FIELD[2] + place.REST and spot.arrow is None
    # Something is to the right: below it, then.
    taken = [(910, 300, 370, 90)]
    spot = place.spot(FIELD, (84, 34), taken, area)
    note = (spot.words[0], spot.words[1] - 17, 84, 34)
    assert not any(place.touch(note, one) for one in [*taken, FIELD]) and place.within(note, area) and spot.arrow is None


def test_with_no_room_near_the_words_stand_further_off_and_an_arrow_leads_to_the_thing() -> None:
    area, button = (0, 0, 1280, 720), (600, 340, 80, 30)
    taken = [(200, 150, 390, 420), (690, 150, 390, 420), (590, 150, 100, 185), (590, 375, 100, 195)]
    spot = place.spot(button, (90, 34), taken, area)
    assert spot.arrow is not None
    tip = spot.arrow[1]
    assert not place.touch((tip[0], tip[1], 1, 1), button) and place.touch((tip[0], tip[1], 1, 1), button, place.ARROW_OFF + 3)


# --- what shows when

class Moving(Tie):
    by = (0.0, 0.0)

    def moved(self):
        return self.by


def step(board: Board, tie: Tie | None = None, now: float = 0.0):
    return board.draw(pen.circle(DAY), tie or Tie(), now, start=(574, 104), rest=(926, 473), words=Words("8", 945, 482, 90, 34),
                      waits_at=(819, 478))


def test_one_thing_moves_at_a_time_and_the_words_come_once_the_pointer_rests() -> None:
    board = Board()
    mark = step(board)
    during = board.frame(mark.drawn_at * 0.7)
    assert during[0][0].note is None and 0 < during[0][0].stretches[0][1] < len(mark.strokes[0].points)
    (now,), pointer = board.frame(mark.drawn_at + 0.4)
    assert now.stretches == ((0, len(mark.strokes[0].points)),) and now.note.wide == pytest.approx(90, abs=0.5)
    assert (pointer.x, pointer.y) == (926, 473)


def test_a_done_step_ticks_is_wiped_along_its_own_way_and_is_gone_as_the_next_begins() -> None:
    board = Board()
    mark = step(board)
    board.done(mark, 5.0)
    (now,), _ = board.frame(5.2)
    assert now.stretches[0][0] > 0 and now.note.checked > 0 and now.note.words == 0
    following = step(board, now=5.0)
    assert following.begins == 5.0 + DONE_S
    assert [one.mark for one in board.frame(5.0 + DONE_S + 0.01)[0]] == [following]


def test_a_mark_goes_along_with_its_thing_and_is_not_seen_while_that_is_not() -> None:
    board, tie = Board(), Moving()
    step(board, tie)
    tie.by = (12.0, -300.0)
    (now,), pointer = board.frame(3.0)
    assert now.moved == (12.0, -300.0) and (pointer.x, pointer.y) == (938, 173)
    assert now.alpha == pointer.alpha == 1
    tie.by = None
    assert board.frame(3.1) == ([], None)
    tie.by = (0.0, 0.0)
    (now,), pointer = board.frame(4.0)
    assert now.alpha == pointer.alpha == 0 and board.wakes(4.0) == 4.0, "it comes back softly"
    assert board.frame(4.2)[0][0].alpha == 1


def test_a_drawing_is_wiped_in_the_order_it_was_drawn_within_three_quarters_of_a_second() -> None:
    board = Board()
    for n in range(7):
        board.draw(pen.route([(100, 100 + n), (900, 100 + n), (900, 600)]), Tie(), 0, start=(0, 0), rest=None)
    board.wipe(20.0)
    assert [m.goes for m in board.marks] == sorted(m.goes for m in board.marks)
    assert board.frame(20.0 + 0.75 + 0.07) [0] == []


def test_nothing_is_to_be_done_while_nothing_moves() -> None:
    board = Board()
    mark = step(board)
    assert board.wakes(0.1) == 0.1
    t = mark.drawn_at + 2
    board.frame(t - 0.5)
    for n in range(60):
        board.frame(t - 0.5 + n / 120)
    assert board.wakes(t) == pytest.approx(board.free_at + NUDGES[0])
    board.go_home((574, 104), t)
    board.wipe(t)
    end = t + 0.01
    while (wakes := board.wakes(end)) is not None:
        end = max(wakes, end) + 1 / 60
        board.frame(end)
        assert end < t + 4
    assert board.empty(end)


def test_with_less_motion_pointer_stroke_and_words_are_there_at_once() -> None:
    board = Board(still=True)
    mark = step(board)
    (now,), pointer = board.frame(0.001)
    assert now.stretches[0] == (0, len(mark.strokes[0].points)) and (now.note.wide, now.note.words) == (90, 1)
    assert (pointer.x, pointer.y, pointer.lean) == (926, 473, 0)


def test_the_pointer_is_at_the_tip_of_every_stroke_of_a_drawing_as_it_is_drawn() -> None:
    board = Board()
    drawn = [board.draw(pen.circle((x, 300, 40, 30)), Tie(), 0, start=(0, 0), rest=None) for x in (100, 500, 900)]
    for mark in drawn:
        now = mark.begins + mark.gesture.lasts * 0.8
        shown, pointer = board.frame(now)
        one = next(one for one in shown if one.mark is mark)
        assert (pointer.x, pointer.y) == pytest.approx(mark.strokes[0].points[one.stretches[0][1] - 1], abs=3)


def test_an_arrow_that_was_asked_for_has_its_words_off_the_thing() -> None:
    spot = place.spot((420, 474, 180, 44), (100, 34), [], (0, 0, 1280, 720), far=True)
    (a, b) = spot.arrow
    assert 100 < math.dist(a, b) < 220 and b[0] > 600 and spot.words[0] > 720
