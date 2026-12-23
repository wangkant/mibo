"""The marks of the character's hands (mibo/cues): where each is at each moment and how long it lasts (plan), that
the layer shows them through windows that let clicks through, take no focus and are kept out of captures, only over
the page or the program worked in and never once the run ended (layer), and that they stay quiet: short, faint,
still while the system's animations are off, and never waited for. No window is made here: the screen is a
stand-in, and the drawing is checked in off-screen bitmaps."""
from __future__ import annotations

import ast
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mibo.cues import layer, plan
from mibo.cues.plan import Scene
from mibo.window import paneop

MIBO = Path(plan.__file__).resolve().parents[1]
BOX = (200, 100, 120, 40, 20)


def kinds(scene: Scene, now: float) -> list[str]:
    return [sprite.kind for sprite in scene.frame(now)]


# --- where and when (plan)

def test_every_motion_is_short() -> None:
    assert 0.15 <= plan.GLIDE_S[0] < plan.GLIDE_S[1] <= 0.45
    assert plan.glide_s(0) == plan.GLIDE_S[0] and plan.glide_s(10_000) == plan.GLIDE_S[1]
    assert all(0.15 <= s <= 0.45 for s in (plan.RIPPLE_S, plan.FADE_IN_S, plan.FADE_OUT_S, plan.INK_S))
    # The band crosses a whole page, so it is given a little longer.
    assert plan.SCAN_S <= 0.6


def test_the_pointer_glides_to_the_control_and_the_ripple_opens_when_it_arrives() -> None:
    scene = Scene()
    scene.click(260, 120, BOX, 10.0)
    target = plan.rest(260, 120, BOX)
    arrive = 10.0 + plan.glide_s(plan.ENTER_FROM * 2 ** 0.5)
    far = [((x - target[0]) ** 2 + (y - target[1]) ** 2) ** 0.5
           for x, y in (scene.pointer_at(10.0 + (arrive - 10.0) * n / 10) for n in range(11))]
    assert far == sorted(far, reverse=True) and far[0] > 0 and far[-1] == 0, "it only ever comes closer"
    assert "ripple" not in kinds(scene, arrive - 0.01) and "ripple" in kinds(scene, arrive + 0.01)
    # The next press glides on from where the pointer rests.
    scene.click(700, 500, None, 11.0)
    assert scene.pointer_at(11.0) == target and scene.pointer_at(12.0) == (700, 500)


def test_the_pointer_rests_on_the_control_past_its_words() -> None:
    x, y = plan.rest(260, 120, BOX)
    assert 260 < x <= BOX[0] + BOX[2] - plan.REST_IN and BOX[1] <= y <= BOX[1] + BOX[3]
    # On a control too small to have a side, it stays on the press.
    assert plan.rest(208, 108, (200, 100, 16, 16)) == (208, 109.6)


def test_the_outline_follows_the_controls_own_corners() -> None:
    scene = Scene()
    scene.click(260, 120, BOX, 0.0)
    outline = next(s for s in scene.frame(0.3) if s.kind == "outline")
    pad = plan.OUTLINE_OUT + plan.OUTLINE_PAD
    assert (outline.x, outline.y, outline.w, outline.h) == (200 - pad, 100 - pad, 120 + 2 * pad, 40 + 2 * pad)
    assert outline.shape == (100, 20)
    scene.typing((0, 0, 300, 30), 5.0)
    assert next(s for s in scene.frame(5.2) if s.kind == "outline").shape == (100, plan.OUTLINE_RADIUS)


def test_ink_is_drawn_along_a_field_as_text_goes_in_and_then_fades() -> None:
    scene = Scene()
    scene.typing((100, 100, 400, 40), 0.0)
    wide = [next(s for s in scene.frame(t) if s.kind == "ink").w for t in (0.05, 0.2, 0.4)]
    assert wide == sorted(wide) and wide[0] < wide[-1] <= 400
    assert "ink" not in kinds(scene, plan.INK_S + plan.FADE_OUT_S + 0.01)


