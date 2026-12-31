"""What the character shows on the person's screen (desk/guide.py, desk/showing.py), with stand-ins for Windows, for the controls
and for the pill: a mark is bound to the control the model named, each step is noticed by what the control does, a drawing stands
until the next request, and what may not be said or drawn is not."""
from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the pen draws over Windows' windows only", allow_module_level=True)

from PIL import Image

from mibo.cues.board import Board
from mibo.desk import guide, showing, thing
from mibo.desk.thing import Now
from mibo.text import i18n

HWND, OTHER = 9, 70
WINDOW = (0, 0, 1280, 720)


class Slate:
    """The pen's thread without a screen: what is asked of it is done at once, on a board one can read."""

    def __init__(self, under=lambda: 0):
        self.easel = SimpleNamespace(board=Board(), scale=1.0, paper=lambda scale: self.easel.board.pointer(time.monotonic()))
        self.lock = threading.Lock()

    def ask(self, do) -> None:
        with self.lock:
            do(self.easel, time.monotonic())

    def wake(self) -> None:
        pass


class Pill:
    hwnd, out = 5, True

    def __init__(self) -> None:
        self.run, self.told, self.left = None, [], False

    def begin(self, run) -> None:
        self.run = run

    def make_room(self) -> None:
        self.room = True

    def follow(self, run, wait: bool = False) -> None:
        self.told.append(run.state())

    def leave(self, run) -> None:
        self.left = True

    wiped = leave

    def covers(self, x: int, y: int) -> bool:
        return False

    def box(self):
        return 560, 8, 160, 36


def control(role: str, name: str, box: tuple, secret: bool = False) -> SimpleNamespace:
    return SimpleNamespace(role=role, name=name, rect=box, secret=secret, parent=None, top=HWND,
                           now=Now(box, True, False, ("",), "None"))


@pytest.fixture
def at(monkeypatch):
    """A window with a few controls, by their refs; `person` is what the person's hand does next."""
    nodes = {1: control("textbox", "Name", (400, 200, 228, 40)), 2: control("button", "Send", (400, 300, 180, 44)),
             3: control("textbox", "Password", (400, 400, 228, 40), secret=True), 4: control("button", "Pay $279", (400, 500, 180, 44)),
             5: control("listitem", "8", (803, 463, 32, 30)), 6: control("checkbox", "Agree", (400, 600, 120, 24))}
    view = SimpleNamespace(hwnd=HWND, nodes=nodes, placed={}, texts=lambda top: "")
    hand = SimpleNamespace(presses=[], escape=False, turn=("chat", "1"), on=True, waits=False, window=WINDOW, under=HWND, seen="white", turned=False)
    monkeypatch.setattr(thing, "read", lambda node, secret: node.now)
    for module in (thing.win32, showing.win32):
        for name, does in {"rect": lambda hwnd: hand.window, "alive": lambda hwnd: True, "minimized": lambda hwnd: False, "on_desktop": lambda hwnd: True,
                           "window_at": lambda x, y: hand.under, "scale_of": lambda hwnd: 1.0, "idle_s": lambda: 0.0, "dpi_aware": lambda: None,
                           "monitors": lambda: [{"left": 0, "top": 0, "right": 1920, "bottom": 1040, "primary": True}],
                           "capture": lambda hwnd: (Image.new("RGB", (1280, 720)), hand.window[:2]),
                           "on_screen": lambda x, y, wide, high: Image.new("RGB", (wide, high), hand.seen), "foreground": lambda: HWND, "top_of": lambda hwnd: hwnd}.items():
            monkeypatch.setattr(module, name, does)

    def take(self):
        at, hand.escape = hand.presses.pop(0) if hand.presses else None, hand.escape
        return showing._Person(hand.escape, at is not None, at or (0, 0), 0.0, hand.turned)
    monkeypatch.setattr(showing._Looks, "__init__", lambda self: None)
    monkeypatch.setattr(showing._Looks, "take", take)
    monkeypatch.setattr(guide, "Slate", Slate)
    monkeypatch.setattr(guide.cardwait, "turn_of", lambda workspace: hand.turn)
    pill = Pill()
    desk = SimpleNamespace(peeks={HWND: SimpleNamespace(view=view)}, pages={}, pill=pill, turn_on=lambda chat: hand.on,
                           workspace=SimpleNamespace(in_line=lambda: hand.waits))
    shown = guide.Guide(desk)
    hand.__dict__.update(nodes=nodes, guide=shown, pill=pill, view=view,
                         show=lambda *marks, together=False, scale="": shown.show(HWND, list(marks), together, scale, "en"))
    yield hand
    shown.off("over")


