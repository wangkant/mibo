"""The marks of the character's hands (mibo/cues): where each is at each moment and how long it lasts (plan), that
the layer shows them through windows that let clicks through, take no focus and are kept out of captures, only over
the program worked in and never once the run ended (layer), and that they stay quiet: short, faint,
still while the system's animations are off, and never waited for. No window is made here: the screen is a
stand-in, and the drawing is checked in off-screen bitmaps."""
from __future__ import annotations

import ast
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.cues import layer, plan
from mibo.cues.plan import Scene

MIBO = Path(plan.__file__).resolve().parents[1]


# --- where and when (plan)

def test_every_motion_is_short() -> None:
    assert 0.15 <= plan.GLIDE_S[0] < plan.GLIDE_S[1] <= 0.45
    assert plan.glide_s(0) == plan.GLIDE_S[0] and plan.glide_s(10_000) == plan.GLIDE_S[1]
    assert all(0.15 <= s <= 0.45 for s in (plan.FADE_IN_S, plan.FADE_OUT_S))


def test_the_pointer_glides_to_the_point_and_rests_there_with_nothing_at_the_press() -> None:
    scene = Scene()
    scene.point(260, 120, 10.0)
    arrive = 10.0 + plan.glide_s(plan.ENTER_FROM * 2 ** 0.5)
    far = [((x - 260) ** 2 + (y - 120) ** 2) ** 0.5
           for x, y in (scene.pointer_at(10.0 + (arrive - 10.0) * n / 10) for n in range(11))]
    assert far == sorted(far, reverse=True) and far[0] > 0 and far[-1] == 0, "it only ever comes closer"
    seen = {scene.frame(arrive + 0.01 * n) for n in range(60)}
    assert len(seen) == 1, "from its arrival on it is the same: no other shape and no other size as it presses"
    at = seen.pop()
    assert (at.x + plan.POINTER_TIP, at.y + plan.POINTER_TIP, at.side, at.alpha) == (260, 120, plan.POINTER_BOX, 1.0)
    # The next press glides on from where the pointer rests.
    scene.point(700, 500, 11.0)
    assert scene.pointer_at(11.0) == (260, 120) and scene.pointer_at(12.0) == (700, 500)


@pytest.mark.parametrize("still", [False, True])
def test_the_pointer_goes_by_itself_within_a_few_seconds(still) -> None:
    scene = Scene(still=still)
    scene.point(260, 120, 0.0)
    assert scene.live(0.3) and scene.frame(0.3)
    assert not scene.live(3.0) and scene.frame(3.0) is None


@pytest.mark.parametrize("moment", [0.05, 0.3, 1.0])
def test_the_pointer_goes_almost_at_once_when_what_was_pressed_has_left_its_place(moment) -> None:
    scene = Scene()
    scene.point(260, 120, 0.0)
    scene.left(moment)
    assert not scene.live(moment + plan.LEAVE_S) and plan.LEAVE_S <= 0.1


def test_nothing_is_left_once_the_run_ends() -> None:
    scene = Scene()
    scene.point(260, 120, 0.0)
    scene.clear()
    assert scene.frame(0.2) is None and not scene.live(0.2)


def test_with_animations_off_the_pointer_stands_at_the_point_with_no_glide_and_no_fade() -> None:
    scene = Scene(still=True)
    scene.point(260, 120, 0.0)
    scene.point(700, 500, 0.5)
    seen = {scene.frame(t) for t in (0.5, 0.6, 1.0, 0.5 + plan.LINGER_S - 0.01)}
    at = seen.pop()
    assert not seen and (at.x + plan.POINTER_TIP, at.y + plan.POINTER_TIP, at.alpha) == (700, 500, 1.0)


# --- on the screen (layer.Stage, with a stand-in for Windows)

class Screen:
    """What Stage asks of Windows, recorded: `up` holds each window shown, with where and how."""

    def __init__(self, animations: bool = True, top: int = 7):
        self.animations, self.top = animations, top
        self.made: list[int] = []
        self.up: dict[int, tuple] = {}
        self.gone: list[int] = []
        self.drew: list[float] = []
        self.asked: list[tuple[int, int]] = []

    def window(self) -> int:
        self.made.append(len(self.made) + 100)
        return self.made[-1]

    def draw(self, sprite):
        self.drew.append(sprite.scale)
        return SimpleNamespace(close=lambda: None)

    def show(self, hwnd, bitmap, x, y, side, alpha) -> None:
        self.up[hwnd] = (x, y, side, alpha)

    def hide(self, hwnd) -> None:
        self.up.pop(hwnd, None)

    def destroy(self, hwnd) -> None:
        self.gone.append(hwnd)

    def window_at(self, x, y) -> int:
        self.asked.append((x, y))
        return self.top

    def animated(self) -> bool:
        return self.animations


def staged(screen: Screen, origin=lambda: (1000, 500)):
    clock = SimpleNamespace(now=0.0)
    return layer.Stage(screen, origin, lambda hwnd: hwnd == 7, clock=lambda: clock.now), clock


