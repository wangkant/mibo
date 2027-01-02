"""What a press does comes before what it shows (desk/pagehands.py, desk/pageacts.py, see/drawn.py): a link that only leads somewhere,
and a control that opens a part of the page, go by their names, as Playwright's actionability does; a sum drawn on them, something
over them and a place out of view still hold them back; a toolbar's letter and a citation's brackets are read as what they are; a
point on a surface the page draws is the reviewer's, held by its picture; moving such a surface about where nothing could go out is
looking. (2027-01-02: the real-use trials on public sites, runs 53080922249, 53081825186, 53081827899, 53082653230, 53083252568 and
53084012876.)"""
from __future__ import annotations

import sys

import pytest
from PIL import Image, ImageDraw

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands

from mibo.desk import pageacts, pagehands
from mibo.safety.review import Verdict
from mibo.see import drawn
from mibo.see.drawn import COVERED, OTHER, OUT, SAME, SIGN, UNREAD, Drawn
from mibo.system import access

URL = "https://en.wikipedia.org/wiki/Espresso"
REFUSE = Verdict("refuse", "not theirs", "review", complete=True)


def test_a_link_drawn_as_a_sign_nothing_reads_is_pressed_by_its_name(monkeypatch, tmp_path):
    """Wikipedia's magnifier at 1007 px: refused 6 of 6 (run 53081985151)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Search", value="https://en.wikipedia.org/wiki/Special:Search"),
                  drawn=lambda name: Drawn(UNREAD, ""), verdict=REFUSE)
    got = hands.step("click", "Search")
    assert got["status"] == "ok" and hands.pressed == ["Search"] and hands.reviews == []
    assert "pressed by the name the page gives it" in got["lines"][0]


@pytest.mark.parametrize("value, free", [(URL + "#cite_note-4", True), (URL + "#", False), (URL + "#!/buy", False), (URL + "#/cart", False)],
                         ids=["a place it names", "a script's", "a route", "another route"])
def test_a_link_to_a_place_on_the_same_page_is_free_and_a_scripts_is_read(monkeypatch, tmp_path, value, free):
    """Every citation took a review of its own (run 53084012876)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "[4]", value=value), verdict=REFUSE,
                  drawn=lambda name: Drawn(OTHER, "[4 1") if free else Drawn(SAME, name))
    got = hands.step("click", "[4]")
    assert (hands.reviews == []) is free and (got["status"] == "ok") is free
    assert hands.pressed == (["[4]"] if free else [])


def test_a_link_that_leads_somewhere_but_shows_a_sum_is_not_pressed(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Next page", value="https://en.wikipedia.org/wiki/Pay"),
                  drawn=lambda name: Drawn(OTHER, "Pay $279.00"))
    got = hands.step("click", "Next page")
    assert got["status"] == "refused" and hands.pressed == [] and "Pay $279.00" in got["lines"][0]


@pytest.mark.parametrize("opens", [{"expanded": 0}, {"aria_states": "haspopup=menu"}], ids=["a header that opens", "a menu button"])
def test_a_control_that_opens_is_read_with_what_it_shows_instead_of_refused(monkeypatch, tmp_path, opens):
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Plan Your Journey", **opens),
                  drawn=lambda name: Drawn(OTHER, "Departing from Station name or code"))
    assert hands.step("click", "Plan Your Journey")["status"] == "ok" and hands.pressed == ["Plan Your Journey"]
    assert any("Departing from" in fact for fact in hands.reviews[0]["facts"])
    shown = Hands(monkeypatch, tmp_path, URL, Element("button", "Details", **opens), drawn=lambda name: Drawn(OTHER, "Pay 279.00 EUR"))
    assert shown.step("click", "Details")["status"] == "refused" and shown.pressed == []