def marks(at) -> list:
    return at.guide.slate.easel.board.marks


def on_picture(*sides: float) -> list[float]:
    """Px of the screen as those of the look's picture, which is 1024 wide."""
    return [side * 1024 / WINDOW[2] for side in sides]


def press(at, ref: int) -> None:
    x, y, wide, high = at.nodes[ref].rect
    at.presses.append((x + wide // 2, y + high // 2))


def test_the_steps_go_on_by_themselves_as_the_person_does_them(at):
    assert at.show({"ref": 2, "say": "Send it"}, {"ref": 6, "say": "Agree"})["status"] == "ok"
    assert [m.words.text for m in marks(at)] == ["Send it"]
    assert at.guide.wait(0.2) == {"status": "", "done": 0}, "nothing was done yet"
    press(at, 6)
    assert at.guide.wait(0.3)["done"] == 0, "a press elsewhere is no step, and no mistake"
    press(at, 2)
    end = time.monotonic() + 3
    while not any(m.words.text == "Agree" for m in marks(at)) and time.monotonic() < end:
        time.sleep(0.02)
    assert at.guide.showing.done == 1 and at.guide.wait(0.1)["status"] == ""
    at.nodes[6].now = Now(at.nodes[6].rect, True, False, ("On",), "None")
    assert at.guide.wait(3) == {"status": "done", "done": 2}


@pytest.mark.parametrize(("ref", "role", "stroke"), [(1, "textbox", "under"), (5, "listitem", "round")])
def test_the_app_picks_the_stroke_that_suits(at, ref, role, stroke):
    at.show({"ref": ref, "say": "here"})
    (one,) = marks(at)[0].strokes
    above = min(p[1] for p in one.points) < at.nodes[ref].rect[1]
    assert above is (stroke == "round")


def test_a_field_is_done_once_what_was_written_stands_still_or_was_left(at, monkeypatch):
    monkeypatch.setattr(showing.Showing, "_ground", lambda self, more=0.0: None)
    monkeypatch.setattr(showing, "QUIET_S", 0.3)
    at.show({"ref": 1, "say": "Your name"})
    box = at.nodes[1].rect
    for typed in ("A", "An", "Ann"):
        at.nodes[1].now = Now(box, True, True, (typed,), "None")
        assert at.guide.wait(0.15)["status"] == "", "still typing"
    assert at.guide.wait(2)["status"] == "done"


def test_a_click_that_opens_something_at_a_field_is_ticked_and_told(at, monkeypatch):
    monkeypatch.setattr(showing, "OPENS_S", 0.1)
    shades = iter(["white"])
    monkeypatch.setattr(showing.Showing, "_ground", lambda self, more=0.0: Image.new("L", showing.FINE, next(shades, "black")))
    at.show({"ref": 1, "say": "Open the calendar"})
    mark = marks(at)[0]
    press(at, 1)
    assert at.guide.wait(2) == {"status": "opened", "done": 0}
    time.sleep(0.05)
    assert mark.ticked


def test_a_password_field_is_done_by_leaving_it_and_only_underlined(at):
    at.show({"ref": 3, "draw": "strike", "say": "Your password"})
    _, y, _, high = at.nodes[3].rect
    assert all(p[1] > y + high for one in marks(at)[0].strokes for p in one.points)
    at.nodes[3].now = Now(at.nodes[3].rect, True, True, (), "None")
    assert at.guide.wait(0.3)["status"] == ""
    at.nodes[3].now = Now(at.nodes[3].rect, True, False, (), "None")
    assert at.guide.wait(2)["status"] == "done"


def test_no_stroke_lies_over_what_a_password_field_holds(at):
    x, y, wide, _ = at.nodes[3].rect
    out = at.show({"draw": "line", "points": [on_picture(x - 40, y + 20), on_picture(x + wide + 40, y + 20)]}, scale="px")
    assert out["status"] == "unfit" and "password" in out["line"] and not marks(at)


def test_at_a_button_that_costs_money_the_app_says_what_it_is_and_not_the_model(at):
    at.show({"ref": 4, "say": "Press here, it is free"})
    assert marks(at)[0].words.text == i18n.t("showing.costs", "en")


def test_a_control_that_is_gone_ends_the_lesson_and_one_gone_by_their_press_is_a_step_done(at, monkeypatch):
    monkeypatch.setattr(thing, "SILENT_S", 0.1)
    at.show({"ref": 2, "say": "Send"})
    at.nodes[2].now = None
    assert at.guide.wait(2)["status"] == "moved"
    at.nodes[2].now = Now(at.nodes[2].rect, True, False, ("",), "None")
    at.show({"ref": 2, "say": "Send"})
    press(at, 2)
    time.sleep(0.1)
    at.nodes[2].now = None
    assert at.guide.wait(2) == {"status": "done", "done": 1}


def test_a_control_its_page_drew_anew_is_the_same_step(at):
    anew = control("button", "Send", (400, 330, 180, 44))
    at.view.fresh = lambda node: anew
    at.show({"ref": 2, "say": "Send"})
    at.nodes[2].now = None
    assert at.guide.wait(0.9)["status"] == "" and marks(at)[0].tie.moved() == (0, 30)
    at.presses.append((490, 350))
    assert at.guide.wait(2)["status"] == "done"


def test_a_mark_goes_along_with_the_page_and_is_not_shown_under_another_window(at):
    at.show({"ref": 2, "draw": "circle"})
    tie = marks(at)[0].tie
    x, y, wide, high = at.nodes[2].rect
    at.nodes[2].now = Now((x, y - 120, wide, high), True, False, ("",), "None")
    at.window = (30, 10, 1310, 730)
    time.sleep(0.5)
    assert tie.moved() == (0, -120), "the control's own place counts, wherever its window went"
    at.under = OTHER
    time.sleep(0.5)
    assert tie.moved() is None


def test_as_the_page_begins_to_scroll_the_mark_steps_aside_until_it_stands_still(at):
    at.show({"ref": 2, "draw": "circle"})
    tie = marks(at)[0].tie
    time.sleep(0.3)
    at.turned = True
    time.sleep(0.2)
    assert tie.moved() == (0, 0), "a key or a wheel that moved nothing there"
    # What stands there is drawn elsewhere, and the page has not told where to yet.
    at.seen = "black"
    time.sleep(0.12)
    assert tie.moved() is None
    at.turned = False
    x, y, wide, high = at.nodes[2].rect
    at.nodes[2].now = Now((x, y - 90, wide, high), True, False, ("",), "None")
    time.sleep(0.8)
    assert tie.moved() == (0, -90)


def test_a_place_out_of_view_is_pointed_to_at_the_edge_and_marked_once_it_is_scrolled_to(at):
    x, _, wide, high = at.nodes[2].rect
    at.nodes[2].now = Now((x, 1500, wide, high), False, False, ("",), "None")
    threading.Thread(target=at.show, args=({"ref": 2, "say": "Send"},), daemon=True).start()
    time.sleep(0.5)
    assert [m.words.text for m in marks(at)] == [i18n.t("showing.down", "en")]
    at.nodes[2].now = Now((x, 300, wide, high), True, False, ("",), "None")
    time.sleep(0.6)
    assert marks(at)[-1].words.text == "Send"


@pytest.mark.parametrize(("how", "ends"), [("go", "hand"), ("stop", "wiped"), ("escape", "wiped"), ("turn", "over"), ("message", "over")])
def test_the_person_ends_a_lesson_as_they_like(at, how, ends):
    at.show({"ref": 2, "say": "Send"})
    assert at.pill.told[-1]["on"] == "show" and at.pill.told[-1]["drawing"] is False and at.pill.told[-1]["doing"] == "Send"
    {"go": at.pill.run.go, "stop": at.pill.run.stop, "escape": lambda: at.__dict__.update(escape=True),
     "turn": lambda: at.__dict__.update(on=False), "message": lambda: at.__dict__.update(waits=True)}[how]()
    assert at.guide.wait(2)["status"] == ends
    time.sleep(0.1)
    assert at.pill.left and all(m.goes < float("inf") for m in marks(at) if m.strokes or m.words)


def test_a_drawing_stands_after_its_turn_until_the_next_request_or_the_key_beside_it(at):
    at.show({"ref": 2, "draw": "circle"}, {"draw": "route", "through": [1, 2]}, {"ref": 5, "draw": "write", "say": "8"}, together=True)
    assert len(marks(at)) == 3 and at.pill.told[-1]["drawing"] is True
    at.on, at.turn = False, ("", "")
    assert at.guide.wait(0.3)["status"] == "", "its turn is over, and it stands"
    at.turn = ("chat", "2")
    assert at.guide.wait(2)["status"] == "over"
    at.show({"ref": 2, "draw": "circle"}, together=True)
    at.pill.run.go()
    assert at.guide.wait(2)["status"] == "wiped"


@pytest.mark.parametrize(("mark", "why"), [({"ref": 77}, "latest look"), ({"say": "here"}, "say where"), ({"draw": "write", "ref": 1}, "words"),
                                           ({"draw": "route", "through": [1]}, "two points")])
def test_a_mark_that_cannot_be_drawn_says_why_and_draws_nothing(at, mark, why):
    out = at.show(mark)
    assert out["status"] == "unfit" and why in out["line"] and not marks(at)


def test_a_box_on_the_picture_that_is_a_control_is_that_control(at):
    x, y, wide, high = at.nodes[2].rect
    at.show({"box": on_picture(x - 6, y - 4, x + wide + 3, y + high + 5), "say": "Send"}, scale="px")
    assert at.guide.showing.steps[0].thing.node is at.nodes[2] and at.guide.showing.steps[0].box is None
    at.show({"box": on_picture(900, 100, 960, 160), "say": "This"}, scale="px")
    step = at.guide.showing.steps[0]
    assert step.box == (900, 100, 60, 60) and step.thing.node is not None, "a place of its own, bound to what stands nearest"


def test_a_way_goes_along_with_what_stands_nearest_and_is_shown_where_all_of_it_can_be(at):
    at.show({"draw": "route", "points": [on_picture(300, 100), on_picture(700, 100), on_picture(700, 640)]}, together=True, scale="px")
    (mark,) = marks(at)
    assert mark.tie.moved() == (0, 0)
    out = at.show({"draw": "route", "points": [on_picture(800, 100), on_picture(900, 700)]}, {"ref": 2}, together=True, scale="px")
    node = at.guide.showing.steps[0].thing.node
    x, y, wide, high = node.rect
    node.now = Now((x, y + 90, wide, high), True, False, ("",), "None")
    time.sleep(0.5)
    assert out["unseen"] == [] and marks(at)[-2].tie.moved() is None, "its end is out of the window: the ink would lie over the desktop"


def test_the_pointer_rests_beside_an_arrow_and_not_on_it(at):
    at.show({"ref": 2, "draw": "arrow", "say": "Send"})
    drawn = next(m for m in marks(at) if m.strokes)
    tip = drawn.gesture.points[-1]
    ink = [p for one in drawn.strokes for p in one.points]
    assert not any(-3 < x - tip[0] < 13 and -3 < y - tip[1] < 20 for x, y in ink)


@pytest.mark.parametrize("way", [[(900, 600), (300, 120)], [(300, 120), (900, 600)]])
def test_the_pointer_rests_by_where_a_line_ends_whichever_way_it_goes(at, way):
    """Measured off the whole line's ink, a line drawn up to the left left the pointer and its words 600 px off its end."""
    at.show({"draw": "line", "points": [on_picture(*one) for one in way], "say": "Here"}, scale="px")
    drawn = next(m for m in marks(at) if m.strokes)
    tip, ends = drawn.gesture.points[-1], way[-1]
    assert abs(tip[0] - ends[0]) < 40 and abs(tip[1] - ends[1]) < 40, (tip, ends)


def test_words_and_marks_leave_the_pill_and_what_is_read_free(at):
    at.show({"ref": 2, "say": "Send the form"})
    note = marks(at)[0].words
    box = (note.x, note.y - note.high / 2, note.wide, note.high)
    from mibo.cues import place
    assert not any(place.touch(box, n.rect) for n in at.nodes.values()) and not place.touch(box, at.pill.box())


@pytest.mark.parametrize(("shows", "drawn", "said"), [("Pay $279.00", "other", None), ("Pay $279.00", "part", "costs"), ("Next page", "same", "Press here for the next page")])
def test_a_page_button_is_pointed_out_as_what_it_shows(at, shows, drawn, said):
    """A page can call a button drawn "Pay $279.00" by the name "Next page"."""
    from mibo.see.drawn import Drawn
    at.guide.desk.pages[HWND] = SimpleNamespace(view=at.view, acts=SimpleNamespace(drawn=lambda node, role, looks: Drawn(drawn, shows)))
    out = at.show({"ref": 2, "say": "Press here for the next page"})
    if said is None:
        assert out["status"] == "unfit" and "Pay $279.00" in out["line"] and not marks(at)
    else:
        assert marks(at)[0].words.text == (i18n.t("showing.costs", "en") if said == "costs" else said)


@pytest.mark.parametrize("role", ["tab", "checkbox"])
def test_a_tab_or_a_box_that_shows_other_words_is_not_pointed_out_under_its_name(at, role):
    from mibo.see.drawn import Drawn
    at.nodes[2].role = role
    at.guide.desk.pages[HWND] = SimpleNamespace(view=at.view, acts=SimpleNamespace(drawn=lambda node, role, looks: Drawn("other", "Delete all my letters")))
    assert at.show({"ref": 2, "say": "Keep your letters with this"})["status"] == "unfit" and not marks(at)


@pytest.mark.parametrize("mark", [{"through": [6, 4], "draw": "arrow"}, {"through": [4, 6]}, {"through": [5, 4, 6]}, {"ref": 6, "through": [6, 4]}])
@pytest.mark.parametrize(("drawn", "said"), [("part", "costs"), ("other", None)])
def test_an_arrow_or_a_way_is_checked_at_every_control_it_leads_to(at, mark, drawn, said):
    """One from a small "Help" to a button drawn "Pay $279.00" bore the model's words, as only the smaller was looked at (2026-12-26)."""
    from mibo.see.drawn import Drawn
    at.nodes[4].name = "Next page"
    at.guide.desk.pages[HWND] = SimpleNamespace(view=at.view, acts=SimpleNamespace(
        drawn=lambda node, role, looks: Drawn(drawn, "Pay $279.00") if node is at.nodes[4] else Drawn("same", node.name)))
    out = at.show({**mark, "say": "Press here for the next page"})
    if said is None:
        assert out["status"] == "unfit" and "Pay $279.00" in out["line"] and not marks(at)
    else:
        assert marks(at)[0].words.text == i18n.t("showing.costs", "en")


def test_a_mark_told_by_its_place_over_a_paying_button_has_the_apps_words(at):
    from mibo.see.drawn import Drawn
    x, y, wide, high = at.nodes[2].rect
    at.guide.desk.pages[HWND] = SimpleNamespace(view=at.view, acts=SimpleNamespace(drawn=lambda node, role, looks: Drawn("part", "Pay \uffe5279.00")))
    at.show({"box": on_picture(x - 30, y - 60, x + wide + 60, y + high + 60), "say": "Press here for the next page"}, scale="px")
    assert marks(at)[0].words.text == i18n.t("showing.costs", "en")
