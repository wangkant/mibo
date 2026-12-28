"""The pet's window by its parts, with stand-ins for its form, the screen and Windows' calls: how it makes room for
what the figure stands on and gives it back, where it takes the pointer, the person's text size, the screens it stands
on as they come and go, when it stays out of sight and is not to speak, and its menu's colours and faces."""
from __future__ import annotations

import io
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from harness import characters
from PIL import Image

from mibo import consoles
from mibo.panels import look, vrm
from mibo.system import quiet
from mibo.window import native, petchat, petmenu, petoff
from mibo.window.native import SW_HIDE
from mibo.window.pet import CARD_EDGE, CARD_SIDE, PET_FIGURE, PET_SIZE, SHADOW, PetApi, PetWindow
from mibo.window.petmoves import PetMoves

# The screen's work area: left, top, right, bottom.
AREA = SimpleNamespace(Left=0, Top=0, Right=1600, Bottom=860, Width=1600, Height=860)
# The article's surface (card.css) and how much it lifts Mibo.
FIND, LIFT = (432, 168), 166


class Form:
    """A window's place, as WinForms keeps it."""

    def __init__(self, left: int, bottom: int, scale: float = 1.0) -> None:
        self._scale, self.Handle = scale, 7
        wide, high = (int(side * scale) for side in PET_SIZE)
        self.SetBounds(left, bottom - high, wide, high)

    def SetBounds(self, left: int, top: int, wide: int, high: int) -> None:
        self.Left, self.Top, self.Width, self.Height = left, top, wide, high

    @property
    def Right(self) -> int:
        return self.Left + self.Width

    @property
    def Bottom(self) -> int:
        return self.Top + self.Height

    def box(self) -> tuple[int, int, int, int]:
        return self.Left, self.Top, self.Right, self.Bottom


class Pet(PetWindow, PetMoves):
    """The pet's half of the app window, standing on the ground at `left`, its feet at `bottom`."""

    def __init__(self, left: int = 1200, bottom: int = AREA.Bottom, scale: float = 1.0, monitor: float = 1.0) -> None:
        self._init_pet()
        self.told: list[str] = []
        self.shows: list[int] = []
        self._pet = SimpleNamespace(native=Form(left, bottom, scale), evaluate_js=self._page)
        self._pet_hwnd, self._pet_scale = 7, scale
        self._pet_text = scale / monitor
        self._outline = (10, 24, 190, 210)
        self._floor = AREA.Bottom
        self._user32 = SimpleNamespace(ShowWindow=lambda hwnd, how: self.shows.append(how),
                                       IsWindowVisible=lambda hwnd: self.visible,
                                       MonitorFromWindow=lambda hwnd, how: 1)
        self.opened, self._leaving = True, False

    def _page(self, script: str):
        self.told.append(script)
        return self._pet.native.Width / self._pet_scale if script == "innerWidth" else None

    def _on_pet(self, action) -> None:
        action()

    def _shape(self) -> None:
        self.parts = self._parts(self._pet.native.Width, self._pet.native.Height)

    @property
    def visible(self) -> bool:
        return not self.shows or self.shows[-1] != SW_HIDE

    @property
    def figure(self) -> tuple[int, int]:
        """The figure's cell on the screen as it stands on what is out: its left edge and its bottom."""
        form = self._pet.native
        left = form.Right - round(PET_SIZE[0] * self._pet_scale) if self._card == "left" else form.Left
        return left, form.Bottom - round(self._lift * self._pet_scale)