def test_the_band_stays_inside_what_is_read_and_does_not_come_twice_in_a_row() -> None:
    scene = Scene()
    scene.reading((50, 0, 1000, 600), 0.0)
    for n in range(1, 30):
        band = next((s for s in scene.frame(plan.SCAN_S * n / 30) if s.kind == "band"), None)
        if band is not None:
            assert band.x + band.left >= 50 and band.x + band.left + band.wide <= 1050 and band.wide > 0
    assert "band" in kinds(scene, plan.SCAN_S / 2) and "band" not in kinds(scene, plan.SCAN_S + 0.01)
    scene.reading((50, 0, 1000, 600), 1.0)
    assert "band" not in kinds(scene, 1.1), "a second one so soon is not drawn"
    scene.reading((50, 0, 1000, 600), plan.SCAN_APART_S + 0.1)
    assert "band" in kinds(scene, plan.SCAN_APART_S + 0.2)


def test_every_mark_goes_by_itself_within_a_few_seconds() -> None:
    scene = Scene()
    scene.click(260, 120, BOX, 0.0)
    scene.typing(BOX, 0.1)
    scene.reading((0, 0, 800, 600), 0.2)
    assert scene.live(0.3) and scene.frame(0.3)
    assert not scene.live(3.0) and scene.frame(3.0) == []


def test_nothing_is_left_once_the_run_ends() -> None:
    scene = Scene()
    scene.click(260, 120, BOX, 0.0)
    scene.reading((0, 0, 800, 600), 0.0)
    scene.clear()
    assert scene.frame(0.2) == [] and not scene.live(0.2)


def test_with_animations_off_only_a_still_outline_shows() -> None:
    scene = Scene(still=True)
    scene.click(260, 120, BOX, 0.0)
    scene.typing(BOX, 0.0)
    scene.reading((0, 0, 800, 600), 0.0)
    seen = [scene.frame(t) for t in (0.0, 0.3, 0.9)]
    assert all([s.kind for s in frame] == ["outline"] for frame in seen)
    assert len({(s.x, s.y, s.w, s.h, s.alpha) for frame in seen for s in frame}) == 1, "no fade, no move"
    assert scene.frame(plan.HOLD_S + 0.01) == []
    # A press on nothing that has a box: a small ring that does not grow.
    scene.click(50, 50, None, 10.0)
    rings = [scene.frame(t) for t in (10.0, 10.5)]
    assert [s.kind for s in rings[0]] == ["ripple"] and rings[0] == rings[1]


def test_the_marks_are_faint_and_small() -> None:
    scene = Scene()
    scene.click(260, 120, BOX, 0.0)
    scene.typing(BOX, 0.0)
    scene.reading((0, 0, 800, 600), 0.0)
    sprites = [s for n in range(40) for s in scene.frame(n * 0.05)]
    assert all(0 <= s.alpha <= 1 for s in sprites)
    assert max(s.w for s in sprites if s.kind == "ripple") <= 2 * (plan.RIPPLE_R[1] + plan.RIPPLE_W[0] + 2)
    assert max(s.w for s in sprites if s.kind == "pointer") <= 36


# --- on the screen (layer.Stage, with a stand-in for Windows)

class Screen:
    """What Stage asks of Windows, recorded: `up` holds each window shown, with where and how."""

    def __init__(self, animations: bool = True, top: int = 7):
        self.animations, self.top = animations, top
        self.made: list[int] = []
        self.up: dict[int, tuple] = {}
        self.gone: list[int] = []
        self.drew: list[str] = []
        self.asked: list[tuple[int, int]] = []

    def window(self) -> int:
        self.made.append(len(self.made) + 100)
        return self.made[-1]

    def draw(self, sprite):
        self.drew.append(sprite.kind)
        return SimpleNamespace(close=lambda: None)

    def show(self, hwnd, bitmap, x, y, left, wide, high, alpha) -> None:
        self.up[hwnd] = (x, y, left, wide, high, alpha)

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
    stage.cue("click", 1.0, 260, 120, BOX)
    clock.now = 1.0
    assert stage.tick()
    pad = plan.OUTLINE_OUT + plan.OUTLINE_PAD
    assert (1200 - pad, 600 - pad) in [(x, y) for x, y, *_ in screen.up.values()]
    assert set(screen.drew) == {"outline", "pointer"}
    # The pointer drawn once, then only moved.
    clock.now = 1.2
    stage.tick()
    assert screen.drew.count("pointer") == 1