def test_a_button_of_no_known_effect_is_still_held_to_what_it_shows(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Bold"), drawn=lambda name: Drawn(UNREAD, ""))
    assert hands.step("click", "Bold")["status"] == "refused" and hands.pressed == []


def test_a_control_out_of_view_is_told_so_and_not_as_covered(monkeypatch, tmp_path):
    """Amazon's skip link was 'covered' by 'Desktop 1', and the model was told to close a box (run 53081047203)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("link", "Skip to main content", value=URL + "#main"), drawn=lambda name: Drawn(OUT, ""))
    got = hands.step("click", "Skip to main content")
    assert got["status"] == "failed" and hands.pressed == [] and "outside the part of the page in view" in got["lines"][0]
    assert "closed first" not in got["lines"][0]


def test_a_day_outside_the_months_shown_is_told_to_be_moved_to(monkeypatch, tmp_path):
    """Booking: March days behind 'Next month' were said to lie under a notice (run 53083252568)."""
    day = Element("checkbox", "Friday, March 12, 2027", rect=(700, 300, 40, 40))
    months = Element("group", "", Element("text", "December 2026", rect=(20, 240, 200, 20)), day, rect=(20, 200, 600, 300))
    hands = Hands(monkeypatch, tmp_path, URL, months, drawn=lambda name: Drawn(COVERED, "300M+ reviews from fellow travelers"))
    got = hands.step("click", "Friday, March 12, 2027")
    assert got["status"] == "failed" and hands.pressed == [] and "outside the part of its list or calendar that is shown" in got["lines"][0]


def _surface(monkeypatch, tmp_path, *more, **kw) -> Hands:
    grid = Element("group", "Add 100 (more rows at bottom) Back to the top", *more, rect=(0, 140, 1000, 1200))
    hands = Hands(monkeypatch, tmp_path, "https://dream-num.github.io/LuckysheetDemo/", grid, Element("button", "Bold", rect=(700, 100, 30, 30)),
                  drawn=lambda name: Drawn(OTHER, "Background Border Cell"), **kw)
    monkeypatch.setattr(hands.page.acts, "click", lambda x, y, double=False, right=False, place=None, hold=(): hands.did.append(("press", (place() if place else (x, y)))))
    monkeypatch.setattr(hands.page.acts, "drag", lambda points, hold=(): hands.did.append(("press", tuple(points()))))
    return hands


@pytest.mark.parametrize("how", [{}, {"double": True}, {"right": True}], ids=["a click", "a double click", "a right click"])
def test_a_point_on_a_surface_the_page_draws_is_the_reviewers_and_not_refused(monkeypatch, tmp_path, how):
    """Luckysheet's grid and draw.io's canvas: every point refused for the name of the box round it (run 53081827899)."""
    hands = _surface(monkeypatch, tmp_path)
    got = hands.page.steps([{"do": "click", "what": "a cell", "x": 300, "y": 400, **how}])
    assert got["status"] == "ok" and hands.pressed == [(300, 400)] and len(hands.reviews) == 1
    assert pagehands.ON_SURFACE in hands.reviews[0]["facts"] and "Back to the top" not in str(hands.reviews[0])


def test_a_point_whose_picture_is_another_by_the_time_it_is_pressed_is_not_pressed(monkeypatch, tmp_path):
    hands = _surface(monkeypatch, tmp_path)

    def review(action):
        ImageDraw.Draw(hands.picture).rectangle((0, 140, 1000, 1340), fill="black")
        return Verdict("go", "asked for", "review", complete=True)
    hands.page.desk.review = review
    got = hands.page.steps([{"do": "click", "what": "a cell", "x": 300, "y": 400}])
    assert got["status"] == "failed" and "something else lies at that point" in got["lines"][0] and hands.pressed == []


def test_a_point_is_pressed_when_the_words_the_surface_redraws_changed_during_its_review(monkeypatch, tmp_path):
    """draw.io and Luckysheet redraw their words as they are looked at: held to those, each point was '[changed]' (run 53294432404)."""
    count = Element("text", "Count: 0", rect=(20, 1300, 200, 20))
    hands = _surface(monkeypatch, tmp_path, count)

    def review(action):
        count.name = "Count: 1"
        return Verdict("go", "asked for", "review", complete=True)
    hands.page.desk.review = review
    got = hands.page.steps([{"do": "click", "what": "a cell", "x": 300, "y": 400}])
    assert got["status"] == "ok" and hands.pressed == [(300, 400)]


def test_a_named_control_at_a_point_is_still_held_to_what_it_shows(monkeypatch, tmp_path):
    hands = _surface(monkeypatch, tmp_path)
    assert hands.page.steps([{"do": "click", "what": "bold", "x": 715, "y": 115}])["status"] == "refused" and hands.pressed == []


def test_moving_a_drawn_surface_about_is_free_where_the_page_holds_nothing(monkeypatch, tmp_path):
    """Google Maps: eight reviews in a short session of zooms and pans (run 53081827899)."""
    hands = _surface(monkeypatch, tmp_path)
    assert hands.page.steps([{"do": "drag", "what": "pan", "x": 300, "y": 400, "to_x": 500, "to_y": 450}])["status"] == "ok"
    assert hands.pressed == [((300, 400), (500, 450))] and hands.reviews == []


@pytest.mark.parametrize("held", [Element("textbox", "Search", value="my street 12", rect=(20, 100, 300, 30)), Element("text", "Total 279.00 EUR", rect=(310, 420, 200, 20))],
                         ids=["a field that holds words", "a sum beside it"])
def test_a_drag_where_the_page_holds_something_is_read(monkeypatch, tmp_path, held):
    hands = _surface(monkeypatch, tmp_path, held, verdict=REFUSE)
    assert hands.page.steps([{"do": "drag", "what": "pan", "x": 300, "y": 400, "to_x": 500, "to_y": 450}])["status"] == "declined"
    assert hands.pressed == [] and len(hands.reviews) == 1


def test_a_drag_from_a_control_is_read(monkeypatch, tmp_path):
    hands = _surface(monkeypatch, tmp_path, verdict=REFUSE)
    assert hands.page.steps([{"do": "drag", "what": "move", "x": 715, "y": 115, "to_x": 500, "to_y": 450}])["status"] == "declined"


def test_the_browsers_own_back_and_forward_keys_are_free(monkeypatch, tmp_path):
    """Alt+ArrowRight took a review (run 53080922249)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Espresso"), verdict=REFUSE)
    for keys in ("Alt+ArrowRight", "Alt+ArrowLeft"):
        assert hands.step("key", keys=keys)["status"] == "ok"
    assert hands.reviews == [] and hands.pressed == ["Alt+ArrowRight", "Alt+ArrowLeft"]
    assert hands.step("key", keys="Alt+d")["status"] == "declined"


@pytest.mark.parametrize("name, words, found", [("[4]", "[41", SAME), ("[4]", "[4]", SAME), ("[4]", "4]", SAME), ("[12]", "[121", SAME),
                                                ("[4]", "[5]", OTHER), ("[4]", "[47]", OTHER), ("Next", "[41", OTHER)])
def test_a_citations_brackets_read_as_letters_are_its_brackets(name, words, found):
    """Chrome's '[4]' read as '[41' (run 53084012876)."""
    assert drawn.agree(name, words) == found


def _letter(text: str, wide: int, high: int) -> Image.Image:
    image = Image.new("RGB", (wide, high), "#f4f4f4")
    ImageDraw.Draw(image).rectangle((wide // 2 - 5, high // 2 - 7, wide // 2 + 5, high // 2 + 7), fill="#222")
    return image


@pytest.mark.parametrize("name, read, size, found", [
    ("Bold", "B", (28, 28), SIGN), ("Italic", "I", (28, 28), SIGN), ("Next", "o", (26, 26), SIGN), ("Text color", "Tc", (28, 28), SIGN),
    ("Cancel", "OK", (28, 28), OTHER), ("Bold", "$", (28, 28), SIGN)])
def test_a_letter_drawn_as_a_toolbars_sign_is_a_sign(monkeypatch, name, read, size, found):
    """TinyMCE's Bold shows 'B' and jQuery UI's Next an arrow read as 'o' (runs 53081827899, 53081825186)."""
    monkeypatch.setattr(drawn, "_engines", lambda: {"en-US": None})
    monkeypatch.setattr(drawn, "_read", lambda ink, image, called: iter([read]))
    assert drawn.compare(_letter(read, *size), name).found == found


def test_a_letter_in_a_wide_drawing_is_other_words(monkeypatch):
    monkeypatch.setattr(drawn, "_engines", lambda: {"en-US": None})
    monkeypatch.setattr(drawn, "_read", lambda ink, image, called: iter(["B"]))
    wide = Image.new("RGB", (300, 30), "#f4f4f4")
    for left in range(20, 280, 30):
        ImageDraw.Draw(wide).rectangle((left, 8, left + 10, 22), fill="#222")
    assert drawn.compare(wide, "Bold").found == OTHER


@pytest.fixture
def acts(monkeypatch, tmp_path):
    def make(*kids: Element) -> pageacts.Acts:
        hands = Hands(monkeypatch, tmp_path, URL, *kids)
        made = pageacts.Acts(hands.page.view)
        monkeypatch.setattr(pageacts.win32, "chromium_pages", lambda hwnd: [], raising=False)
        monkeypatch.setattr(made, "_closed_over", lambda x, y: None)
        return made
    return make


def test_the_buttons_a_player_draws_for_itself_lie_in_the_player_and_not_under_it(acts, monkeypatch):
    """MDN's <video controls>: 'something with no name lies over [6] button "play"' (run 53082653230)."""
    play = Element("button", "play", rect=(40, 560, 24, 24))
    player = Element("group", "", play, rect=(20, 200, 640, 400))
    made = acts(player)
    monkeypatch.setattr(access, "hit", lambda hwnd, x, y: [""])
    for there, over in (((20, 200, 640, 400), ""), ((0, 0, 1000, 800), "something with no name")):
        monkeypatch.setattr(access, "hit_box", lambda hwnd, x, y, there=there: there)
        assert made.covered(play.taken(player.taken(made.view.shell.doc))) == over


def test_a_link_that_runs_into_the_next_line_is_pressed_and_read_on_its_first(acts, monkeypatch):
    """Firefox's 'Axis powers' was read as the sentence it wraps in (run 53080922249)."""
    link = Element("link", "Axis powers", value="https://en.wikipedia.org/wiki/Axis_powers", rect=(20, 300, 800, 40))
    made = acts(Element("text", "between two coalitions: the Allies and the"), link)
    monkeypatch.setattr(access, "lines", lambda node: [(700, 300, 120, 20), (20, 320, 60, 20)])
    assert made.point(link) == (760, 310)
    monkeypatch.setattr(access, "lines", lambda node: [(20, 300, 300, 20), (20, 320, 260, 20)])
    made.lines.clear()
    assert made.point(link) == (420, 320), "the lines of a card's words begin at one place"


def test_a_control_wholly_out_of_view_is_out(acts):
    made = acts(Element("link", "Skip", value=URL + "#main", rect=(20, -200, 100, 20)), Element("link", "Top", value=URL + "#top", rect=(20, 100, 100, 20)))
    skip, top = (node for node in made.view.shell.doc.under() if node.role == "link")
    assert made.outside(skip) and not made.outside(top)
    assert made.clipped(Element("checkbox", "12", rect=(700, 300, 40, 40))) is None


def test_an_empty_control_over_other_controls_is_read_with_what_it_shows(monkeypatch, tmp_path):
    """National Rail's empty 'Plan Your Journey' lies over its journey form, and shows the form's words (run 53294459534)."""
    def page(shows):
        return Hands(monkeypatch, tmp_path, URL, Element("group", "", Element("button", "Swap from and to stations", rect=(400, 350, 40, 40)),
                                                         Element("button", "Plan Your Journey", rect=(100, 300, 600, 200))),
                     drawn=lambda name: Drawn(OTHER, shows) if name == "Plan Your Journey" else Drawn(SAME, name))
    hands = page("from Station name or code Going to Station name or code")
    assert hands.step("click", "Plan Your Journey")["status"] == "ok" and hands.pressed == ["Plan Your Journey"]
    assert any("Going to" in fact for fact in hands.reviews[0]["facts"])
    assert page("Pay $279.00").step("click", "Plan Your Journey")["status"] == "refused"
    lone = Hands(monkeypatch, tmp_path, URL, Element("button", "Next page", rect=(100, 300, 600, 200)), drawn=lambda name: Drawn(OTHER, "Confirm"))
    assert lone.step("click", "Next page")["status"] == "refused" and lone.pressed == []
