"""The pet's window by its parts, with stand-ins for its form, the screen and Windows' calls: how it makes room for
what the figure stands on and gives it back, where it takes the pointer, the person's text size, and its menu's
colours and faces."""
from __future__ import annotations

import io
import re
import sys
from types import ModuleType, SimpleNamespace

import pytest
from PIL import Image

from mibo.panels import look, vrm
from mibo.window import native, petchat, petmenu, petoff
from mibo.window.native import SW_HIDE
from mibo.window.pet import CARD_EDGE, CARD_SIDE, PET_FIGURE, PET_SIZE, SHADOW, PetWindow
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
        self._user32 = SimpleNamespace(ShowWindow=lambda hwnd, how: self.shows.append(how),
                                       IsWindowVisible=lambda hwnd: self.visible)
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


def test_with_the_figure_off_its_card_is_whole_in_the_corner(monkeypatch, tmp_path) -> None:
    pet = Pet(left=900)
    pet.storage, stood = tmp_path / "webview", pet._pet.native.box()
    monkeypatch.setattr(petoff.petchat, "of", lambda owner: SimpleNamespace(away=lambda fade: None))
    petoff.apply(pet, False)
    pet._bare = True
    form = pet._pet.native
    assert (form.Right, form.Bottom) == (AREA.Right, AREA.Bottom)
    # With no figure to lift, the window is still as high as the card.
    assert pet._pet_card(432, 330, 0) == ["left", 0]
    (card,) = pet.parts
    assert form.Right == AREA.Right and card[2] - SHADOW == form.Width - CARD_SIDE and card[1] > 0
    pet._pet_card(0, 0, 0)
    petoff.apply(pet, True)
    assert form.box() == stood


def test_turned_off_with_a_card_out_it_comes_back_where_it_stood(monkeypatch, tmp_path) -> None:
    pet = Pet(left=900, bottom=500)
    pet.storage, stood = tmp_path / "webview", pet._pet.native.box()
    monkeypatch.setattr(petoff.petchat, "of", lambda owner: SimpleNamespace(away=lambda fade: None))
    # The window's bottom went down for the card, which the page puts away a moment after.
    pet._pet_card(*FIND, LIFT)
    petoff.apply(pet, False)
    pet._pet_card(0, 0, 0)
    form = pet._pet.native
    assert (form.Right, form.Bottom) == (AREA.Right, AREA.Bottom)
    assert (form.Width, form.Height) == PET_SIZE
    petoff.apply(pet, True)
    assert form.box() == stood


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


def test_the_menu_is_in_the_apps_own_colours() -> None:
    sheet = (look.ASSETS / "tokens.css").read_text(encoding="utf-8")
    light, dark = sheet.split("@media (prefers-color-scheme: dark)")
    for theme, part in (("light", light), ("dark", dark)):
        values = {name: value.lower() for name, value in re.findall(r"--pa-n(\d+): (#\w{6});", part)}
        assert petmenu.MENU_COLORS[theme] == tuple(values[n] for n in ("0", "900", "100", "150", "200")), theme


def test_each_character_has_its_face_in_the_menu_and_ones_own_the_still_of_its_model(tmp_path) -> None:
    for key in look.BUILT_IN:
        for named in (key, f"character:{key}"):
            picture = look.face(tmp_path, named)
            with Image.open(io.BytesIO(petmenu.round_face(picture, picture.stat().st_mtime, 36))) as face:
                assert face.size == (36, 36) and face.mode == "RGBA"
                # A circle: see-through in the corners, drawn in the middle and to each side.
                alpha = face.getchannel("A")
                assert [alpha.getpixel(at) for at in ((0, 0), (35, 0), (0, 35), (35, 35))] == [0] * 4
                assert min(alpha.getpixel(at) for at in ((18, 18), (18, 1), (1, 18), (34, 18), (18, 34))) > 200
    # One's own without a model has none, and shows its initial.
    assert look.face(tmp_path, "character:custom") is None
    kept = vrm.folder(tmp_path) / "face.webp"
    kept.parent.mkdir(parents=True)
    Image.new("RGB", (320, 380), "teal").save(kept)
    assert look.face(tmp_path, "custom") == kept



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


def test_a_window_that_grows_for_a_page_as_it_comes_up_keeps_the_place_it_grew_to(monkeypatch) -> None:
    drawing = ModuleType("System.Drawing")
    drawing.Point = lambda left, top: (left, top)
    monkeypatch.setitem(sys.modules, "System.Drawing", drawing)
    pet, asked = Pet(), []

    class App:
        """The app window: `Location` moves it, and its page asks for room as soon as it draws."""
        _scale, Opacity = 1.0, 1.0
        Left, Top = 360, 110

        @property
        def Location(self) -> tuple[int, int]:
            return self.Left, self.Top

        @Location.setter
        def Location(self, at: tuple[int, int]) -> None:
            self.Left, self.Top = at

    app = App()

    def grow() -> None:
        asked.append(app.Location)
        app.Location = (192, 0)
    pet.maximized, pet._on_ui = False, lambda action: action()
    pet._window = SimpleNamespace(native=app, show=lambda: pet._once_risen(grow))
    pet._rise()
    assert asked == [(360, 110)] and app.Location == (192, 0) and app.Opacity == 1
    # At rest it is done at once.
    pet._once_risen(grow)
    assert len(asked) == 2