@pytest.fixture(autouse=True)
def screen(monkeypatch):
    forms = ModuleType("System.Windows.Forms")
    area = SimpleNamespace(WorkingArea=AREA)
    forms.Screen = SimpleNamespace(FromControl=lambda form: area, FromHandle=lambda handle: area)
    for name in ("System", "System.Windows"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.setitem(sys.modules, "System.Windows.Forms", forms)
    monkeypatch.setattr(native, "work_area", lambda user32, box: (AREA.Left, AREA.Top, AREA.Right, AREA.Bottom))
    monkeypatch.setattr("time.sleep", lambda seconds: None)


def test_on_the_taskbar_the_window_grows_up_and_the_figure_rises_onto_the_card() -> None:
    pet = Pet()
    before, stood = pet._pet.native.box(), pet.figure
    assert pet._pet_card(*FIND, LIFT) == ["left", 0]
    form = pet._pet.native
    # Its right side and its bottom keep their place; it is out of sight until the page is laid out for it.
    assert (form.Right, form.Bottom) == (before[2], before[3])
    assert (form.Width, form.Height) == (FIND[0] + CARD_SIDE + CARD_EDGE, LIFT + PET_FIGURE[1])
    assert pet.figure == (stood[0], stood[1] - LIFT) and not pet.visible
    pet._show_grown()
    assert pet.visible
    # Taken away, it is as it was, and shows at once.
    assert pet._pet_card(0, 0, 0) == ["", 0]
    assert form.box() == before and pet.visible


@pytest.mark.parametrize(("room", "drop"), [(400, LIFT), (60, 60)])
def test_higher_on_the_screen_the_card_opens_under_feet_that_stay_where_they_are(room, drop) -> None:
    pet = Pet(bottom=AREA.Bottom - room)
    before, stood = pet._pet.native.box(), pet.figure
    assert pet._pet_card(*FIND, LIFT) == ["left", drop]
    form = pet._pet.native
    assert form.Bottom == before[3] + drop <= AREA.Bottom
    assert pet.figure == (stood[0], stood[1] - (LIFT - drop))
    # A taller one, and a lower one, from there: the ground it stood on is not lost.
    for need in (LIFT + 45, 70):
        assert pet._pet_card(FIND[0], need + 2, need) == ["left", min(need, room)]
        assert pet.figure == (stood[0], stood[1] - (need - min(need, room)))
    # The page draws it on the ground again before it shows.
    assert pet._pet_card(0, 0, 0) == ["", 0]
    assert form.box() == before and not pet.visible


def test_the_card_goes_to_the_right_where_the_screen_ends_on_the_left_and_a_lower_one_moves_nothing() -> None:
    pet = Pet(left=40)
    assert pet._pet_card(*FIND, LIFT) == ["right", 0]
    form = pet._pet.native
    assert form.Left == 40
    grown = form.box()
    pet._show_grown()
    shows = len(pet.shows)
    # "Not interested" is lower: only where the window takes the pointer changes, so it is not hidden for it.
    pet._pet_card(300, 90, 88)
    assert form.box() == grown and len(pet.shows) == shows


def test_it_takes_the_pointer_over_the_figure_where_it_stands_and_over_the_card_with_its_shadow() -> None:
    pet = Pet(scale=1.5, monitor=1.5)
    pet._pet_card(*FIND, LIFT)
    form = pet._pet.native
    figure, card = pet.parts
    left, top = form.Width - 300, form.Height - round((PET_FIGURE[1] + LIFT) * 1.5)
    assert figure == (left + 15, top + 36, left + 285, top + 315, 0)
    right, bottom = form.Width - round(CARD_SIDE * 1.5), form.Height - round(CARD_EDGE * 1.5)
    more = round(SHADOW * 1.5)
    assert card[:4] == (right - round(FIND[0] * 1.5) - more, bottom - round(FIND[1] * 1.5) - more, right + more, bottom + more)
    # Short of every side of the window, where a see-through corner can come out white.
    assert card[0] > 0 and card[1] > 0 and card[2] < form.Width and card[3] < form.Height


def test_while_the_figure_steps_up_or_down_the_window_takes_the_pointer_all_the_way() -> None:
    pet = Pet()
    form = pet._pet.native
    pet._pet_room(True)
    pet._pet_lifted(34)
    (whole,) = pet.parts
    assert whole == (0, form.Height - PET_FIGURE[1] - 34, form.Width, form.Height, 0)
    # On its way down it is still that high at first.
    pet._pet_lifted(0)
    assert pet.parts == [whole]
    pet._pet_room(False)
    assert pet.parts == [(10, form.Height - PET_FIGURE[1] + 24, 190, form.Height - 4, 0)]


def _off(monkeypatch, pet: Pet) -> None:
    monkeypatch.setattr(petoff.petchat, "of", lambda owner: SimpleNamespace(away=lambda fade: None))
    monkeypatch.setattr(petoff.petchat, "warm", lambda owner: None)
    petoff.apply(pet, False)
    # What the page does then: it puts away the card, and the figure takes no pointer.
    pet._pet_card(0, 0, 0)
    pet._pet_spots([], True)


def test_turned_off_with_a_card_out_it_comes_back_where_it_stood(monkeypatch) -> None:
    pet = Pet(left=900, bottom=500)
    stood = pet._pet.native.box()
    # The window's bottom went down for the card.
    pet._pet_card(*FIND, LIFT)
    _off(monkeypatch, pet)
    assert pet.parts == []
    petoff.apply(pet, True)
    assert pet._pet.native.box() == stood and pet.told[-1] == "window.petOff && petOff(false)"


def test_turned_off_as_the_taskbar_moves_it_comes_back_on_the_taskbar(monkeypatch) -> None:
    pet = Pet(left=900)
    _off(monkeypatch, pet)
    monkeypatch.setattr(native, "work_area", lambda user32, box: (0, 0, 1600, AREA.Bottom - 40))
    pet._screens_changed()
    petoff.apply(pet, True)
    assert (pet._pet.native.Left, pet._pet.native.Bottom) == (900, AREA.Bottom - 40)


def _chat_beside(pet: Pet) -> tuple[int, int, int, int]:
    """Where the small chat comes out: left, top, width, height."""
    def place(hwnd, box) -> None:
        box._obj.left, box._obj.top, box._obj.right, box._obj.bottom = pet._pet.native.box()
    pet._user32.GetWindowRect = place
    return petchat.Compact(pet)._spot()[:4]


def test_the_small_chat_stands_on_the_ground_the_figure_does_while_a_card_goes() -> None:
    pet = Pet(left=900, bottom=600)
    beside = _chat_beside(pet)
    pet._pet_card(300, 90, 88)
    assert pet._pet.native.Bottom == 688 and _chat_beside(pet) == beside


def test_the_small_chat_is_whole_on_the_screen_at_the_largest_text_size() -> None:
    left, top, wide, high = _chat_beside(Pet(left=900, scale=2.25))
    assert (top, high) == (AREA.Top, AREA.Height) and left >= AREA.Left and left + wide <= AREA.Right


@pytest.mark.parametrize("text", [1.0, 1.5, 2.25])
def test_the_window_is_as_big_as_the_page_draws_it_at_the_persons_text_size(monkeypatch, text) -> None:
    """WebView2 draws a page at the monitor's scale times the text size of Settings > Accessibility."""
    pet, monitors = Pet(scale=1.25, monitor=1.25), [1.25]
    monkeypatch.setattr(native, "monitor", lambda user32, box: ((0, 0, 1600, 900), monitors[0]))
    monkeypatch.setattr(native, "onto", lambda user32, box, on: box[:2])
    form = pet._pet.native
    pet._pet_scaled(1.25 * text)
    assert (form.Width, form.Height) == tuple(int(side * 1.25 * text) for side in PET_SIZE)
    # Whole on the screen, its feet where they were.
    assert form.Bottom == AREA.Bottom and form.Right <= AREA.Right
    # A card, a walk and the monitor's scale go by the same number; the monitor's alone is never written back.
    assert pet._pet_card(*FIND, LIFT)[0] == "left"
    assert form.Width == pytest.approx(450 * 1.25 * text, abs=1)
    pet._pet_card(0, 0, 0)
    here = form.Left = 400
    pet._pet_place(100, 0)
    assert form.Left - here == round(100 * 1.25 * text)
    monitors[0] = 1.5
    pet._pet_rescaled(1.5, (0, 0, 0, 0))
    assert form.Width == int(PET_SIZE[0] * 1.5 * text)
    # The page then says the same, and nothing changes.
    shows = len(pet.shows)
    pet._pet_scaled(1.5 * text)
    assert len(pet.shows) == shows


def test_a_card_out_keeps_its_place_on_the_ground_at_another_scale(monkeypatch) -> None:
    pet = Pet(bottom=500)
    monkeypatch.setattr(native, "onto", lambda user32, box, on: box[:2])
    monkeypatch.setattr(native, "monitor", lambda user32, box: ((0, 0, 1600, 900), 1.5))
    pet._pet_card(*FIND, LIFT)
    stood = pet.figure[1]
    pet._pet_rescaled(1.5, (0, 0, 0, 0))
    assert pet.figure[1] == stood
    pet._pet_card(0, 0, 0)
    assert pet._pet.native.Bottom == 500


@pytest.mark.parametrize(("stood", "left", "bottom"), [
    # On the taskbar of a screen that is gone or smaller now: on the taskbar of what is left, whole.
    ((1640, 860), 600, 560),
    # On a taskbar that moved under it: with it.
    ((100, 860), 100, 560),
    # Put somewhere up the screen, and still on it: left where the person put it.
    ((100, 400), 100, 400),
    # Up a screen that is gone: whole on the one that is left.
    ((1640, 800), 600, 560)])
def test_when_a_screen_goes_or_shrinks_the_figure_is_still_on_one(monkeypatch, stood, left, bottom) -> None:
    # Told on the ground; or while its head is over the app window's edge, which it comes back from later.
    pet, peeking = Pet(*stood), Pet(*stood)
    peeking._attached = True
    monkeypatch.setattr(native, "work_area", lambda user32, box: (0, 0, 800, 560))
    for one in (pet, peeking):
        one._screens_changed()
    form = pet._pet.native
    assert (form.Left, form.Bottom, form.Width, form.Height) == (left, bottom, *PET_SIZE)
    assert peeking._pet.native.box() == Pet(*stood)._pet.native.box() and peeking._whole(*stood) == (left, bottom)


def test_on_a_taskbar_it_goes_back_down_when_the_screen_grows_again(monkeypatch) -> None:
    pet, now = Pet(100, 860), [(0, 0, 800, 560)]
    monkeypatch.setattr(native, "work_area", lambda user32, box: now[0])
    pet._screens_changed()
    now[0] = (0, 0, 1600, 860)
    pet._screens_changed()
    assert pet._pet.native.Bottom == 860


@pytest.mark.parametrize("side", ["left", "right"])
def test_tucked_at_a_side_it_is_at_that_side_of_the_screen_whatever_its_size(monkeypatch, side) -> None:
    pet, now = Pet(0 if side == "left" else 600, 560), [(0, 0, 800, 560)]
    monkeypatch.setattr(native, "work_area", lambda user32, box: now[0])
    pet._side, pet._bare, pet._floor = side, True, 560
    for right in (1600, 1280):
        now[0] = (0, 0, right, 860)
        pet._screens_changed()
        assert pet._pet.native.Left == (0 if side == "left" else right - PET_SIZE[0])
    # Brought out, it stands where it is.
    pet._bare, stood = False, pet._pet.native.Left
    now[0] = (0, 0, 1600, 860)
    pet._screens_changed()
    assert pet._pet.native.Left == stood


def test_a_screen_that_shrinks_with_a_card_out_keeps_figure_and_card_together(monkeypatch) -> None:
    pet = Pet()
    pet._pet_card(*FIND, LIFT)
    form = pet._pet.native
    wide = form.Width
    monkeypatch.setattr(native, "work_area", lambda user32, box: (0, 0, 800, 560))
    pet._screens_changed()
    assert (form.Right, form.Bottom, form.Width) == (800, 560, wide) and pet.figure == (600, 560 - LIFT)


def test_the_figure_stays_away_while_a_video_fills_its_screen_and_the_person_works_on_another(monkeypatch) -> None:
    pet, still = Pet(), [True]
    pet._hushed, state = True, {"quiet": False}
    pet._bring_back = lambda: (setattr(pet, "_hushed", False), pet.shows.append(4))
    monkeypatch.setattr(quiet, "active", lambda: state["quiet"])
    monkeypatch.setattr(quiet, "fills", lambda monitor: still[0] and monitor == 1)
    # The window in front is another one now, on another screen: quiet is over, the video is not.
    pet._wake_pet()
    assert pet._hushed and pet.told == []
    still[0] = False
    pet._wake_pet()
    assert not pet._hushed and pet.told == ["petQuiet(false)"]
    # The tray's own “Show desktop pet” is the person's word, video or not.
    pet._hushed, pet._by_hand, still[0] = True, True, True
    pet._wake_pet()
    assert not pet._hushed


def test_a_line_is_heard_only_from_a_figure_in_sight_that_may_disturb(monkeypatch) -> None:
    pet = Pet()
    api = PetApi(pet)
    assert pet.heard()
    for name, value in (("_pet_off", True), ("_hushed", True), ("_pose", "peek"), ("opened", False)):
        was = getattr(pet, name)
        setattr(pet, name, value)
        assert not pet.heard(), name
        setattr(pet, name, was)
    api.snooze(3_600_000)
    assert not pet.heard()
    api.snooze(0)
    assert pet.heard()


def test_the_menu_is_in_the_apps_own_colours() -> None:
    sheet = (look.ASSETS / "tokens.css").read_text(encoding="utf-8")
    light, dark = sheet.split("@media (prefers-color-scheme: dark)")
    for theme, part in (("light", light), ("dark", dark)):
        solid = dict(re.findall(r"--pa-([\w-]+): (#\w{6});", part))
        clear = {name: (int(shade), float(share)) for name, shade, share in re.findall(r"--pa-([\w-]+): rgba\((\d+), \d+, \d+, ([\d.]+)\);", part)}
        on = ["#" + bytes(round(ground + (shade - ground) * share) for ground in bytes.fromhex(solid["surface"][1:])).hex()
              for shade, share in (clear["hover"], clear["line"])]
        assert petmenu.MENU_COLORS[theme] == (solid["surface"], solid["ink"], *on, solid["accent"]), theme


TRAY = """
import clr
for name in ("System.Windows.Forms", "System.Drawing"):
    clr.AddReference(name)
from types import SimpleNamespace
from mibo.system import win32
from mibo.text import i18n
from mibo.window import petmenu
words = i18n.words("tray", "en")
presses = dict.fromkeys(("_open_click", "_settings_click", "_pet_click", "_tuck_click", "_quit_click"), lambda sender, event: None)
for dark in (False, True):
    win32.dark_apps = lambda: dark
    for off, hushed, pet in ((False, False, "hide"), (True, False, "pet"), (False, True, "pet")):
        menu = petmenu.tray(SimpleNamespace(words=lambda: words, pet=True, _pet_off=off, _hushed=hushed, **presses), 1.5)
        rows = [row for row in menu.Items if row.Text]
        print([row.Text for row in rows] == [words[key] for key in ("open", "settings", pet, "quit")])
        print(not any(row.Font.Bold for row in rows))
        print(f"#{menu.Renderer.back.ToArgb() & 0xFFFFFF:06x}" == petmenu.MENU_COLORS["dark" if dark else "light"][0])
        menu.Dispose()
"""


@pytest.mark.skipif(sys.platform != "win32", reason="a WinForms menu")
def test_the_notification_areas_menu_has_the_pets_look_and_offers_the_pet_as_it_stands():
    # In its own process, where .NET is loaded: no menu is shown.
    root = Path(consoles.__file__).parents[1]
    done = subprocess.run([sys.executable, "-c", TRAY], capture_output=True, text=True, timeout=120, check=True,
                          cwd=root, env={**os.environ, "PYTHONPATH": str(root)}, creationflags=consoles.NO_WINDOW)
    assert done.stdout.split() == ["True"] * 18, done.stdout + done.stderr


def test_each_character_has_its_face_in_the_menu_and_ones_own_the_still_of_its_model(tmp_path) -> None:
    desktop = tmp_path / "runtime" / "desktop"
    characters.pack(tmp_path, "bailong")
    for key in ("mibo", "bailong"):
        for named in (key, f"character:{key}"):
            picture = look.face(desktop, named)
            with Image.open(io.BytesIO(petmenu.round_face(picture, picture.stat().st_mtime, 36))) as face:
                assert face.size == (36, 36) and face.mode == "RGBA"
                # A circle: see-through in the corners, drawn in the middle and to each side.
                alpha = face.getchannel("A")
                assert [alpha.getpixel(at) for at in ((0, 0), (35, 0), (0, 35), (35, 35))] == [0] * 4
                assert min(alpha.getpixel(at) for at in ((18, 18), (18, 1), (1, 18), (34, 18), (18, 34))) > 200
    # One's own without a model has none, and shows its initial.
    assert look.face(desktop, "character:custom") is None
    kept = vrm.folder(desktop) / "face.webp"
    kept.parent.mkdir(parents=True)
    Image.new("RGB", (320, 380), "teal").save(kept)
    assert look.face(desktop, "custom") == kept



def test_turned_on_with_the_app_window_open_its_head_is_there_at_once() -> None:
    pet = Pet()
    pet._bare, pet._attached = True, True
    pet._shape()
    pet._hold = lambda: None
    assert pet.parts == []
    pet._pet_spots([], False)
    assert pet.parts and pet.visible
    pet.shows.clear()
    pet._pet_spots([], False)
    assert pet.shows == [], "nothing new, nothing drawn anew"


def _at_work(pet: Pet, monkeypatch, minimized: list[bool], maximized: bool = False) -> list[str]:
    """The app window beside the pet, on the screen unless `minimized` holds True; what was asked of it, in order."""
    did: list[str] = []

    def down() -> None:
        minimized[0] = True
        did.append("minimize")
    pet._main_hwnd = 3
    pet._window = SimpleNamespace(minimize=down)
    pet._user32.IsIconic = lambda hwnd: minimized[0]
    pet._user32.IsWindowVisible = lambda hwnd: True
    pet._put_away = lambda: (did.append("rest"), pet._out_of_sight())
    pet._bring_back = lambda: (did.append("wake"), setattr(pet, "_hushed", False), pet.shows.append(4))
    pet._on_ui, pet._away = lambda action: action(), lambda out: None
    pet._leave_ground = lambda: None
    pet._attach = lambda behind=False: did.append(f"attach behind={behind}")
    monkeypatch.setattr(quiet, "active", lambda: False)
    monkeypatch.setattr(quiet, "fills", lambda monitor: False)
    monkeypatch.setattr(native, "placement", lambda user32, hwnd: SimpleNamespace(flags=2 if maximized else 0))
    return did


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own windows")
def test_while_mibo_works_on_the_screen_the_pet_is_gone_and_the_window_waits_in_the_taskbar(monkeypatch) -> None:
    from mibo.window import pill
    pet, down = Pet(), [False]
    did = _at_work(pet, monkeypatch, down)
    monkeypatch.setattr(pill, "behind", lambda hwnd, front: (did.append(f"behind {front}"), down.__setitem__(0, False)))
    assert pet.pet_by() is True and did == ["minimize", "rest"] and pet.told == ["petQuiet(true)"] and not pet.visible
    # Nothing brings it back meanwhile: not the end of a game, not the watch of the cursor.
    pet._wake_pet()
    assert pet._hushed
    pet.come_behind(70)
    assert did[2:] == ["behind 70", "attach behind=True"] and pet.told == ["petQuiet(true)"]
    pet.pet_back()
    # The page hears where it is before it draws the figure coming up there.
    assert did[-1] == "wake" and pet.told[1:] == ['petPose("peek")', "petQuiet(false)"]


@pytest.mark.parametrize("down, maximized", [(False, False), (True, True)])
def test_a_window_they_brought_back_or_had_maximized_is_left_as_it_is(monkeypatch, down, maximized) -> None:
    pet = Pet()
    did = _at_work(pet, monkeypatch, [down], maximized)
    pet.come_behind(70)
    assert did == [] and pet._pose == "standing"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own windows")
def test_a_page_loaded_anew_is_told_where_the_figure_is_and_one_put_away_stays_away(monkeypatch) -> None:
    from mibo.window import pill
    pet, down = Pet(), [False]
    did = _at_work(pet, monkeypatch, down)
    monkeypatch.setattr(pill, "behind", lambda hwnd, front: down.__setitem__(0, False))
    api = PetApi(pet)
    # Its page last drew it over the app window, which went to the taskbar while the figure was out of sight.
    pet._told_pose = "peek"
    pet.pet_by()
    # The page loads anew in another language, and pywebview shows its see-through window as it does.
    pet.shows.append(native.SW_SHOWNOACTIVATE)
    assert api.state() == {"pose": "standing", "quiet": True, "off": False} and not pet.visible
    pet.come_behind(70)
    pet.pet_back()
    assert did[-1] == "wake" and pet.told[-2:] == ['petPose("peek")', "petQuiet(false)"]
    pet._pet_off = True
    assert api.state() == {"pose": "peek", "quiet": False, "off": True} and pet.visible
