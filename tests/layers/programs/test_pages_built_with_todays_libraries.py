"""Pages as React and its component libraries build them, read and worked from outside (desk/page.py, desk/pageacts.py): a library
that listens at the page's root makes no control of the page; a card's words stand under it; what opens and closes is opened; a
list says it took a choice only once it shows it, and one the page draws itself takes the pointer; a field that offers what fits
says what it offers. (2026-12-25: 0.5.0 did 18 of 20 such tasks and the first build of the new way 11.)"""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands, form

from mibo.desk import pageacts
from mibo.system import access

URL = "https://feed.example.com/"
WHOLE = (0, 80, 1000, 4000)


def _words(*lines: str, verb: str = "") -> list[Element]:
    return [Element("text", line, action=verb) if verb else Element("text", line) for line in lines]


def _printed(hands) -> list[str]:
    return hands.look["state"].split("\n")[1:-1]


def test_a_library_that_listens_at_the_root_leaves_the_page_its_words_and_buttons(monkeypatch, tmp_path):
    posts = [Element("group", "", *_words(who, said, verb="click ancestor"), Element("button", "Reply"), action="click ancestor")
             for who, said in (("Ivo", "Skip the light ones."), ("Dana", "Does it hold up in side rain?"))]
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", *posts, action="click", rect=WHOLE))
    assert _printed(hands) == ["Ivo", "Skip the light ones.", '[1] button "Reply"', "Dana", "Does it hold up in side rain?", '[2] button "Reply"']


def test_a_card_that_opens_has_its_words_under_it_and_its_own_buttons(monkeypatch, tmp_path):
    said = "A long day on the ridge, with wind from the west and nobody else about."
    card = Element("group", "", *_words("Priya", said, verb="click ancestor"), Element("button", "Save"), action="click", rect=(20, 100, 400, 200))
    hands = Hands(monkeypatch, tmp_path, URL, card, Element("group", "", *_words("Blue mug", verb="click ancestor"), action="click", rect=(20, 400, 200, 60)))
    lines = _printed(hands)
    assert lines[0].startswith('[1] clickable "Priya A long day') and lines[1:4] == ["Priya", said, '[2] button "Save"']
    assert lines[4:] == ['[3] clickable "Blue mug"']


def test_a_row_and_an_entry_that_open_are_one_control_each(monkeypatch, tmp_path):
    row = Element("row", "", *(Element("custom", name, action="click ancestor", aria_role="cell") for name in ("G7512", "13:20", "553")), action="click")
    hands = Hands(monkeypatch, tmp_path, URL, Element("table", "", row), Element("list", "", *(
        Element("listitem", "", *_words(name, verb="click ancestor"), action="click ancestor") for name in ("Inbox", "Sent")), action="click"))
    assert _printed(hands) == ["| G7512 | 13:20 | 553 |", '[1] clickable "G7512 13:20 553"', '[2] clickable "Inbox"', '[3] clickable "Sent"']


def test_where_a_browser_tells_all_of_a_box_the_same_its_outermost_part_with_no_control_is_the_control(monkeypatch, tmp_path):
    """Firefox: every word in a page whose root listens answers a press."""
    cards = [Element("group", "", Element("group", "", *_words(name, stock, verb="Press"), action="Press"), action="Press", rect=(20, 100 + 200 * n, 300, 180))
             for n, (name, stock) in enumerate((("Ember 1.7", "In stock"), ("Fjord Steel", "Sold out")))]
    notice = Element("group", "", *_words("We use cookies.", verb="Press"), Element("button", "Reject all", *_words("Reject all", verb="Press"), action="Press"), action="Press")
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", *cards, notice, action="Press", rect=WHOLE))
    assert _printed(hands) == ['[1] clickable "Ember 1.7 In stock"', '[2] clickable "Fjord Steel Sold out"', "We use cookies.", '[3] button "Reject all"']


def test_words_drawn_in_a_nameless_field_are_its_own_before_what_stands_beside_it():
    from mibo.desk import shape
    assert shape.label((0, 0, 200, 32), [("To", (210, 8, 60, 16)), ("From", (8, 8, 60, 16))]) == '"From" in it'


def test_a_switch_is_told_as_one_and_one_with_no_name_is_read_and_pressed(monkeypatch, tmp_path):
    from mibo.see import drawn
    switch = Element("button", "", aria_role="switch", toggle=1)
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Notifications"), switch)
    assert '[1] switch checked' in hands.look["state"]
    acts = pageacts.Acts(hands.page.view)
    monkeypatch.setattr(acts, "covered", lambda node: "")
    monkeypatch.setattr(acts, "pictured", lambda: (None, (0, 0)))
    assert acts._drawn(switch, "button").found == drawn.SIGN
    hands.page.view.beside[1] = '"Notifications" beside it'
    monkeypatch.setattr(hands.page.acts, "drawn", lambda node, role, *looks: drawn.Drawn(drawn.SIGN))
    hands.page.steps([{"do": "click", "what": "turn it off", "ref": 1}])
    assert "Notifications" in hands.reviews[0]["page_says"] and any("no name" in fact for fact in hands.reviews[0]["facts"]) and len(hands.pressed) == 1