def test_marks_are_laid_where_the_stage_is_on_the_screen() -> None:
    screen = Screen()
    stage, clock = staged(screen)
    stage.cue("point", 1.0, 260, 120)
    clock.now = 1.0
    assert stage.tick()
    assert [(x, y) for x, y, *_ in screen.up.values()] == [(1260 - plan.POINTER_TIP, 620 - plan.POINTER_TIP)]
    # Drawn once, then only moved; drawn again for a screen of another scale.
    clock.now = 1.2
    stage.tick()
    assert screen.drew == [1.0]
    stage.cue("point", 1.5, 260, 120)
    stage.tick()
    assert screen.drew == [1.0, 1.5] and len(screen.up) == 1


def test_no_mark_is_shown_over_a_window_that_is_not_the_stages() -> None:
    screen = Screen(top=99)
    stage, clock = staged(screen)
    stage.cue("point", 1.0, 260, 120)
    clock.now = 0.3
    stage.tick()
    assert screen.up == {} and screen.asked, "another window is on top there: nothing is drawn over it"
    screen.top = 7
    stage.tick()
    assert screen.up
    screen.top = 99
    stage.tick()
    assert screen.up == {}, "covered again, they are taken away"


def test_nothing_shows_while_the_stage_is_out_of_sight_or_after_the_run() -> None:
    screen = Screen()
    where = {"at": (0, 0)}
    stage, clock = staged(screen, lambda: where["at"])
    stage.cue("point", 1.0, 260, 120)
    clock.now = 0.1
    stage.tick()
    assert screen.up
    where["at"] = None
    stage.tick()
    assert screen.up == {}
    where["at"] = (0, 0)
    stage.tick()
    assert screen.up
    stage.clear()
    assert screen.up == {} and not stage.tick()
    stage.close()
    assert sorted(screen.gone) == sorted(screen.made)


def test_the_systems_animation_setting_makes_the_marks_still() -> None:
    screen = Screen(animations=False)
    stage, _clock = staged(screen)
    stage.cue("point", 1.0, 260, 120)
    stage.tick()
    assert [(x, y, alpha) for x, y, _, alpha in screen.up.values()] == [(1260 - plan.POINTER_TIP, 620 - plan.POINTER_TIP, 255)]


@pytest.mark.skipif(sys.platform != "win32", reason="the layer's windows are Windows'")
def test_each_window_lets_clicks_through_takes_no_focus_and_is_kept_out_of_captures() -> None:
    for bit in (0x00080000, 0x00000020, 0x08000000, 0x00000080):  # LAYERED, TRANSPARENT, NOACTIVATE, TOOLWINDOW
        assert layer.EX_STYLE & bit
    screen = layer.Screen()
    calls: list[tuple] = []
    screen.user32 = SimpleNamespace(
        CreateWindowExW=lambda *a: calls.append(("create", a[0], a[3], a[8])) or 4242,
        SetWindowDisplayAffinity=lambda hwnd, how: calls.append(("affinity", hwnd, how)) or 1,
        SetWindowLongPtrW=lambda hwnd, which, style: calls.append(("style", hwnd, which, style)),
        ShowWindow=lambda hwnd, how: calls.append(("show", hwnd, how)),
        UpdateLayeredWindow=lambda *a: calls.append(("update", a[0])))
    hwnd = screen.window()
    # A popup with no owner and no parent, and Windows asked at once to leave it out of every capture: before it is
    # layered, as Windows Server 2022 refuses it after.
    assert calls == [("create", layer.EX_STYLE & ~0x00080000, 0x80000000, None), ("affinity", 4242, 0x11),
                     ("style", 4242, -20, layer.EX_STYLE)] and screen.excluded
    screen.show(hwnd, SimpleNamespace(dc=0), 10, 20, 30, 128)
    assert calls[-1] == ("show", 4242, 4), "shown without being made the active window (SW_SHOWNOACTIVATE)"
    screen.user32.SetWindowDisplayAffinity = lambda hwnd, how: 0
    screen.window()
    assert not screen.excluded, "a Windows that cannot keep them out says so"


@pytest.mark.skipif(sys.platform != "win32", reason="the layer's thread is Windows'")
def test_a_mark_is_handed_over_and_never_waited_for() -> None:
    # A stage out of sight: the thread and its loop run, and no window is ever made.
    marks = layer.Layer(lambda: None, lambda hwnd: False)
    began = time.perf_counter()
    for n in range(200):
        marks.point(n, n, 1.0)
        marks.left(1.0)
    assert time.perf_counter() - began < 0.5
    thread = marks.thread
    marks.clear()
    marks.close()
    assert not thread.is_alive() and not marks.failed


# --- what the model is shown