def test_no_mark_is_shown_over_a_window_that_is_not_the_stages() -> None:
    screen = Screen(top=99)
    stage, clock = staged(screen)
    stage.cue("click", 1.0, 260, 120, BOX)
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
    stage.cue("click", 1.0, 260, 120, BOX)
    stage.cue("reading", 1.0, (0, 0, 800, 600))
    clock.now = 0.3
    stage.tick()
    assert len(screen.up) >= 3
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
    stage, clock = staged(screen)
    stage.cue("click", 1.0, 260, 120, BOX)
    clock.now = 0.4
    stage.tick()
    assert screen.drew == ["outline"]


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
    screen.show(hwnd, SimpleNamespace(dc=0), 10, 20, 0, 30, 30, 128)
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
        marks.click(n, n, BOX, 1.0)
        marks.typing(BOX, 1.0)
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
             for folder in ("see", "desk", "web", "cues", "window", "electron")
             for path in sorted((MIBO / folder).rglob("*.*")) if path.suffix in (".py", ".js")
             for name in grabs if name in path.read_text(encoding="utf-8")]
    assert found == []


def test_the_marks_never_touch_a_page_or_send_input() -> None:
    """The layer draws and nothing else: no script into a page, no key or click, no focus asked for."""
    names = {node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
             for path in sorted((MIBO / "cues").glob("*.py")) for node in ast.walk(ast.parse(path.read_text("utf-8")))}
    assert not names & {"SendInput", "SetForegroundWindow", "SetFocus", "SetActiveWindow", "SetCursorPos",
                        "evaluate", "cdp", "mouse_event", "keybd_event", "SetCapture"}


# --- the pane and another program hand their marks over

class Marks:
    def __init__(self) -> None:
        self.got: list[tuple] = []

    def click(self, *at) -> None:
        self.got.append(("click", *at))

    def typing(self, *at) -> None:
        self.got.append(("typing", *at))

    def reading(self, *at) -> None:
        self.got.append(("reading", *at))

    def clear(self) -> None:
        self.got.append(("clear",))


def a_pane(**op) -> paneop.OperatedPane:
    pane = paneop.OperatedPane()
    view = SimpleNamespace(Visible=True, Handle=SimpleNamespace(ToInt64=lambda: 55), ZoomFactor=1.25, Width=1500,
                           Height=900)
    pane.__dict__.update(ui=lambda act: act(), op={"held": "", "steps": [], "card": None, **op}, _view=view,
                         _tab=SimpleNamespace(id=3), _scale=1.5, _cues=Marks(), _cue_view=0, _op_timer=None,
                         _op_last=None, tell=lambda told: None)
    return pane


def test_the_pane_turns_the_pages_px_into_screen_px_by_its_scale_and_zoom() -> None:
    pane = a_pane()
    pane.cue(3, "click", 100, 40, [80, 20, 40, 40, 8])
    pane.cue(3, "typing", [10, 10, 200, 30, 0])
    pane.cue(3, "reading")
    k = 1.5 * 1.25
    assert pane._cues.got == [("click", 100 * k, 40 * k, (80 * k, 20 * k, 40 * k, 40 * k, 8 * k), 1.5),
                              ("typing", (10 * k, 10 * k, 200 * k, 30 * k, 0), 1.5),
                              ("reading", (0, 0, 1500, 900), 1.5)]
    assert pane._cue_view == 55


@pytest.mark.parametrize("state", [{"held": "paused"}, {"held": "stopped"}])
def test_nothing_is_marked_once_the_page_is_the_persons(state) -> None:
    pane = a_pane(**state)
    pane.cue(3, "click", 100, 40, None)
    assert pane._cues.got == []


def test_nothing_is_marked_in_a_tab_that_is_not_in_front_or_with_no_run() -> None:
    pane = a_pane()
    pane.cue(4, "click", 100, 40, None)
    pane._view.Visible = False
    pane.cue(3, "click", 100, 40, None)
    pane._view.Visible, pane.op = True, None
    pane.cue(3, "click", 100, 40, None)
    assert pane._cues.got == []