@pytest.fixture
def acts(monkeypatch, tmp_path):
    """The real acts on a page of plain elements: `done` is what was done to it, `front` whether its window is in front."""
    def make(*kids: Element):
        hands = Hands(monkeypatch, tmp_path, URL, *kids)
        made = pageacts.Acts(hands.page.view)
        made.done, made.front, made.doc = [], False, hands.doc
        monkeypatch.setattr(made, "quietly", lambda act, watch=0: act())

        def in_one_go(act, stays=False):
            made.front = True
            act()
            made.front = False
        monkeypatch.setattr(made, "in_one_go", in_one_go)
        monkeypatch.setattr(made, "shown", lambda node: node)
        monkeypatch.setattr(made, "focused", lambda node: made.done.append(("focus", node.name)))
        monkeypatch.setattr(made, "_keeps", lambda node: None)
        monkeypatch.setattr(access, "window", lambda hwnd, scope=0: hands.doc.taken(None))
        for name in ("OPENS_S", "TAKES_S", "SHOWS_S", "SLIDES_S"):
            monkeypatch.setattr(pageacts, name, 0.2)
        for name, does in {"top_windows": list, "scale_of": lambda hwnd: 1.0, "chord": lambda keys: made.done.append(("keys", tuple(keys))),
                           "type_text": lambda text: made.done.append(("typed", text)), "click_at": lambda *at: made.done.append(("click", at))}.items():
            monkeypatch.setattr(pageacts.win32, name, does)
        made.ident = lambda name: next(i for i, node in hands.page.view.nodes.items() if node.name == name)
        return made
    return make


@pytest.mark.parametrize("was", [0, 1])
def test_what_opens_and_closes_something_is_opened_or_closed(acts, monkeypatch, was):
    """Its older action answers and does nothing (Edge, Chrome and Firefox, 2026-12-25)."""
    more = Element("button", "More options", expanded=was)
    made = acts(more)
    monkeypatch.setattr(access, "unfold", lambda node, on=True: made.done.append(("open" if on else "close", node.name)))
    monkeypatch.setattr(access, "press", lambda node: made.done.append(("press", node.name)))
    made.press(more, "button")
    assert made.done == [("close" if was else "open", "More options")]


def _list(monkeypatch, made, box: Element, *entries: Element, takes=None, opens: bool = True) -> None:
    """`box` opens `entries` on the page; `takes(entry name, by the pointer)` whether a press on one counts; `opens`: the pointer
    opens it."""
    def unfold(node, on=True):
        box.said[access.EXPANDED] = int(on)
        made.doc.kids = [kid for kid in made.doc.kids if kid not in entries] + (list(entries) if on else [])
        for entry in entries:
            entry.parent = made.doc
    monkeypatch.setattr(access, "unfold", unfold)
    monkeypatch.setattr(made, "covered", lambda node: "")

    def quiet(node):
        made.done.append(("chosen", node.name))
        if takes(node.name, False):
            box.value = node.name
    monkeypatch.setattr(access, "choose", quiet)
    monkeypatch.setattr(access, "press", quiet)

    def click(x, y):
        if opens and box.rect[1] <= y < box.rect[1] + box.rect[3]:
            unfold(box, not box.said.get(access.EXPANDED))
            return
        entry = next((e for e in entries if e.rect[0] <= x < e.rect[0] + e.rect[2] and e.rect[1] <= y < e.rect[1] + e.rect[3]), None)
        if entry is None:
            return
        made.done.append(("click", entry.name))
        if takes(entry.name, True):
            box.value = entry.name
    monkeypatch.setattr(pageacts.win32, "click_at", click)


def _entries(*names: str) -> list[Element]:
    return [Element("listitem", name, aria_role="option", rect=(20, 300 + 30 * n, 200, 28)) for n, name in enumerate(names)]


