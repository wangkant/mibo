"""The person's hand on a run in another program (desk/strip.py), with stand-ins for Windows and for the pill that shows it:
their mouse over the window pauses it until they rest, their keys and clicks there until Continue; what lies over the
window is not the window; Esc and Ctrl+Alt+M stop it; and when the pill and the app's own window learn of it."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app works in other programs on Windows only", allow_module_level=True)

from mibo.desk import strip
from mibo.desk.view import View
from mibo.system import win32

PAGE, OTHER, PILL = 9, 70, 5


class Pill:
    """The pill as the run tells it: over the points of `box`."""

    def __init__(self) -> None:
        self.hwnd, self.box, self.told, self.rooms = PILL, (800, 0, 1200, 60), [], 0

    def begin(self, run) -> None:
        self.run = run

    def follow(self, run, wait: bool = False) -> None:
        self.told.append((run.state(), run.point, wait))

    def leave(self, run) -> None:
        self.run = None

    def make_room(self) -> None:
        self.rooms += 1

    def covers(self, x: int, y: int) -> bool:
        left, top, right, bottom = self.box
        return left <= x < right and top <= y < bottom


@pytest.fixture
def at(monkeypatch):
    """A run in the window PAGE, with none of its own thread; `now` is the clock, `under` the window under the mouse."""
    clock = SimpleNamespace(now=100.0, under=PAGE, front=PAGE, idle=0.0, asks=False, on=True, alive=True, caret=None, halts=0)
    monkeypatch.setattr(strip.time, "monotonic", lambda: clock.now)
    monkeypatch.setattr(strip.threading.Thread, "start", lambda self: None)
    monkeypatch.setattr(strip.threading.Event, "wait", lambda self, timeout=None: True)
    monkeypatch.setattr(strip, "caret", lambda: clock.caret)
    for name, does in {"alive": lambda hwnd: clock.alive, "window_at": lambda x, y: clock.under, "foreground": lambda: clock.front,
                       "top_of": lambda hwnd: hwnd, "idle_s": lambda: clock.idle, "pid_of": lambda hwnd: strip.os.getpid() if hwnd == 7 else 1}.items():
        monkeypatch.setattr(win32, name, does)
    pill = Pill()

    def halts() -> None:
        clock.halts += 1
    run = strip.Strip(PAGE, pill, asks=lambda: clock.asks, on=lambda: clock.on, on_halt=halts)

    def after(seconds: float) -> None:
        clock.now += seconds
        run.tick()

    def mouse(*points, message=strip.WM_MOUSEMOVE) -> None:
        for x, y in points:
            run._moused(message, x, y)

    def key(code: int, up: bool = False) -> bool:
        return run._pressed(SimpleNamespace(vkCode=code, flags=0), up)
    clock.__dict__.update(run=run, pill=pill, after=after, mouse=mouse, key=key)
    return clock


def test_the_mouse_over_the_window_pauses_it_until_it_rests_and_no_longer(at):
    at.mouse((100, 100), (103, 100))
    assert at.run.halted == "", "a knock on the desk"
    at.mouse((140, 100))
    assert (at.run.halted, at.run.why, at.halts) == ("paused", strip.MOVED, 1) and at.run.state()["rests"]
    at.after(2.9)
    at.mouse((180, 100))
    at.after(2.9)
    assert at.run.halted == "paused"
    at.after(0.2)
    assert at.run.halted == ""


@pytest.mark.parametrize("does, why", [
    (lambda at: at.mouse((100, 100), message=strip.WM_LBUTTONDOWN), strip.CLICKED), (lambda at: at.key(0x41), strip.TYPED)])
def test_what_may_have_changed_something_there_waits_for_continue(at, does, why):
    """Also after the mouse had paused it on its way there."""
    at.mouse((100, 100), (140, 100))
    does(at)
    at.idle = 60.0
    at.after(60)
    assert (at.run.halted, at.run.why) == ("paused", why) and not at.run.state()["rests"]
    at.run.go()
    assert at.run.halted == "" and at.halts == 1


def test_the_wheel_moves_the_page_and_changes_nothing(at):
    at.mouse((100, 100), message=strip.WM_MOUSEWHEEL)
    assert at.run.why == strip.MOVED


def test_another_window_over_it_and_the_pill_are_not_the_window(at):
    """They go on working in a window that lies over the one the character works in."""
    at.under = OTHER
    at.mouse((100, 100), (300, 300))
    at.mouse((300, 300), message=strip.WM_LBUTTONDOWN)
    at.under = PAGE
    at.mouse((900, 20), (1000, 30))
    at.mouse((1000, 30), message=strip.WM_LBUTTONDOWN)
    at.front = OTHER
    assert at.key(0x41) is False and at.run.halted == ""


def test_one_who_kept_the_computer_busy_is_waited_for_until_they_rest(at):
    at.run.busy()
    at.after(5)
    assert at.run.halted == "paused" and at.run.state()["busy"]
    at.idle = 3.0
    at.after(0.1)
    assert at.run.halted == ""


@pytest.mark.parametrize("pause, rested", [
    (lambda at: at.run.busy(), True), (lambda at: at.mouse((100, 100), (140, 100)), True),
    # The wheel over it moved its page; a key or a click there, let go on with Continue, may have changed something.
    (lambda at: at.mouse((100, 100), message=strip.WM_MOUSEWHEEL), False), (lambda at: (at.key(0x41), at.run.go()), False),
    (lambda at: (at.mouse((100, 100), message=strip.WM_LBUTTONDOWN), at.run.go()), False)], ids=["busy", "mouse", "wheel", "key", "click"])
def test_only_a_pause_that_went_on_by_itself_and_left_the_window_untouched_lets_the_step_be_done_again(at, pause, rested):
    pause(at)
    at.idle = 3.0
    at.after(3.1)
    assert at.run.halted == "" and at.run.rested(PAGE) is rested


def test_a_window_they_clicked_in_earlier_in_the_run_is_never_taken_as_untouched(at):
    at.under = OTHER
    at.mouse((300, 300), message=strip.WM_LBUTTONDOWN)
    at.run.busy()
    at.idle = 3.0
    at.after(3.1)
    assert at.run.rested(PAGE) and not at.run.rested(OTHER)


def test_esc_stops_it_once_in_its_window_and_twice_from_any_other(at):
    at.front = OTHER
    assert at.key(strip.VK_ESCAPE) is False
    # Held down it repeats: one press.
    at.now += 0.3
    assert at.key(strip.VK_ESCAPE) is False and at.run.halted == ""
    at.key(strip.VK_ESCAPE, up=True)
    at.now += 1.5
    assert at.key(strip.VK_ESCAPE) is False and at.run.halted == "", "too late for the second"
    at.key(strip.VK_ESCAPE, up=True)
    at.now += 0.4
    assert at.key(strip.VK_ESCAPE) is True and at.run.halted == "stopped" and at.key(strip.VK_ESCAPE, up=True) is True


def test_on_their_turn_it_waits_for_continue_and_what_they_do_in_the_window_is_theirs(at):
    """Signing in takes their keys, clicks and Esc in the window (a password manager's list closes by it): none stops or changes the
    wait, resting does not end it, and Esc twice or Stop still stop it."""
    at.run.yours("Sign in to GitHub")
    assert at.run.state() | {"reply": []} == {"on": "work", "doing": "Sign in to GitHub", "halted": "paused", "rests": False, "busy": False,
                                             "yours": True, "reply": []} and at.halts == 1
    at.mouse((100, 100), (140, 100))
    at.mouse((140, 100), message=strip.WM_LBUTTONDOWN)
    assert at.key(0x41) is False and at.key(strip.VK_ESCAPE) is False
    at.key(strip.VK_ESCAPE, up=True)
    at.idle = 60.0
    at.after(30)
    assert (at.run.halted, at.run.why) == ("paused", strip.YOURS) and at.halts == 1
    at.run.go()
    assert at.run.halted == "" and not at.run.state()["yours"]
    at.run.yours("Sign in to GitHub")
    assert at.key(strip.VK_ESCAPE) is False
    at.key(strip.VK_ESCAPE, up=True)
    at.now += 0.4
    assert at.key(strip.VK_ESCAPE) is True and at.run.halted == "stopped", "Esc twice stops it from anywhere"


def test_on_the_pill_esc_is_the_pages_and_counts_for_the_next_one_elsewhere(at):
    at.front = PILL
    for _ in range(2):
        assert at.key(strip.VK_ESCAPE) is False
        at.key(strip.VK_ESCAPE, up=True)
    assert at.run.halted == ""
    at.front = OTHER
    assert at.key(strip.VK_ESCAPE) is True and at.run.halted == "stopped"


def test_work_over_in_a_moment_shows_nothing_and_leaves_the_apps_window(at):
    at.after(0.7)
    assert at.pill.told == [] and at.pill.rooms == 0
    at.after(0.2)
    at.after(0.1)
    assert len(at.pill.told) == 2 and at.pill.rooms == 1, "room is made once: a window they bring back stays"


@pytest.mark.parametrize("waits", ["asks", "paused"])
def test_what_waits_on_the_person_shows_at_once(at, waits):
    if waits == "asks":
        at.asks = True
    else:
        at.key(0x41)
    at.after(0.1)
    assert len(at.pill.told) == 1


def test_the_apps_window_stays_while_they_type_in_it(at):
    at.front = 7
    at.key(0x41)
    for _ in range(4):
        at.after(0.7)
    assert at.pill.rooms == 0 and at.run.halted == ""
    at.after(1)
    assert at.pill.rooms == 1


def test_the_pill_goes_off_the_point_worked_at_and_off_their_text_cursor(at):
    at.run.clear(20, 500)
    assert at.pill.told == [], "a point beside it moves nothing"
    at.run.clear(900, 30)
    assert at.pill.told[-1][1:] == ((900, 30), True)
    at.caret = (1100, 20)
    at.after(1)
    assert at.pill.told[-1][1:] == ((1100, 20), False)


def test_a_stop_holds_in_the_next_program_and_a_window_that_closed_does_not(at):
    at.alive = False
    at.after(1)
    assert at.run.halted == "stopped"
    at.alive = True
    at.run.use(10, lambda: [10])
    assert at.run.halted == ""
    at.run.stop()
    at.run.go()
    at.run.use(11, lambda: [11])
    assert at.run.halted == "stopped"


def test_a_page_closed_on_their_turn_stays_theirs_and_their_stop_after_a_close_holds(at):
    """Ctrl+W on the sign-in page leaves the turn theirs, with Continue and Stop; once a window closed, their Stop or Esc twice holds in
    the next program, which takes back only the close. (2027-01-02 check of hand_over: a Stop after the close was lost.)"""
    at.run.yours("Sign in to GitHub")
    at.alive = False
    at.after(1)
    assert (at.run.halted, at.run.why) == ("paused", strip.YOURS) and at.run.state()["yours"]
    at.run.go()
    at.after(1)
    assert (at.run.halted, at.run.why) == ("stopped", strip.CLOSED)
    at.run.stop("stopped", "the person pressed Stop")
    at.alive = True
    at.run.use(10, lambda: [10])
    assert at.run.halted == "stopped"
    at.run.halted = at.run.why = ""
    at.alive, at.front = False, OTHER
    at.after(1)
    assert at.key(strip.VK_ESCAPE) is False
    at.key(strip.VK_ESCAPE, up=True)
    at.now += 0.4
    assert at.key(strip.VK_ESCAPE) is True and at.run.why == "the person pressed Esc", "Esc twice is eaten and holds"
    at.alive = True
    at.run.use(11, lambda: [11])
    assert at.run.halted == "stopped"


def test_a_line_to_the_person_is_told_anew_each_time(at):
    at.run.say("Filling in the form")
    at.run.say("", "Done.")
    first = at.run.state()["reply"]
    at.run.say("Checking", "Done.")
    assert first == [1, "Done."] and at.run.state()["reply"] == [2, "Done."] and at.run.state()["doing"] == "Checking"


def test_work_that_is_over_with_its_turn_before_it_showed_shows_no_more(at):
    """(2026-12-24: the pill came to its work once the answer stood under it, and took that away.)"""
    at.on = False
    at.after(strip.SHOWS_AFTER_S + 0.1)
    assert at.pill.told == [] and at.pill.rooms == 0
    at.on = True
    at.after(0.1)
    assert at.pill.told and at.pill.rooms == 1
    # Shown, it stays until it is ended.
    at.on, told = False, len(at.pill.told)
    at.after(0.1)
    assert len(at.pill.told) == told + 1


@pytest.mark.parametrize("minimized", [False, True])
def test_the_front_an_action_took_goes_back_but_to_no_window_in_the_taskbar(monkeypatch, minimized):
    """The app's own window goes there as the work begins, which an action may still have found in front."""
    view, back = View.__new__(View), []
    view.forwarded, view.windows = False, lambda: [PAGE]
    monkeypatch.setattr(win32, "foreground", lambda: PAGE)
    monkeypatch.setattr(win32, "top_of", lambda hwnd: hwnd)
    monkeypatch.setattr(win32, "minimized", lambda hwnd: minimized)
    monkeypatch.setattr(win32, "give_back", back.append)
    view._give_back(OTHER)
    assert back == ([] if minimized else [OTHER])


@pytest.mark.parametrize("op, given", [("wait", 0), ("press", OTHER)])
def test_a_wait_gives_nothing_back_as_the_person_goes_to_the_window_meanwhile(monkeypatch, op, given):
    view, fronts = View.__new__(View), []
    view.own, view.halted, view.cues = set(), lambda: "", None
    view._before, view.describe = dict, lambda ident: ""
    view._give_back = fronts.append
    view._settled = lambda before, front, wait: (fronts.append(front), [])
    monkeypatch.setattr(win32, "foreground", lambda: OTHER)
    view.act(op, None, lambda: "")
    assert fronts == [given, given]