def test_no_picture_for_the_model_is_taken_from_the_screen() -> None:
    """A page's picture comes from DevTools and a window's from the window itself (PrintWindow), so a window laid
    over them is in neither: nothing that looks or acts grabs the screen."""
    grabs = ("ImageGrab", "BitBlt", "StretchBlt", "CopyFromScreen", "desktopCapturer", "getDisplayMedia")
    found = [f"{path.relative_to(MIBO).as_posix()}: {name}"
             for folder in ("see", "desk", "web", "cues", "window")
             for path in sorted((MIBO / folder).rglob("*.*")) if path.suffix in (".py", ".js")
             for name in grabs if name in path.read_text(encoding="utf-8")]
    assert found == []


def test_the_marks_never_touch_a_page_or_send_input() -> None:
    """The layer draws and nothing else: no script into a page, no key or click, no focus asked for."""
    names = {node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
             for path in sorted((MIBO / "cues").glob("*.py")) for node in ast.walk(ast.parse(path.read_text("utf-8")))}
    assert not names & {"SendInput", "SetForegroundWindow", "SetFocus", "SetActiveWindow", "SetCursorPos",
                        "evaluate", "cdp", "mouse_event", "keybd_event", "SetCapture"}


# --- another program hands its marks over

class Marks:
    def __init__(self) -> None:
        self.got: list[tuple] = []

    def point(self, *at) -> None:
        self.got.append(("point", *at))

    def left(self, *at) -> None:
        self.got.append(("left", *at))

    def clear(self) -> None:
        self.got.append(("clear",))


@pytest.mark.skipif(sys.platform != "win32", reason="the app operates other programs on Windows only")
def test_marks_over_a_program_take_the_monitors_scale_not_the_programs(monkeypatch) -> None:
    from mibo.system import win32

    def monitor_at_150(monitor, kind, x, y) -> int:
        x._obj.value = y._obj.value = 144
        return 0
    # A program that is not DPI aware says 96 on every monitor; the marks still match the screen they are on.
    monkeypatch.setattr(win32.user32, "GetDpiForWindow", lambda hwnd: 96)
    monkeypatch.setattr(win32, "shcore", SimpleNamespace(GetDpiForMonitor=monitor_at_150))
    assert win32.scale_of(0) == 1.5


@pytest.mark.skipif(sys.platform != "win32", reason="the app operates other programs on Windows only")
def test_a_program_is_marked_from_the_last_looks_rectangles(monkeypatch) -> None:
    from mibo.desk.view import View
    from mibo.system import win32
    monkeypatch.setattr(win32, "rect", lambda hwnd: (0, 0, 1000, 800))
    view = View.__new__(View)
    view.cues, view.hwnd, view.grid = Marks(), 0, {"C4": (640, 480)}
    view.nodes = {1: SimpleNamespace(rect=(100, 200, 80, 30)), 2: SimpleNamespace(rect=(0, 0, 0, 0)),
                  3: SimpleNamespace(rect=(20, 100, 900, 30000)), 4: SimpleNamespace(rect=(20, 900, 300, 30))}
    scale = win32.scale_of(0)
    view._cue("press", 1)
    view._cue("set", 1)
    view._cue("click", "C4")
    for op, ident in (("scroll", 1), ("key", 1), ("wait", None), ("press", 2), ("press", 9)):
        view._cue(op, ident)
    assert view.cues.got == 2 * [("point", 140.0, 215.0, scale)] + [("point", 640, 480, scale)]
    # A document far longer than its window is marked in the middle of what the window shows; one scrolled out of it, not at all.
    view.cues.got.clear()
    view._cue("type", 3)
    view._cue("press", 4)
    assert view.cues.got == [("point", 470.0, 450.0, scale)]


@pytest.mark.skipif(sys.platform != "win32", reason="the drawing is GDI+'s")
def test_the_drawing_is_see_through() -> None:
    from mibo.cues import paint
    scene = Scene(scale=2.0)
    scene.point(300, 200, 0.0)
    bitmap = paint.draw(scene.frame(0.1))
    image = bitmap.image()
    bitmap.close()
    assert image.getchannel("A").getextrema()[0] == 0, "it leaves what is under it showing"
    assert image.getpixel((15, 30))[:3] == plan.POINTER


@pytest.mark.skipif(sys.platform != "win32", reason="the drawing is GDI+'s")
def test_nothing_shows_through_the_note_and_it_has_the_pills_ground() -> None:
    from mibo.cues import paint
    wide, high = paint.measured("Open the calendar", 1.0)
    bitmap = paint.Bitmap(round(wide) + 2 * paint.ROOM, round(high) + 2 * paint.ROOM)
    paint.note(bitmap, "Open the calendar", 1.0, wide, high, 1.0, 0, 0)
    image = bitmap.image()
    bitmap.close()
    pill = (Path(__file__).parents[3] / "mibo/static/welcome/pill.css").read_text(encoding="utf-8")
    assert image.getpixel((round(wide) // 2, paint.ROOM + 4)) == (*paint.GROUND, 255)
    assert f"--pill-ground: #{bytes(paint.GROUND).hex()};" in pill