def test_a_choice_the_list_does_not_show_is_made_by_the_pointer(acts, monkeypatch):
    box = Element("combobox", "Service", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Book"))
    _list(monkeypatch, made, box, *_entries("Check-up", "Cleaning"), takes=lambda name, pointed: pointed)
    assert made.choose(made.ident("Service"), box, ["Cleaning"]) == "Cleaning"
    assert made.done == [("chosen", "Cleaning"), ("click", "Cleaning")]


@pytest.mark.parametrize("stood", [0, 1])
@pytest.mark.parametrize("says", ["", "Copied"])
def test_a_list_that_only_closed_is_tried_with_the_pointer_and_one_whose_page_answered_is_not_pressed_again(acts, monkeypatch, says, stood):
    """Material UI closes its list at a quiet press and takes nothing (2026-12-25)."""
    box = Element("combobox", "File", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Book"))

    def takes(name, pointed):
        if not pointed:
            access.unfold(box, False)
            made.doc.kids += [Element("text", says)] if says else []
        return pointed
    _list(monkeypatch, made, box, *_entries("Rename", "Duplicate"), takes=takes)
    if stood:
        access.unfold(box)
    if says and not stood:
        with pytest.raises(pageacts.uia.Refused, match="was pressed once"):
            made.choose(made.ident("File"), box, ["Duplicate"])
        assert made.done == [("chosen", "Duplicate")]
    else:
        assert made.choose(made.ident("File"), box, ["Duplicate"]) == "Duplicate" and made.done == [("chosen", "Duplicate"), ("click", "Duplicate")]


def test_a_choice_that_does_not_take_is_never_said_to_be_made(acts, monkeypatch):
    box = Element("combobox", "Service", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Book"))
    _list(monkeypatch, made, box, *_entries("Check-up", "Cleaning"), takes=lambda name, pointed: False)
    with pytest.raises(pageacts.uia.Refused, match="does not show"):
        made.choose(made.ident("Service"), box, ["Cleaning"])


def test_the_entries_a_page_draws_beside_a_list_for_readers_are_pressed(acts, monkeypatch):
    """Ant Design keeps a list of no size for screen readers and draws another."""
    box = Element("combobox", "Service", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Book"))
    ghosts = [Element("listitem", "Cleaning", aria_role="option", rect=(0, 0, 0, 0))]
    _list(monkeypatch, made, box, *ghosts, Element("text", "Cleaning", rect=(20, 330, 120, 20)), takes=lambda name, pointed: pointed)
    assert made.choose(made.ident("Service"), box, ["Cleaning"]) == "Cleaning" and made.done[-1] == ("click", "Cleaning")


def test_a_small_size_is_not_taken_for_a_larger_one_that_holds_its_letter(acts, monkeypatch):
    box = Element("combobox", "Size", value="XL", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box)
    assert not made._stands(box, Element("listitem", "L"), False, {}) and made._stands(box, Element("listitem", "XL"), False, {})


@pytest.mark.parametrize(("open_", "chosen", "taken"), [(1, 0, False), (1, 1, True), (0, 0, True)])
def test_the_words_written_to_find_an_entry_are_not_its_choice_while_the_list_is_open(acts, monkeypatch, open_, chosen, taken):
    """Firefox answers a press on an entry and does nothing: the field held "Travel" as it was written, and no topic was added."""
    box, entry = Element("combobox", "Topics", value="Travel", expanded=open_), Element("listitem", "Travel", selected=0)
    made = acts(box, entry)
    before = entry.taken(None)
    entry.said = {access.SELECTED: chosen}
    assert made._stands(box, before, True, {}) is taken


def test_a_topic_that_pushes_the_box_aside_is_seen_as_chosen(acts, monkeypatch):
    """Ant Design draws what was chosen as a word before a field a few pixels wide, and leaves the list open."""
    box, entry = Element("combobox", "Topics", expanded=1, rect=(300, 200, 5, 24)), Element("text", "Travel", rect=(180, 240, 28, 20))
    made = acts(box, entry)
    there = made._on_its_row(box, entry)
    assert there == {} and not made._stands(box, entry, False, there)
    chosen = Element("text", "Travel", rect=(180, 202, 28, 20))
    chosen.parent = made.doc
    made.doc.kids.append(chosen)
    assert made._stands(box, entry, False, there)


def test_what_was_written_in_a_field_is_no_entry_of_its_list(acts, monkeypatch):
    """Firefox tells the letters in a field as words of the page: they were pressed in place of the entry."""
    entry = Element("listitem", "", Element("text", "Travel", rect=(20, 240, 60, 20)), aria_role="none", rect=(20, 236, 200, 28))
    box = Element("combobox", "Topics", Element("text", "Travel", rect=(24, 204, 60, 16)), value="Travel", expanded=1, rect=(20, 200, 200, 24))
    ghost = Element("listitem", "Travel", aria_role="option", rect=(0, 0, 0, 0))
    entry.role = "group"
    made = acts(box, ghost, entry)
    assert [one.rect for one in made._entries(made.ident("Topics"), None)] == [(20, 240, 60, 20)]


@pytest.mark.parametrize(("gecko", "done"), [(True, "click"), (False, "press")])
def test_an_entry_of_a_menu_a_page_made_takes_the_pointer_in_firefox(acts, monkeypatch, gecko, done):
    entry = Element("menuitem", "Travel", rect=(20, 300, 200, 28))
    made = acts(entry)
    made.gecko = gecko
    monkeypatch.setattr(access, "press", lambda node: made.done.append(("press", node.name)))
    made.press(entry, "menuitem")
    assert [one[0] for one in made.done] == [done]


@pytest.mark.parametrize("takes", [True, False])
def test_a_number_field_that_answers_and_keeps_its_number_is_written_in(acts, monkeypatch, takes):
    """Firefox answers that a number a page's own field counts with was set, and leaves it."""
    count = Element("spinbutton", "Count", value="1", range_max=99, native=False)
    made = acts(count)
    monkeypatch.setattr(access, "slide", lambda node, number: setattr(count, "value", f"{number:g}") if takes else None)
    monkeypatch.setattr(pageacts.win32, "type_text", lambda text: (made.done.append(("typed", text)), setattr(count, "value", text)))
    made.gecko = False
    assert made.write(made.ident("Count"), count, "2", False) == "2"
    assert (("typed", "2") in made.done) is not takes


def test_a_field_that_offers_what_fits_is_written_in_and_its_entry_pressed_in_one_go(acts, monkeypatch):
    box = Element("combobox", "From", expanded=0, text_edit=1, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Search"))
    entry = _entries("Oslo (OSL)")
    _list(monkeypatch, made, box, *entry, takes=lambda name, pointed: pointed, opens=False)
    offers = access.unfold

    def typed(text):
        made.done.append(("typed", text))
        offers(box)
    monkeypatch.setattr(access, "unfold", lambda node, on=True: None if on else offers(node, False))
    monkeypatch.setattr(pageacts.win32, "type_text", typed)
    assert made.choose(made.ident("From"), box, ["Oslo (OSL)"], "Oslo") == "Oslo (OSL)"
    assert [one for one in made.done if one[0] != "keys"] == [("focus", "From"), ("typed", "Oslo"), ("click", "Oslo (OSL)")]


def test_what_a_field_offers_is_told_with_what_was_written(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("combobox", "From", text_edit=1), Element("button", "Search"))
    monkeypatch.setattr(hands.page.acts, "offered", lambda ident: ["Oslo (OSL)", "Osaka (KIX)"])
    line = hands.step("type", "From", text="Os")["lines"][0]
    assert "it offers: Oslo (OSL) | Osaka (KIX)" in line and "select_option" in line


def test_a_press_on_an_entry_of_an_open_list_is_a_choice_in_it(monkeypatch, tmp_path):
    box = Element("combobox", "From", value="Oslo", expanded=1)
    hands = Hands(monkeypatch, tmp_path, URL, form(box, Element("button", "Search")), Element("listitem", "Oslo (OSL)", selectable=1, aria_role="option"))
    chose = []
    monkeypatch.setattr(hands.page.acts, "choose", lambda ident, node, values, written, once: chose.append((node.name, values)) or values[0])
    assert hands.step("click", "Oslo (OSL)")["status"] == "ok" and chose == [("From", ["Oslo (OSL)"])] and hands.reviews == []


def test_a_field_whose_list_has_an_entry_marked_still_takes_the_keys(monkeypatch):
    field, asked = SimpleNamespace(name="Topics", secret=False), []
    monkeypatch.setattr(access, "now", lambda node, prop: 1 if prop == access.EXPANDED else False)
    monkeypatch.setattr(access, "focused_role", lambda: "listitem")
    monkeypatch.setattr(access, "focus", lambda node: asked.append(1))
    pageacts.Acts.focused(SimpleNamespace(_has_keys=pageacts.Acts._has_keys), field)
    assert asked == []


def test_a_list_shows_what_it_holds_and_is_pressed_under_its_name(monkeypatch, tmp_path):
    from mibo.see.drawn import OTHER, Drawn
    hands = Hands(monkeypatch, tmp_path, URL, Element("combobox", "Service", expanded=1), Element("button", "Book"), drawn=lambda name: Drawn(OTHER, "Choose one"))
    assert hands.step("click", "Service")["status"] == "ok" and hands.pressed == ["Service"]
    assert any("Choose one" in fact for fact in hands.reviews[0]["facts"])

@pytest.mark.parametrize("held", ["1", ""])
def test_a_number_is_typed_into_a_field_of_firefoxs(acts, monkeypatch, held):
    """Written, the field showed 40 and its page's script kept 28, and the step said it was done (2026-12-25)."""
    count = Element("spinbutton", "Count", value=held, range_max=99)
    made = acts(count)
    made.gecko, sent = True, []
    monkeypatch.setattr(access, "slide", lambda node, number: sent.append("set"))
    monkeypatch.setattr(access, "write", lambda node, text: sent.append("set"))
    monkeypatch.setattr(made, "post_key", lambda vk: sent.append(vk))
    monkeypatch.setattr(made, "post", lambda text: (sent.append(text), setattr(count, "value", text)))
    assert made.write(made.ident("Count"), count, "40", False) == "40"
    assert sent == ([pageacts.win32.VK["End"], pageacts.win32.VK["Backspace"]] if held else []) + ["40"]


def test_an_arrow_sent_to_firefox_is_the_one_of_the_grey_block(acts, monkeypatch):
    """By where it stands on the keyboard a page took it for the number pad's six."""
    made, sent = acts(Element("text", "x")), []
    monkeypatch.setattr(pageacts, "user32", SimpleNamespace(MapVirtualKeyW=lambda vk, kind: 0x4D, PostMessageW=lambda hwnd, message, vk, state: sent.append((vk, bool(state & 1 << 24)))))
    made.post_key(pageacts.win32.VK["ArrowRight"])
    made.post_key(ord("7"))
    assert sent == [(0x27, True)] * 2 + [(ord("7"), False)] * 2


def test_a_key_posted_to_firefox_is_let_go_only_once_its_letter_was_made(acts, monkeypatch):
    """Posted together Enter came to the page as two and sent its form twice (2026-12-25)."""
    made, came = acts(Element("text", "x")), []
    monkeypatch.setattr(pageacts, "user32", SimpleNamespace(MapVirtualKeyW=lambda vk, kind: 0, PostMessageW=lambda hwnd, message, vk, state: came.append(message)))
    monkeypatch.setattr(pageacts.time, "sleep", lambda seconds: came.append("rests") if seconds else None)
    made.post_key(pageacts.win32.VK["Enter"])
    assert came[:3] == [pageacts.WM_KEYDOWN, "rests", pageacts.WM_KEYUP]


def test_a_menu_of_the_pages_own_takes_the_pointer_in_firefox_and_no_second_press(acts, monkeypatch):
    menu, more = Element("button", "Density", expanded=0, aria_states="haspopup=menu;expanded=false"), Element("button", "Details", expanded=0)
    made = acts(menu, more)
    made.gecko = True
    monkeypatch.setattr(access, "unfold", lambda node, on=True: made.done.append(("open", node.name)))
    made.press(menu, "button")
    made.press(more, "button")
    assert [one[0] for one in made.done] == ["click", "open"]


def _hides(monkeypatch, box: Element) -> None:
    """The list is gone from what the page tells for as long as it is open, as all is behind a modal one."""
    real = access.now

    class Gone(Exception):
        hresult = -2147220991

    def now(node, prop):
        if box.said.get(access.EXPANDED):
            raise Gone("An event was unable to invoke any of the subscribers")
        return real(node, prop)
    monkeypatch.setattr(access, "now", lambda node, prop: now(node, prop) if node.real is box else real(node, prop))


def test_a_list_that_hides_itself_behind_what_it_opened_is_open_and_shows_what_was_chosen(acts, monkeypatch):
    box = Element("combobox", "Priority", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Create"))
    _list(monkeypatch, made, box, *_entries("Low", "High"), takes=lambda name, pointed: True)
    _hides(monkeypatch, box)
    take = access.choose

    def chosen(node):
        take(node)
        box.said[access.EXPANDED] = 0
    monkeypatch.setattr(access, "choose", chosen)
    assert made.choose(made.ident("Priority"), box, ["High"]) == "High" and made.done == [("chosen", "High")]


def test_a_number_of_the_systems_is_never_told_to_the_model():
    from mibo.system import uia

    class Failed(Exception):
        hresult = -2147220995
    assert "2147220995" not in uia.reason(Failed(-2147220995, "The object is not connected"))


@pytest.mark.parametrize("answers", [True, False])
def test_an_entry_the_page_answered_is_not_pressed_a_second_time(acts, monkeypatch, answers):
    """(2026-12-25: an account was deleted twice, as the list did not show the word.)"""
    box = Element("combobox", "More", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Help"))

    def takes(name, pointed):
        if answers:
            said = Element("text", "The account is gone", rect=(20, 700, 200, 20))
            said.parent = made.doc
            made.doc.kids.append(said)
        return False
    _list(monkeypatch, made, box, *_entries("Export", "Delete"), takes=takes)
    with pytest.raises(pageacts.uia.Refused, match="does not show"):
        made.choose(made.ident("More"), box, ["Delete"])
    assert len([one for one in made.done if one[1] == "Delete"]) == (1 if answers else 2)


def test_a_choice_that_costs_goes_by_the_pointer_and_once(acts, monkeypatch):
    box = Element("combobox", "Plan", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Help"))
    _list(monkeypatch, made, box, *_entries("Free", "Plus"), takes=lambda name, pointed: False)
    with pytest.raises(pageacts.uia.Refused):
        made.choose(made.ident("Plan"), box, ["Plus"], "", True)
    assert made.done == [("click", "Plus")]


@pytest.mark.parametrize("ends", ["goes back", "is gone"])
@pytest.mark.parametrize("native", [True, False], ids=["html's own", "drawn"])
def test_a_list_whose_entry_acts_and_is_not_kept_is_pressed_once_and_that_is_said(acts, monkeypatch, native, ends):
    """"With this bill: Send a reminder" sent two reminders on one review, and the step said it had failed (2026-12-26)."""
    box = Element("combobox", "With this bill", value="Choose", expanded=0, rect=(20, 200, 200, 32), aria_states="haspopup=menu" if native else "haspopup=listbox")
    made = acts(box, Element("button", "Help"))

    def takes(name, pointed):
        access.unfold(box, False)
        if ends == "is gone" and not pointed:
            raise RuntimeError("the element is not there any more")
        return False
    _list(monkeypatch, made, box, *_entries("Send a reminder", "Print"), takes=takes)
    assert made.choose(made.ident("With this bill"), box, ["Send a reminder"], "", True) == ""
    assert made.done == [("chosen" if native else "click", "Send a reminder")]


def test_an_entry_that_does_not_lie_where_it_is_told_to_is_pressed_in_its_own_way(acts, monkeypatch):
    """Firefox told an entry of Material UI at the top of the page, where the pointer pressed "Flights" (2026-12-26)."""
    box = Element("combobox", "From", expanded=0, rect=(20, 200, 200, 32))
    made = acts(box, Element("button", "Search"))
    _list(monkeypatch, made, box, *_entries("Oslo (OSL)"), takes=lambda name, pointed: True)
    made.gecko = True
    monkeypatch.setattr(made, "says", lambda line, box: False)
    assert made.choose(made.ident("From"), box, ["Oslo (OSL)"], "", True) == "Oslo (OSL)" and made.done == [("chosen", "Oslo (OSL)")]


def test_a_choice_the_list_does_not_show_is_no_failure_that_asks_for_another(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, Element("combobox", "With this bill", expanded=0), Element("button", "Help"))
    monkeypatch.setattr(hands.page.acts, "choose", lambda *what: "")
    got = hands.step("select_option", "With this bill", values=["Send a reminder"])
    assert got["status"] == "ok" and "pressed once" in got["lines"][0] and "Send a reminder" in got["lines"][0]


@pytest.mark.parametrize("waited", [True, False])
def test_what_an_act_stands_on_is_asked_again_only_where_the_person_was_waited_for(monkeypatch, tmp_path, waited):
    hands, done = Hands(monkeypatch, tmp_path, URL, Element("button", "Go")), []
    made = pageacts.Acts(hands.page.view)
    rests = iter([waited, False, False])

    def gone():
        raise pageacts.uia.Refused("[changed]")
    made.holds = gone
    monkeypatch.setattr(made, "_still", lambda: next(rests))
    monkeypatch.setattr(pageacts, "Held", lambda *how, **more: SimpleNamespace(__enter__=lambda: None, __exit__=lambda *why: None))
    for name, does in {"top_windows": list, "pointer": lambda: (0, 0), "put_pointer": lambda *at: None}.items():
        monkeypatch.setattr(pageacts.win32, name, does)
    if waited:
        with pytest.raises(pageacts.uia.Refused, match="changed"):
            made._in_one_go(lambda: done.append(1), False)
    else:
        made._in_one_go(lambda: done.append(1), False)
    assert done == ([] if waited else [1])


@pytest.mark.parametrize("names, over", [(["New issue", "My projects"], ""), (["Accept all", "New issue"], "Accept all"), (["My projects"], "")],
                         ids=["the dialog it stands in", "a button over it", "the page alone"])
def test_what_a_control_stands_in_does_not_lie_over_it(acts, monkeypatch, names, over):
    button = Element("button", "Pick a date", rect=(100, 200, 200, 32))
    made = acts(Element("group", "New issue", button))
    made.view.title, made.gecko = "My projects", True
    monkeypatch.setattr(pageacts.win32, "chromium_pages", lambda hwnd: [], raising=False)
    monkeypatch.setattr(access, "hit", lambda hwnd, x, y: list(names))
    assert made.covered(button.taken(button.parent)) == over


def test_a_label_written_in_pieces_is_found_and_not_one_of_another_row(acts):
    """React writes "{name} emails" as two texts side by side."""
    pieces = [Element("text", "Marketing", rect=(20, 300, 80, 20)), Element("text", " emails", rect=(102, 300, 50, 20)), Element("text", "Offers", rect=(20, 324, 60, 16))]
    switch = Element("button", "Marketing emails", aria_role="switch", toggle=1, rect=(860, 300, 40, 22))
    made = acts(*pieces, Element("text", "Marketing emails", rect=(20, 600, 130, 20)), switch)
    assert made._label(switch) == (20, 300, 132, 20)


def test_a_switch_whose_words_cannot_be_read_goes_to_the_reviewer_who_is_told_so(monkeypatch, tmp_path):
    from mibo.see.drawn import UNREAD, Drawn
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Marketing emails", aria_role="switch", toggle=1), drawn=lambda name: Drawn(UNREAD, ""))
    assert hands.step("click", "Marketing emails")["status"] == "ok" and any("could not be read" in fact for fact in hands.reviews[0]["facts"])


@pytest.fixture
def menu(monkeypatch, tmp_path):
    """A button whose menu shows for as long as the pointer is on it; a press on it does nothing."""
    from mibo.system import win32
    more, entries = Element("button", "More", rect=(400, 200, 60, 24)), [Element("menuitem", name, rect=(400, 230 + 30 * n, 120, 28)) for n, name in enumerate(("Rename", "Move to"))]
    hands = Hands(monkeypatch, tmp_path, URL, Element("text", "Offer.xlsx", rect=(20, 200, 200, 24)), more)
    hands.more, hands.idle, hands.over, acts = more, 60.0, [], hands.page.acts

    def shows(on: bool) -> None:
        hands.doc.kids = [kid for kid in hands.doc.kids if kid not in entries] + (entries if on else [])
        for entry in entries:
            entry.parent = hands.doc

    def hover(x, y):
        hands.over.append((x, y))
        acts.stood = ("held", (0, 0))
        shows(more.rect[0] <= x < more.rect[0] + more.rect[2] and more.rect[1] <= y < more.rect[1] + more.rect[3])

    def let_go():
        acts.stood = None
        shows(False)
    monkeypatch.setattr(acts, "hover", hover)
    monkeypatch.setattr(acts, "let_go", let_go)
    monkeypatch.setattr(win32, "idle_s", lambda: hands.idle)
    monkeypatch.setattr(win32, "composes", lambda: False)
    return hands


@pytest.mark.parametrize("first", ["hover", "click"])
@pytest.mark.parametrize("by", ["its words", "its ref"])
def test_an_entry_that_shows_only_under_the_pointer_is_pressed_in_a_later_call(menu, first, by):
    told = menu.step(first, "More")["lines"][0]
    assert 'menuitem "Move to"' in told and "goes back there first" in told
    assert menu.page.acts.stood is None and "Move to" not in menu.page.look({"most": 6000})["state"]
    ref = int(told.partition('] menuitem "Move to"')[0].rpartition("[")[2])
    got = menu.page.steps([{"do": "click", "what": "move it", **({"ref": ref} if by == "its ref" else {"text": "Move to"})}])
    assert got["status"] == "ok" and menu.pressed[-1] == "Move to" and set(menu.over) == {(430, 212)}


def test_an_entry_within_a_box_of_the_same_words_is_pressed_in_a_later_call(menu, monkeypatch):
    """A list entry that takes a press around its link: two went by the words and neither was pressed (2026-12-25)."""
    comes = menu.page.acts.hover

    def hover(x, y):
        comes(x, y)
        for kid in [kid for kid in menu.doc.kids if kid.name == "Move to"]:
            link = Element("link", "Move to", rect=kid.rect, value="https://sheets.example.com/move")
            kid.role, kid.kids, link.parent, kid.said[access.ACTION] = "listitem", [link], kid, "click"
    monkeypatch.setattr(menu.page.acts, "hover", hover)
    menu.step("hover", "More")
    assert menu.page.steps([{"do": "click", "what": "move it", "text": "Move to"}])["status"] == "ok" and menu.pressed[-1] == "Move to"


def test_their_keys_are_theirs_while_a_press_under_the_pointer_is_reviewed(menu):
    menu.step("hover", "More")
    stood = []

    def review(action):
        stood.append(menu.page.acts.stood)
        return menu.verdict
    menu.page.desk.review = review
    assert menu.step("click", text="Move to")["status"] == "ok" and stood == [None]


def test_the_pointer_is_not_taken_from_somebody_who_uses_it_to_try_a_menu(menu):
    menu.idle = 0.1
    assert "nothing on the page changed yet" in menu.step("click", "More")["lines"][0] and menu.over == []


def test_two_numbers_with_a_highest_value_leave_the_page_its_lines(monkeypatch, tmp_path):
    """Rooms and guests under one listener were a date, and the page one line: "date" (2026-12-26)."""
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", Element("text", "Find a room", level=2, aria_role="heading"), *(
        Element("spinbutton", name, value="1", range_max=most, range_value=1) for name, most in (("Rooms", 9), ("Guests", 12))),
        Element("button", "Show prices"), action="click", rect=WHOLE))
    assert _printed(hands) == ["## Find a room", '[1] spinbutton "Rooms" = "1"', '[2] spinbutton "Guests" = "1"', '[3] button "Show prices"']


def test_words_that_repeat_in_a_table_or_a_card_are_all_told(monkeypatch, tmp_path):
    """Who has the second floor on Wednesday was read as the third (2026-12-26)."""
    rows = [Element("row", "", *(Element("custom", "", *_words(cell, verb="ancestor"), aria_role="cell") for cell in row))
            for row in (("Tue", "Lin", "2nd"), ("Wed", "Ma", "3rd"), ("Wed", "Wu", "2nd"))]
    bill = Element("group", "", *_words("Goods", "12.00", "Delivery", "12.00", "Total", "24.00", verb="ancestor"), action="click", rect=(20, 600, 300, 90))
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", Element("table", "", *rows), action="click", rect=(20, 100, 300, 200)), bill)
    lines = _printed(hands)
    assert lines[1:4] == ["| Tue | Lin | 2nd |", "| Wed | Ma | 3rd |", "| Wed | Wu | 2nd |"]
    assert lines[4] == '[2] clickable "Goods 12.00 Delivery 12.00 Total 24.00"'


def _drawn_list(role: str, *names: str) -> Element:
    """A list whose box listens, and whose entries tell of nothing."""
    entries = [Element("listitem" if role == "list" else "group", "", *_words(name, verb="Press"), action="Press", rect=(20, 300 + 34 * n, 200, 34))
               for n, name in enumerate(names)]
    for n, entry in enumerate(entries):
        entry.kids[0].rect = (30, 306 + 34 * n, 60, 20)
    return Element("group", "", Element(role, "", *entries, action="Press"), action="Press", rect=(20, 300, 200, 34 * len(names)))


def test_the_entries_of_a_list_whose_box_listens_are_controls(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, *_words("Kind of leave"), _drawn_list("list", "Casual", "Sick", "Annual"))
    assert [line.split(" ", 1)[1] for line in _printed(hands)[-3:]] == ['clickable "Casual"', 'clickable "Sick"', 'clickable "Annual"']


def test_words_that_are_one_entry_of_a_box_are_pressed_where_they_stand(monkeypatch, tmp_path):
    """The box itself takes the first entry: the wrong kind of leave, and the step said ok (2026-12-26)."""
    hands = Hands(monkeypatch, tmp_path, URL, *_words("Kind of leave"), _drawn_list("group", "Casual", "Sick", "Annual"))
    monkeypatch.setattr(hands.page.acts, "click", lambda x, y, **how: hands.did.append(("press", (x, y))))
    assert hands.step("click", text="Annual")["status"] == "ok" and hands.pressed == [(60, 384)]


def test_words_that_stand_in_two_places_are_no_place(monkeypatch, tmp_path):
    hands = Hands(monkeypatch, tmp_path, URL, *_words("11", "January", "11"))
    done = hands.step("click", text="11")
    assert done["status"] == "failed" and "in 2 places" in done["lines"][0] and hands.pressed == []


def test_each_day_of_a_calendar_has_a_ref_and_a_plain_table_has_none(monkeypatch, tmp_path):
    def rows(*weeks) -> list[Element]:
        return [Element("row", "", *(Element("row", str(cell), aria_role="gridcell") for cell in week)) for week in weeks]
    days = Element("table", "", *rows(*([*range(first, first + 7)] for first in (1, 8, 15, 22))))
    hands = Hands(monkeypatch, tmp_path, URL, days, Element("table", "", *rows((3, 4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 5, 6, 7))))
    lines = _printed(hands)
    assert sum("clickable" in line for line in lines) == 28 and lines[1] == '[1] clickable "1"' and lines[-1] == "| 1 | 2 | 3 | 4 | 5 | 6 | 7 |"


@pytest.mark.parametrize("role", ["textbox", "combobox"])
@pytest.mark.parametrize("sees", [True, False], ids=["the model reads the cut-out", "read here"])
def test_a_field_that_shows_its_hint_or_what_it_holds_goes_to_the_reviewer_with_both(monkeypatch, tmp_path, role, sees):
    from mibo.see.drawn import OTHER, UNREAD, Drawn
    shows = "Choose a slot"
    hands = Hands(monkeypatch, tmp_path, URL, Element(role, "Slot", readonly=True), Element("button", "Book"),
                  drawn=lambda called: Drawn(UNREAD) if sees else Drawn(OTHER, shows))
    hands.page.desk.read_drawn = lambda image: shows if sees else ""
    assert hands.step("click", "Slot")["status"] == "ok" and shows in str(hands.reviews[0])
    assert hands.step("click", "Book")["status"] == "refused", "a button that shows other words"


def test_small_letters_of_a_square_script_misread_are_the_reviewers_to_judge(monkeypatch, tmp_path):
    from mibo.see.drawn import OTHER, Drawn
    shown = {"\u4e0b\u67b6": "\u535c\u67b6", "\u786e\u5b9a": "\u4ed8\u6b3e 48"}
    hands = Hands(monkeypatch, tmp_path, URL, *(Element("button", name) for name in shown), drawn=lambda called: Drawn(OTHER, shown[called]))
    first, second = shown
    assert hands.step("click", first)["status"] == "ok" and shown[first] in str(hands.reviews[0])
    assert hands.step("click", second)["status"] == "refused"


def test_what_lies_in_a_nameless_box_is_the_box_itself(acts, monkeypatch):
    """A hint that lets presses through: the window finds the box under it."""
    words = Element("text", "Choose a shift", rect=(30, 206, 90, 20))
    box = Element("group", "", words, action="click", rect=(20, 200, 200, 32))
    made = acts(box)
    monkeypatch.setattr(pageacts.win32, "chromium_pages", lambda hwnd: [], raising=False)
    monkeypatch.setattr(access, "hit", lambda hwnd, x, y: ["", ""])
    for there, over in (((20, 200, 200, 32), ""), ((24, 204, 100, 24), ""), ((0, 0, 1000, 800), "something with no name")):
        monkeypatch.setattr(access, "hit_box", lambda hwnd, x, y, there=there: there)
        assert made.covered(box.taken(box.parent)) == over


def test_an_entry_lies_in_its_list_and_not_under_it(acts, monkeypatch):
    entry = Element("listitem", "Kitchen", rect=(20, 200, 90, 18))
    made = acts(Element("list", "", entry, rect=(20, 200, 92, 72)))
    monkeypatch.setattr(pageacts.win32, "chromium_pages", lambda hwnd: [], raising=False)
    monkeypatch.setattr(access, "hit", lambda hwnd, x, y: [""])
    monkeypatch.setattr(access, "hit_box", lambda hwnd, x, y: (20, 200, 92, 72))
    assert made.covered(entry.taken(made.doc.kids[0])) == ""


@pytest.mark.parametrize("title, closed", [("Translate page from Chinese?", [90]), ("", [])], ids=["its offer to translate", "a list it opened"])
def test_a_box_of_the_browsers_over_what_is_pressed_is_closed_first(acts, monkeypatch, title, closed):
    """Edge's offer to translate took the presses under it, and the step said ok (2026-12-26)."""
    button = Element("button", "Choose", rect=(400, 200, 200, 32))
    made, shut = acts(button), []
    for name, does in {"chromium_pages": lambda hwnd: [], "top_windows": lambda: [one for one in (90, 91, 92) if one not in shut], "shown": lambda hwnd: True,
                       "owner_of": lambda hwnd: 7 if hwnd != 92 else 0, "title_of": lambda hwnd: title, "close": shut.append,
                       "rect": lambda hwnd: (0, 600, 90, 900) if hwnd == 91 else (380, 90, 700, 290)}.items():
        monkeypatch.setattr(pageacts.win32, name, does, raising=False)
    monkeypatch.setattr(access, "hit", lambda hwnd, x, y: ["Choose"])
    assert made.covered(button.taken(button.parent)) == "" and shut == closed


def test_a_field_has_the_pages_focus_as_it_is_written_in(acts, monkeypatch):
    """React Aria takes a number as its field is left: 3 days stood there and 1 was sent (2026-12-26)."""
    days = Element("textbox", "Days", value="1", native=False)
    made = acts(days)
    made.gecko = False
    monkeypatch.setattr(access, "focus", lambda node: made.done.append("focus"))
    monkeypatch.setattr(access, "write", lambda node, text: (made.done.append("write"), setattr(days, "value", text)))
    assert made.write(made.ident("Days"), days, "3", False) == "3" and made.done == ["focus", "write"]


def test_a_part_of_a_date_a_page_made_itself_is_typed(acts, monkeypatch):
    """React Aria: set from outside the part showed 16 and the page's script had no day (2026-12-26)."""
    day = Element("spinbutton", "day, Pick-up day", value="", range_max=31)
    made = acts(day)
    monkeypatch.setattr(access, "slide", lambda node, number: pytest.fail("set from outside"))
    monkeypatch.setattr(pageacts.win32, "type_text", lambda text: setattr(day, "value", day.value + text))
    made.gecko = False
    assert made.write(made.ident("day, Pick-up day"), day, "16", False) == "16" and day.value == "16"


def test_several_entries_of_an_open_list_are_chosen_and_read_back(monkeypatch, tmp_path):
    entries = [Element("listitem", day, selectable=True, selected=False, aria_role="option") for day in ("Monday", "Tuesday", "Wednesday", "Thursday")]
    hands = Hands(monkeypatch, tmp_path, URL, form(Element("list", "Days", *entries, aria_role="listbox"), Element("button", "Join")))
    takes = set()

    def press(node, role):
        if node.name not in takes:
            node.real.said[access.SELECTED] = True
        hands.did.append(("press", node.name))
    monkeypatch.setattr(hands.page.acts, "press", press)
    done = hands.step("select_option", "Tuesday", values=["Tuesday", "Thursday"])
    assert done["status"] == "ok" and hands.pressed == ["Tuesday", "Thursday"] and "Tuesday, Thursday" in done["lines"][0]
    takes.add("Monday")
    assert hands.step("select_option", "Tuesday", values=["Tuesday", "Monday"])["status"] == "failed"
    assert "has no" in hands.step("select_option", "Tuesday", values=["Tuesday", "Friday"])["lines"][0]


@pytest.mark.parametrize("several, way", [(True, "added"), (False, "chosen")])
def test_an_entry_is_added_where_the_list_takes_several(monkeypatch, several, way):
    did, entry = [], Element("listitem", "Tuesday", aria_role="option")
    Element("list", "Days", entry, aria_role="listbox", several=several)
    monkeypatch.setattr(access, "side", lambda node, pattern: SimpleNamespace(Select=lambda: did.append("chosen"), AddToSelection=lambda: did.append("added")))
    monkeypatch.setattr(access, "now", lambda node, prop: node.read(prop))
    access.choose(entry)
    assert did == [way]


def test_a_frame_firefox_tells_as_a_document_to_write_in_is_an_editor(monkeypatch, tmp_path):
    letter = Element("document", "", value=URL, readonly=False, focusable=True)
    hands = Hands(monkeypatch, tmp_path, URL, Element("group", "", letter), Element("document", "Shop hours", *_words("Open till six"), value=URL, readonly=True, focusable=True))
    lines = _printed(hands)
    assert lines[1] == "[1] editor" and lines[2] == "--- end of frame ---" and "Open till six" in lines


@pytest.mark.parametrize("held, want, same", [("\u20ac42.50", "42.50", True), ("$1,240.00", "1240", True), ("\u20ac42.54", "42.50", False), ("Room 3", "3", False)])
def test_a_sum_the_page_writes_its_sign_to_is_the_number_given(held, want, same):
    assert pageacts._same(held, want) is same


def test_a_number_firefox_tells_twice_is_the_one_that_stands_in_the_field():
    from mibo.desk import page
    field = Element("spinbutton", "People", Element("text", "2"), value="1")
    assert page.value_of(field, "spinbutton") == "2" and page.value_of(Element("spinbutton", "People", value="1"), "spinbutton") == "1"
