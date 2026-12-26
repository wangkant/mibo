"""The pill's window at the top of the screen (window/pill.py), over stand-ins for Windows' calls: where it stands for the
window worked in, what of it takes the pointer, how the person's keys bring it up and the focus
goes back, and how the app's own window and the pet make room for the work and come back."""
from __future__ import annotations

import json
import os
import sys
import threading
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the pill is Windows' (a Mac's keys bring up the small chat)", allow_module_level=True)

from mibo.store import appfiles
from mibo.system import win32
from mibo.window import app as window
from mibo.window import native, winforms
from mibo.window import pill as pills

# A screen of 1920 by 1080 with the taskbar at its foot.
AREA = (0, 0, 1920, 1032)
FULL = (0, 0, 1920, 1032)


# ---- Where it stands

@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0])
def test_under_the_browsers_toolbar_and_over_a_window_that_leaves_room(scale):
    screen = tuple(round(side * scale) for side in AREA)
    assert pills.spot(screen, screen, round(84 * scale), scale) == (screen[2] // 2, round(84 * scale) + round(8 * scale))
    low = (200, round(90 * scale), 1700, 900)
    assert pills.spot(screen, low, round(190 * scale), scale)[1] == low[1] - round(44 * scale), "on the desktop, over the window"


def test_it_and_its_bubble_are_on_the_screen_whatever_the_window_and_wherever_it_was_put():
    for area in (AREA, (-1920, 0, 0, 1032), (1920, 200, 4480, 1600)):
        for win in ((area[0] + 100, area[3] - 40, area[2] - 100, area[3] + 600), (area[0], area[1] - 50, area[2], area[3])):
            for put in (None, (0, 0), (0.5, 0.4), (1.2, 1.2)):
                x, y = pills.spot(area, win, win[1] + 32, 1.0, put, None, (160, 0, 180))
                assert area[0] <= x - 160 and x + 160 <= area[2] and area[1] <= y <= area[3] - pills.HIGH, (area, win, put)


@pytest.mark.parametrize("put", [None, (0.1, 0.05), (0.97, 0.05)])
@pytest.mark.parametrize("x", [820, 960, 1175, 30, 1900])
def test_it_makes_way_for_the_point_worked_at(put, x):
    """To the nearer side, on the screen, and only when the point lies under it or its bubble."""
    reach = (160, 0, 180)
    home, top = pills.spot(AREA, FULL, 84, 1.0, put, None, reach)
    goes, same = pills.spot(AREA, FULL, 84, 1.0, put, (x, top + 100), reach)
    assert abs(goes - x) > 160 and goes - 160 >= 0 and goes + 160 <= 1920 and same == top
    if abs(home - x) > 160:
        assert goes == home
    assert pills.spot(AREA, FULL, 84, 1.0, put, (x, top + 200), reach)[0] == home


def test_where_a_page_begins_is_read_off_the_windows_in_the_window(monkeypatch):
    boxes = {1: FULL, 2: (0, 0, 1920, 1032), 3: (0, 86, 1920, 1032), 4: (0, 86, 300, 200)}
    inner = [2, 3, 4]
    monkeypatch.setattr(win32, "rect", boxes.get)
    monkeypatch.setattr(win32, "scale_of", lambda hwnd: 1.0)
    monkeypatch.setattr(win32, "on_desktop", lambda hwnd: True)
    monkeypatch.setattr(win32, "child_windows", lambda hwnd: inner)
    assert pills.content_top(1, True) == 86
    # A program that draws its own title, a browser with no window of its own for the page, and one of neither kind.
    boxes[3] = (0, 2, 1920, 1032)
    assert pills.content_top(1, False) == pills.TITLE
    # Edge just opened: its page has no window yet, only what it draws all of itself on.
    boxes[3] = (0, 8, 1920, 1032)
    assert pills.content_top(1, True) == pills.TABS
    inner.clear()
    assert (pills.content_top(1, True), pills.content_top(1, False)) == (pills.TABS, pills.TITLE)


# ---- The pill over its stand-ins

class Screen:
    """A made pill over the window 70, on AREA; `log` what was asked of Windows and of its page, in order."""

    def __init__(self, monkeypatch, tmp_path) -> None:
        self.log: list = []
        self.classes: dict[int, str] = {}
        self.front, self.boxes = 70, {70: FULL, 9: (0, 0, 0, 0)}
        log = self.log

        def place(hwnd, order, x, y, wide, high, flags) -> None:
            was = self.boxes[hwnd]
            wide, high = (was[2] - was[0], was[3] - was[1]) if flags & 1 else (wide, high)
            self.boxes[hwnd] = (x, y, x + wide, y + high)
            log.append(("place", x, y))

        def shown(hwnd, how) -> None:
            log.append("show" if how else "hide")

        def fronted(hwnd) -> None:
            log.append(("front", hwnd))
            self.front = hwnd
        fake = SimpleNamespace(SetWindowPos=place, SetWindowRgn=lambda *cut: None, ShowWindow=shown, SetForegroundWindow=fronted, GetCursorPos=lambda at: None,
                               GetAsyncKeyState=lambda button: 0x8000 if len(self.path) > 1 else 0)
        monkeypatch.setattr(pills, "user32", fake)
        # Where the mouse goes, one place a look, the last again and again; its button is down until it is there.
        self.path = [(0, 0)]
        monkeypatch.setattr(pills.Pill, "_mouse", lambda pill: self.path.pop(0) if len(self.path) > 1 else self.path[0])
        monkeypatch.setattr(pills, "DRAG_STEP_S", 0)
        monkeypatch.setattr(native, "primary_button", lambda user32: 1)
        monkeypatch.setattr(native, "work_area", lambda user32, box: AREA)
        monkeypatch.setattr(native, "monitor", lambda user32, box: (AREA, 1.0))
        monkeypatch.setattr(native, "text_size", lambda: 1.0)
        for name, does in {"rect": lambda hwnd: self.boxes[hwnd], "alive": lambda hwnd: hwnd in self.boxes, "foreground": lambda: self.front,
                           "class_of": lambda hwnd: self.classes.get(hwnd, ""), "window_at": lambda x, y: 9,
                           "on_desktop": lambda hwnd: True, "top_windows": lambda: list(self.boxes),
                           "root_owner": lambda hwnd: hwnd, "exe_of": lambda pid: "C:\\Apps\\msedge.exe", "pid_of": lambda hwnd: os.getpid() if hwnd in (3, 5, 9) else 1}.items():
            monkeypatch.setattr(win32, name, does)
        monkeypatch.setattr(pills, "content_top", lambda hwnd, browser: 86)
        monkeypatch.setattr(pills.i18n, "step_lang", lambda home: "fr")
        monkeypatch.setattr(winforms, "wake", lambda view: log.append("wake"))
        monkeypatch.setattr(winforms, "rest", lambda view: log.append("rest"))
        form = SimpleNamespace(browser=SimpleNamespace(webview=SimpleNamespace(Focus=lambda: log.append("keys"))), Activate=lambda: None)
        self.owner = SimpleNamespace(storage=tmp_path / "webview", _on_ui=lambda action: action(), _pill=None, _leaving=False, _window="main", _main_hwnd=3,
                                     _tell=lambda view, script: log.append(script), open_at=lambda to: log.append(("open", to)),
                                     pet_by=lambda: log.append("pet by") or True, pet_back=lambda: log.append("pet back"),
                                     come_behind=lambda front: log.append(("behind", front)))
        (tmp_path / "webview").mkdir(exist_ok=True)
        self.pill = pills.of(self.owner)
        self.pill.hwnd, self.pill.window = 9, SimpleNamespace(native=form)

    def calls(self, name: str) -> list:
        """What the page was told by `name`."""
        start = f"window.paPill && paPill.{name}("
        return [json.loads(one[len(start):-1] or "null") for one in self.log if isinstance(one, str) and one.startswith(start)]


@pytest.fixture
def screen(monkeypatch, tmp_path):
    return Screen(monkeypatch, tmp_path)


def _joined(pill) -> None:
    for thread in threading.enumerate():
        if thread.name == "mibo-pill":
            thread.join(5)
    pill._moves.submit(lambda: None).result(5)


class Run:
    """A run as desk/strip.py tells it."""

    def __init__(self, hwnd: int = 70) -> None:
        self.hwnd, self.point, self.waiting, self.said = hwnd, None, False, {"on": "work", "doing": "a"}

    def state(self) -> dict:
        return self.said


def test_the_keys_bring_it_up_over_the_window_and_pressed_in_it_it_goes(screen):
    screen.pill.press(70)
    assert screen.log.index("wake") < screen.log.index("show") < screen.log.index(("front", 9)) < screen.log.index("keys")
    assert screen.calls("open") == [{"mark": True, "low": False, "came": 1, "lang": "fr"}] and screen.pill.summoned and screen.pill.out
    screen.log.clear()
    screen.pill.press(9)
    assert screen.calls("press") == [{"mark": True, "low": False, "came": 2, "lang": "fr"}] and len(screen.log) == 1, "its page draws it going first"
    pills._Api(screen.pill).away(1)
    assert screen.pill.out, "that was the time before"
    pills._Api(screen.pill).away(2)
    assert screen.log[1:] == [("front", 70), "rest", "hide"] and not screen.pill.out


def test_pressed_again_while_it_is_still_coming_the_keys_open_it_once(screen):
    """The first press soon after the start waits for its page to be made; nobody sees that and one presses again."""
    going, made = threading.Event(), threading.Event()

    def slow() -> None:
        going.set()
        made.wait(5)
        screen.pill.window = window
    window, screen.pill.window, screen.pill._make = screen.pill.window, None, slow
    first = threading.Thread(target=screen.pill.press, args=(70,))
    first.start()
    going.wait(5)
    screen.pill.press(70)
    made.set()
    first.join(5)
    assert screen.pill.out and len(screen.calls("open")) == 1 and screen.calls("press") == []


def test_left_for_another_program_it_takes_no_focus_back(screen):
    screen.pill.press(70)
    screen.front = 80
    screen.pill.lost()
    assert screen.log[-1] == "window.paPill && paPill.left()"
    screen.log.clear()
    screen.pill.away(back=True)
    assert screen.log == ["rest", "hide"]


def test_a_run_shows_it_with_no_focus_and_follows_the_window(screen):
    run = Run()
    screen.pill.begin(run)
    screen.pill.follow(run)
    _joined(screen.pill)
    assert ("front", 9) not in screen.log and "keys" not in screen.log and screen.log.count("show") == 1
    assert screen.calls("at") == [{"on": "work", "doing": "a", "chat": "", "home": False, "mark": True, "low": False, "came": 1, "lang": "fr", "n": 1}]
    screen.log.clear()
    screen.pill.follow(run)
    assert screen.log == [], "nothing changed"
    screen.boxes[70] = (0, 300, 900, 900)
    screen.pill.follow(run)
    run.said = {"on": "work", "doing": "b"}
    screen.pill.follow(run)
    assert [one for one in screen.log if one[0] == "place"] and screen.calls("at")[-1]["n"] == 2
    # Another run's last word is not this one's.
    screen.pill.follow(Run())
    assert len(screen.calls("at")) == 1


def test_come_again_for_the_same_run_its_page_is_told_which_time_it_is(screen):
    """Else its word that it goes would count for the time before, and the pill never went."""
    run = Run()
    screen.pill.begin(run)
    for came in (1, 2):
        screen.pill.follow(run)
        _joined(screen.pill)
        assert screen.calls("at")[-1]["came"] == screen.pill.came == came
        pills._Api(screen.pill).away(came)
        assert not screen.pill.out


def test_only_what_it_draws_is_the_pill(screen):
    screen.pill.out = True
    screen.pill.at, screen.pill.parts = (100, 50), [(160, 20, 610, 90)]
    assert screen.pill.covers(261, 71) and not screen.pill.covers(261, 60) and not screen.pill.covers(100, 71)
    screen.pill.out = False
    assert not screen.pill.covers(261, 71)


def _stands(screen) -> tuple[int, int]:
    """The pill's middle and upper edge on the screen, as its window has it."""
    left, top, right, _ = screen.boxes[9]
    return (left + right) // 2, top + (pills.SIZE[1] - pills.TOP - pills.HIGH if screen.pill.low else pills.TOP)


def test_dragged_it_stays_there_and_its_bubble_opens_to_the_middle_of_the_screen(screen, tmp_path):
    screen.pill.press(70)
    assert _stands(screen) == (960, 94)
    screen.path = [(960, 100), (961, 101), (500, 140), (500, 140), (500, 140)]
    screen.pill.drag()
    assert _stands(screen) == (500, 134)
    screen.pill.settle()
    assert _stands(screen) == (500, 134) and screen.pill.low is False
    screen.path = [(500, 140), (900, 940), (900, 940), (900, 940)]
    screen.pill.drag()
    assert _stands(screen) == (900, 934) and screen.log[-1] != "window.paPill && paPill.low(false)"
    assert "window.paPill && paPill.low(true)" in screen.log
    again = pills.Pill(screen.owner)
    assert again.place == list(screen.pill.place)
    screen.pill.put()
    assert _stands(screen) == (960, 94) and appfiles.app_settings(tmp_path)["pill_place"] is None


def test_a_press_that_shakes_moves_nothing(screen, tmp_path):
    screen.pill.press(70)
    screen.path = [(960, 100), (962, 101), (962, 101)]
    screen.pill.drag()
    assert _stands(screen) == (960, 94) and "pill_place" not in appfiles.app_settings(tmp_path)


@pytest.mark.parametrize("front", ["Progman", "Shell_TrayWnd"])
def test_with_the_desktop_or_the_taskbar_in_front_it_stands_by_the_window_that_shows(screen, front):
    """Under that one's address bar, not over it, and at the top, not over the taskbar."""
    screen.boxes[60], screen.classes[60] = (0, 1032, 1920, 1080) if front == "Shell_TrayWnd" else (0, 0, 1920, 1080), front
    screen.pill.press(60)
    assert _stands(screen) == (960, 94)
    screen.pill._top = ()
    screen.boxes[70] = (-32000, -32000, -31840, -31970)
    screen.pill.settle()
    assert _stands(screen) == (960, pills.SIDE), "every window in the taskbar"


def test_the_hidden_mark_is_kept(screen):
    screen.pill.mark(False)
    assert pills.Pill(screen.owner).marked is False


def test_it_does_not_come_up_over_what_their_mouse_points_at(screen):
    run = Run()
    screen.path = [(1000, 110)]
    screen.pill.begin(run)
    screen.pill.follow(run)
    _joined(screen.pill)
    x, _ = _stands(screen)
    assert abs(x - 1000) > pills.WIDE / 2 and run.point == (1000, 110)


def test_a_question_unfolds_beside_what_their_mouse_points_at(screen):
    """One click meant for their own program paid: the question had come up under it (2026-12-26)."""
    run = Run()
    screen.pill.begin(run)
    screen.pill.follow(run)
    _joined(screen.pill)
    api, home = pills._Api(screen.pill), _stands(screen)
    api.shape([[130, 16, 220, 36, 18]], 1)
    screen.path = [(1041, home[1] + 104)]
    asks = [[130, 16, 220, 36, 18], [98, 58, 284, 106, 18]]
    api.shape(asks[:1], 1)
    assert _stands(screen) == home
    api.shape(asks, 1)
    assert abs(_stands(screen)[0] - 1041) > 142 and not screen.pill.covers(1041, home[1] + 104)
    # The mouse that is on it already goes to its buttons.
    stands = _stands(screen)
    screen.path = [(stands[0], stands[1] + 90)]
    api.shape([*asks[:1], [98, 58, 284, 160, 18]], 1)
    assert _stands(screen) == stands


def test_asked_on_it_the_pill_stays_where_it_is_as_the_works_window_opens(screen):
    """It went under the new window's tabs just as Stop was pressed, and the click fell into that window (2026-12-26)."""
    screen.boxes[70], screen.boxes[80] = (300, 400, 1100, 900), FULL
    screen.pill.press(70)
    home, run = _stands(screen), Run(0)
    screen.pill.begin(run)
    screen.pill.follow(run)
    run.hwnd = 80
    screen.pill.follow(run)
    assert _stands(screen) == home
    # The window they were in is gone.
    del screen.boxes[70]
    screen.pill.follow(run)
    assert _stands(screen) == (960, 94)


def test_asked_in_the_chat_it_comes_up_once_there_is_a_window_to_work_in(screen):
    run = Run(0)
    screen.pill.begin(run)
    screen.pill.follow(run)
    _joined(screen.pill)
    assert not screen.pill.out
    run.hwnd = 70
    screen.pill.follow(run)
    _joined(screen.pill)
    assert screen.pill.out


def test_the_apps_window_makes_room_once_and_comes_back_behind_the_one_in_front(screen):
    run = Run()
    screen.pill.begin(run)
    screen.pill.make_room()
    _joined(screen.pill)
    screen.pill.make_room()
    _joined(screen.pill)
    assert screen.log.count("pet by") == 1
    screen.pill.follow(run)
    screen.pill.leave(run)
    screen.pill.ended("done", "")
    # The turn goes on in another program: the window stays away, and is put away again where they brought it back.
    other = Run()
    screen.pill.begin(other)
    screen.pill.make_room()
    screen.pill.follow(other)
    screen.pill.leave(other)
    screen.pill.over()
    _joined(screen.pill)
    assert [one for one in screen.log if one in ("pet by", "pet back", ("behind", 70))] == ["pet by", "pet by", ("behind", 70), "pet back"]


def test_a_question_that_another_window_lies_over_comes_back_above_it(screen, monkeypatch):
    """What a browser unfolds stands over all windows as the pill does. (2026-12-24: Firefox's offer to translate hid a payment's.)"""
    run = Run()
    screen.pill.begin(run)
    screen.pill.follow(run)
    _joined(screen.pill)
    screen.pill.parts = [(0, 0, 140, 36)]
    over = []
    monkeypatch.setattr(win32, "window_at", lambda x, y: 70)
    monkeypatch.setattr(pills.user32, "SetWindowPos", lambda *args: over.append(args[0]))
    screen.pill.settle()
    assert over == [], "with nothing to answer it stays where it is"
    run.waiting = True
    screen.pill.settle()
    assert set(over) == {screen.pill.hwnd}
    monkeypatch.setattr(win32, "window_at", lambda x, y: screen.pill.hwnd)
    over.clear()
    screen.pill.settle()
    assert over == []


def test_what_it_was_opened_over_is_the_window_they_mean(screen):
    """For "this page" asked on it (desk/panel.py before): never one of the app's own, and none once it is away."""
    assert screen.pill.came_over() == 0
    screen.pill.press(70)
    assert screen.pill.came_over() == 70
    screen.pill.away()
    assert screen.pill.came_over() == 0


@pytest.mark.parametrize("front, handed", [(3, True), (5, True), (0, True), (80, False)])
def test_as_the_apps_window_goes_the_window_worked_in_has_the_keys(screen, front, handed):
    """Also where a small window of the app's own had them, and not when they are in another program already."""
    screen.pill.begin(Run())
    screen.front = front
    screen.pill.make_room()
    _joined(screen.pill)
    assert screen.log == ["pet by", *([("front", 70)] if handed else [])]


def test_the_keys_of_the_apps_window_go_to_the_window_worked_in_and_not_to_the_bare_desktop(screen):
    screen.pill.begin(Run())
    screen.front = 3
    by = screen.owner.pet_by
    screen.owner.pet_by = lambda: setattr(screen, "front", 60) or by()
    screen.pill.make_room()
    _joined(screen.pill)
    assert screen.log == ["pet by", ("front", 70)]


def test_a_window_that_stood_behind_the_apps_is_not_taken_for_the_one_worked_in(screen):
    """Windows shows it as the app's goes, and the run looks who is in front meanwhile. (2026-12-24: the page stayed under it.)"""
    run = Run()
    screen.pill.begin(run)
    screen.pill.follow(run)
    _joined(screen.pill)
    screen.front = 3
    by = screen.owner.pet_by

    def goes():
        screen.front = 80
        screen.pill.follow(run)
        return by()
    screen.owner.pet_by = goes
    screen.pill.make_room()
    _joined(screen.pill)
    assert screen.log.count(("front", 70)) == 1 and ("front", 80) not in screen.log


def test_a_question_brings_the_apps_window_back_and_leaves_the_pet_away(screen):
    run = Run()
    screen.pill.begin(run)
    screen.pill.make_room()
    _joined(screen.pill)
    run.waiting = True
    for _ in range(3):
        screen.pill.follow(run)
        _joined(screen.pill)
    assert screen.log.count(("behind", 70)) == 1 and "pet back" not in screen.log


def test_the_whole_window_opens_with_the_words_typed(screen):
    screen.pill.press(70)
    pills._Api(screen.pill).full({"goto": "chat", "draft": "Low tide?", "pasted": []})
    assert ("open", "chat") in screen.log and not screen.pill.out
    assert screen.log[-1].startswith("window.paCompact && paCompact.arrive(") and "Low tide?" in screen.log[-1]


@pytest.mark.parametrize("theirs, over", [(70, 0), (0, 0), (70, 8)])
def test_the_window_comes_out_of_the_taskbar_behind_theirs_and_over_none_that_is_always_on_top(monkeypatch, theirs, over):
    placed, shown = [], []
    monkeypatch.setattr(pills, "user32", SimpleNamespace(
        ShowWindow=lambda hwnd, how: shown.append(how), GetWindowLongW=lambda hwnd, which: over,
        SetWindowPos=lambda hwnd, after, *rest: placed.append((after.value, rest[-1]))))
    pills.behind(3, theirs)
    behind = theirs if theirs and not over else pills.wintypes.HWND(-2).value
    assert shown == [native.SW_SHOWNOACTIVATE] and placed == [(behind, 0x13)]


# ---- In the app window

@pytest.mark.parametrize("shown, tool, excluded, pid, high, offered", [
    (True, False, False, 1, False, True), (False, False, False, 1, False, False), (True, True, False, 1, False, False),
    (True, False, True, 1, False, False), (True, False, False, None, False, False), (True, False, False, 1, True, False)])
def test_the_window_in_front_is_offered_when_it_is_another_programs_and_can_be_pictured(
        tmp_path, monkeypatch, shown, tool, excluded, pid, high, offered) -> None:
    monkeypatch.setattr(win32, "shown", lambda hwnd: shown)
    monkeypatch.setattr(win32, "tool_window", lambda hwnd: tool)
    monkeypatch.setattr(win32, "capture_excluded", lambda hwnd: excluded)
    monkeypatch.setattr(win32, "pid_of", lambda hwnd: pid or os.getpid())
    monkeypatch.setattr(win32, "elevated", lambda who: high and who == pid)
    app = window.AppWindow("http://127.0.0.1:1/#token=t", storage=tmp_path)
    app._pill = SimpleNamespace(out=True, summoned=True, front=70)
    assert app.front_window == (70 if offered else 0)
    # Up for a run, or put away, none is.
    app._pill.summoned = False
    assert app.front_window == 0