def test_the_marks_go_when_the_run_ends_or_the_person_takes_the_page() -> None:
    pane = a_pane()
    pane._take(stop=False)
    assert pane._cues.got == [("clear",)] and pane.op["held"] == "paused"
    pane.op_end("stopped", "")
    assert pane._cues.got == [("clear",), ("clear",)]


def test_a_field_longer_than_the_page_is_outlined_as_far_as_it_shows() -> None:
    pane = a_pane()
    # A rich editor 12,000 px tall, and a button half under the bottom edge: the view is 1500 by 900 screen px.
    pane.cue(3, "typing", [10, 100, 400, 12000, 6])
    pane.cue(3, "click", 100, 470, [60, 440, 80, 60, 4])
    k = 1.5 * 1.25
    assert pane._cues.got == [("typing", (10 * k, 100 * k, 400 * k, 900 - 100 * k, 6 * k), 1.5),
                              ("click", 100 * k, 470 * k, (60 * k, 440 * k, 80 * k, 900 - 440 * k, 4 * k), 1.5)]
    pane._cues.got.clear()
    pane.cue(3, "typing", [10, 2000, 400, 30, 6])
    assert pane._cues.got == [], "a field all out of view is not marked"
    assert plan.within((5, 5, 10, 10), (0, 0, 100, 100)) == (5, 5, 10, 10)
    assert plan.within((-50, 90, 200, 400, 8), (0, 0, 100, 100)) == (0, 90, 100, 10, 8)


def test_marks_handed_over_at_once_make_one_layer(monkeypatch) -> None:
    made: list = []

    class Slow(Marks):
        def __init__(self, *args) -> None:
            super().__init__()
            time.sleep(0.05)
            made.append(self)
    monkeypatch.setattr(layer, "Layer", Slow)
    pane, lock = a_pane(), threading.Lock()

    def ui(act) -> None:
        with lock:
            act()
    pane.__dict__.update(ui=ui, _cues=None)
    threads = [threading.Thread(target=pane.cue, args=(3, "click", 10 * n, 10, None)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert len(made) == 1 and len(pane._cues.got) == 6, "one pointer, never two gliding at once"


@pytest.mark.skipif(sys.platform != "win32", reason="the pane is Windows'")
def test_a_point_that_finds_the_view_itself_is_on_the_page() -> None:
    import ctypes
    view = ctypes.windll.user32.GetDesktopWindow()
    pane = a_pane()
    pane._cue_view = view
    assert pane._cue_on_page(view) and not pane._cue_on_page(0)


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
    assert view.cues.got == [("click", 140.0, 215.0, (100, 200, 80, 30), scale), ("typing", (100, 200, 80, 30), scale),
                             ("click", 640, 480, None, scale)]
    # A document far longer than its window is outlined as far as the window shows; one scrolled out of it, not at all.
    view.cues.got.clear()
    view._cue("type", 3)
    view._cue("press", 4)
    assert view.cues.got == [("typing", (20, 100, 900, 700), scale)]


@pytest.mark.skipif(sys.platform != "win32", reason="the drawing is GDI+'s")
def test_the_drawing_is_see_through_and_light() -> None:
    from mibo.cues import paint
    scene = Scene(scale=2.0)
    scene.click(300, 200, (180, 170, 240, 60, 30), 0.0)
    scene.reading((0, 0, 900, 500), 0.0)
    drawn = {}
    for sprite in scene.frame(0.25):
        bitmap = paint.draw(sprite)
        drawn[sprite.kind] = bitmap.image()
        bitmap.close()
    assert set(drawn) == {"band", "outline", "ripple", "pointer"}
    for kind, image in drawn.items():
        alpha = image.getchannel("A")
        assert alpha.getextrema()[0] == 0, f"{kind} leaves what is under it showing"
    # The outline's inside is a wash no one would call a fill, and the band never hides what it crosses.
    outline = drawn["outline"]
    assert outline.getpixel((outline.width // 2, outline.height // 2))[3] <= 16
    assert drawn["band"].getchannel("A").getextrema()[1] <= 90
    assert drawn["pointer"].getpixel((15, 30))[:3] == plan.POINTER
