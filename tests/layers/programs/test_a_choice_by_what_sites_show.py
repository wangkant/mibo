"""A choice in a list a site offers while a field is written in (desk/pageacts.py), judged by the signs sites give for it: the page goes
on to another address, the field holds some of the entry's words, or the keyboard goes on to the next field. Entries are found by their
name before what is said under it, and told with both; the browser's own menus are no entries. (2027-01-01, on real sites in Edge
and Firefox: National Rail, Wikipedia, Booking and SNCF choices were said to have failed where they had been made.)"""
from __future__ import annotations

import sys

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands, form

from mibo.desk import pageacts
from mibo.system import access

URL = "https://trains.example.com/"
ARTICLE = "https://trains.example.com/wiki/Marie_Curie"


def _entry(*lines: str | tuple[str, ...], top: int = 300) -> Element:
    """An option whose words stand in lines, a line given in pieces where a page writes it so."""
    kids, name = [], []
    for row, line in enumerate(lines):
        pieces, left = (line,) if isinstance(line, str) else line, 24
        for piece in pieces:
            kids.append(Element("text", piece, rect=(left, top + 4 + 18 * row, 8 * len(piece), 16)))
            left += 8 * len(piece)
        name.append("".join(pieces))
    return Element("listitem", " ".join(name), *kids, aria_role="option", rect=(20, top, 400, 18 * len(lines) + 8))


@pytest.fixture
def acts(monkeypatch, tmp_path):
    """The real acts on a page of plain elements, whose window is in front for the pointer and keys: `done` is what was done."""
    def make(*kids: Element):
        hands = Hands(monkeypatch, tmp_path, URL, *kids)
        made = pageacts.Acts(hands.page.view)
        made.done, made.doc, made.hands = [], hands.doc, hands
        monkeypatch.setattr(made, "quietly", lambda act, watch=0: act())
        monkeypatch.setattr(made, "in_one_go", lambda act, stays=False: act())
        monkeypatch.setattr(made, "shown", lambda node: node)
        monkeypatch.setattr(made, "covered", lambda node: "")
        monkeypatch.setattr(made, "focused", lambda node: made.done.append(("focus", node.name)))
        for name in ("OPENS_S", "TAKES_S", "SHOWS_S", "SLIDES_S"):
            monkeypatch.setattr(pageacts, name, 0.2)
        for name, does in {"top_windows": list, "scale_of": lambda hwnd: 1.0, "chord": lambda keys: None,
                           "type_text": lambda text: made.done.append(("typed", text)), "click_at": lambda *at: None}.items():
            monkeypatch.setattr(pageacts.win32, name, does)
        made.ident = lambda name: next(i for i, node in hands.page.view.nodes.items() if node.name == name)
        return made
    return make


def _offers(monkeypatch, made, box: Element, entries: list[Element], took) -> None:
    """`box` stands open on `entries`; a press on one calls `took(entry)`, and the list closes."""
    def unfold(node, on=True):
        box.said[access.EXPANDED] = int(on)
        made.doc.kids = [kid for kid in made.doc.kids if kid not in entries] + (list(entries) if on else [])
        for entry in entries:
            entry.parent = made.doc

    def press(node):
        made.done.append(("chosen", node.name))
        took(node.real)
        unfold(box, False)
    def click(x, y, *how):
        hit = next((e for e in entries if e.parent is made.doc and e.rect[0] <= x < e.rect[0] + e.rect[2] and e.rect[1] <= y < e.rect[1] + e.rect[3]), None)
        if hit is not None:
            press(hit)
    monkeypatch.setattr(access, "unfold", unfold)
    monkeypatch.setattr(access, "choose", press)
    monkeypatch.setattr(access, "press", press)
    monkeypatch.setattr(pageacts.win32, "click_at", click)
    unfold(box)


def test_an_entry_is_found_by_its_name_before_what_is_said_under_it_and_told_with_both():
    curie = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)")
    film = _entry(("Marie Cur", "ie (film)"), "2016 film")
    pierre = _entry(("Pierre and Marie Cur", "ie"), "Physicists")
    assert pageacts._matching([pierre, film, curie], "Marie Curie") == [curie]
    assert pageacts._offer(curie) == "Marie Curie — Polish-French physicist and chemist (1867-1934)"
    lisbon, airport = _entry("Lisbon", "Lisbon Region, Portugal"), _entry("Lisbon Airport", "Lisbon, Portugal")
    assert pageacts._matching([airport, lisbon], "Lisbon") == [lisbon]


def test_two_entries_of_one_name_are_told_apart_by_what_is_said_under_them():
    england, canada = _entry("London", "England, United Kingdom"), _entry("London", "Ontario, Canada", top=340)
    assert pageacts._matching([england, canada], "London") == [england, canada]
    assert pageacts._matching([england, canada], pageacts._offer(canada)) == [canada]
    assert pageacts._matching([england, canada], "London Ontario, Canada") == [canada]


def test_a_long_offer_is_told_whole_up_to_its_length_and_taken_as_it_was_told():
    long_ = _entry("Marie Curie", "Polish and naturalised-French physicist and chemist who conducted pioneering research")
    told = pageacts._offer(long_)
    assert told.startswith("Marie Curie — Polish") and len(told) == pageacts.OFFER_CHARS + 1 and told.endswith("…")
    assert pageacts._matching([_entry("Marie Curie", "A charity", top=340), long_], told) == [long_]


def test_a_field_that_keeps_the_entrys_name_without_its_code_took_it(acts, monkeypatch):
    """National Rail writes "London Euston" for the entry "London Euston (EUS)"."""
    box = Element("combobox", "Departing from", value="London Eus", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Show live trains")))
    _offers(monkeypatch, made, box, [_entry("London Euston (EUS)"), _entry("London Bridge (LBG)", top=330)],
            lambda entry: setattr(box, "value", entry.name.rpartition(" (")[0]))
    assert made.choose(made.ident("Departing from"), box, ["London Euston"]) == "London Euston"
    assert [one for one in made.done if one[0] == "chosen"] == [("chosen", "London Euston (EUS)")]


def test_the_letters_typed_are_no_words_of_an_entry_that_marks_them():
    """Wikipedia marks "Marie Cur" in "Marie Curie": Edge's field still held the letters and the choice was said to be made."""
    curie = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)")
    assert not pageacts._within("Marie Cur", curie) and pageacts._within("Marie Curie", curie)


def test_a_list_that_only_closed_on_what_was_typed_took_nothing(acts, monkeypatch):
    box = Element("combobox", "Departing from", value="London", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Show live trains")))
    _offers(monkeypatch, made, box, [_entry("London Euston (EUS)"), _entry("Manchester Piccadilly (MAN)", top=330)], lambda entry: None)
    with pytest.raises(pageacts.uia.Refused, match="does not show"):
        made.choose(made.ident("Departing from"), box, ["London Euston"])


@pytest.mark.parametrize("still", [False, True], ids=["at once", "answering nothing for a moment"])
def test_a_choice_that_takes_the_page_elsewhere_is_made_once_and_said_so(acts, monkeypatch, still):
    """Wikipedia's search goes to the article, and SNCF to its search, at the choice; Edge answered nothing for a moment as the
    article came, and the choice was said to have failed."""
    box = Element("combobox", "Search Wikipedia", value="Marie Cur", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Search")))
    curie = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)")
    shell, busy = pageacts.page.shell_now, []

    def shell_now(hwnd):
        if busy:
            raise OSError(busy.pop())
        return shell(hwnd)
    monkeypatch.setattr(pageacts.page, "shell_now", shell_now)

    def goes(entry):
        made.doc.value, made.doc.kids = ARTICLE, [Element("text", "Marie Curie", rect=(20, 100, 200, 30))]
        # The browser tells its document anew, with its new address.
        made.hands.shell.doc = made.doc
        busy.extend(["the element is not there any more"] if still else [])
    _offers(monkeypatch, made, box, [_entry(("Pierre and Marie Cur", "ie"), "Physicists", top=340), curie], goes)
    assert made.choose(made.ident("Search Wikipedia"), box, ["Marie Curie"], "", True) == "Marie Curie"
    assert made.moved == ARTICLE and [one for one in made.done if one[0] == "chosen"] == [("chosen", curie.name)]


def test_a_choice_whose_entry_says_it_is_chosen_and_takes_the_page_elsewhere_is_said_so(acts, monkeypatch):
    """Firefox: Wikipedia's search entry told itself selected, and the page went to the results; the move went untold."""
    box = Element("combobox", "Search Wikipedia", value="Marie Cur", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Search")))
    curie = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)")

    def goes(entry):
        entry.said = {**entry.said, access.SELECTED: 1}
        made.doc.value, made.hands.shell.doc = ARTICLE, made.doc
    _offers(monkeypatch, made, box, [curie], goes)
    got = made.choose(made.ident("Search Wikipedia"), box, ["Marie Curie"])
    assert got == "Marie Curie" and made.moved == ARTICLE
    assert [one for one in made.done if one[0] == "chosen"] == [("chosen", curie.name)]


def test_a_choice_the_pointer_makes_in_front_that_takes_the_page_elsewhere_is_said_so(acts, monkeypatch):
    """A list that takes nothing but the pointer: the page went to the article at its press with the window in front."""
    box = Element("combobox", "Search Wikipedia", value="Marie Cur", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Search")))
    curie = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)")

    def goes(entry):
        made.doc.value, made.hands.shell.doc = ARTICLE, made.doc
    _offers(monkeypatch, made, box, [curie], goes)

    def takes_no_other_way(node):
        raise RuntimeError("the entry offers no such way")
    monkeypatch.setattr(access, "choose", takes_no_other_way)
    monkeypatch.setattr(access, "press", takes_no_other_way)
    assert made.choose(made.ident("Search Wikipedia"), box, ["Marie Curie"]) == "Marie Curie" and made.moved == ARTICLE
    assert [one for one in made.done if one[0] == "chosen"] == [("chosen", curie.name)]


@pytest.mark.parametrize("answers", ["nothing", "that the entry is gone"])
def test_a_page_that_goes_elsewhere_later_than_a_list_shows_a_choice_is_not_pressed_again(acts, monkeypatch, answers):
    """Edge left Wikipedia's main page for the article after the list's moment had passed, its press answering that the entry was
    gone, and the choice was made again."""
    box = Element("combobox", "Search Wikipedia", value="Marie Cur", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Search")))
    monkeypatch.setattr(pageacts, "SHOWS_S", 1.5)
    curie, left = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)"), []
    monkeypatch.setattr(made, "_address", lambda: ARTICLE if left and pageacts.time.monotonic() > left[0] else URL)
    _offers(monkeypatch, made, box, [curie], lambda entry: left.append(pageacts.time.monotonic() + 0.6))
    if answers != "nothing":
        press = access.press

        def gone(node):
            if not left:
                press(node)
            raise RuntimeError("the element is not there any more")
        monkeypatch.setattr(access, "choose", gone)
        monkeypatch.setattr(access, "press", gone)
    assert made.choose(made.ident("Search Wikipedia"), box, ["Marie Curie"]) == "Marie Curie" and made.moved == ARTICLE
    assert [one for one in made.done if one[0] == "chosen"] == [("chosen", curie.name)]


def test_a_page_that_answers_nothing_as_it_is_replaced_after_a_choice_is_waited_for(acts, monkeypatch):
    """Edge: after the press on Wikipedia's suggestion the page answered nothing while the article replaced it, and the choice was
    told as failed where the page then went on to the article."""
    box = Element("combobox", "Search Wikipedia", value="Marie Cur", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Search")))
    monkeypatch.setattr(pageacts, "SHOWS_S", 1.5)
    curie, left = _entry(("Marie Cur", "ie"), "Polish-French physicist and chemist (1867-1934)"), []
    # Between the press and the article the browser tells no document, and reads of the page fail.
    monkeypatch.setattr(made, "_address", lambda: (ARTICLE if pageacts.time.monotonic() > left[0] else "") if left else URL)
    page_now = made._page

    def replaced():
        if left:
            raise OSError("the page answers nothing")
        return page_now()
    monkeypatch.setattr(made, "_page", replaced)
    _offers(monkeypatch, made, box, [curie], lambda entry: left.append(pageacts.time.monotonic() + 0.6))
    # As in Edge, the list showed nothing to the first try behind the person, and the pointer chose in front.
    entry_now, tries = made._entry, []

    def first_shows_nothing(*given):
        tries.append(given)
        return (None, []) if len(tries) == 1 else entry_now(*given)
    monkeypatch.setattr(made, "_entry", first_shows_nothing)
    assert made.choose(made.ident("Search Wikipedia"), box, ["Marie Curie"]) == "Marie Curie" and made.moved == ARTICLE
    assert [one for one in made.done if one[0] == "chosen"] == [("chosen", curie.name)]


@pytest.mark.parametrize(("held", "writes"), [("New Y", "New York (NYC)"), ("New Y", None), ("New Y", ""), ("New Y", "Newark (EWR)"),
                                             ("", "New Yo")],
                         ids=["and writes the field", "and leaves the field as typed", "and empties the field", "and holds another entry",
                              "and shows only the letters typed"])
def test_a_choice_that_leads_the_keyboard_to_the_next_field_took(acts, monkeypatch, held, writes):
    """Only beside a field that came to hold a word of the entry beyond the letters typed: a press that missed the list may land on a
    field below it and move the keyboard alone, a list may empty its field as it is left or take a neighbouring entry, and a field the
    page put in the place of another shows the letters typed as they come."""
    box = Element("combobox", "Where from?", value=held, expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    to = Element("combobox", "Where to?", text_edit=1, rect=(20, 260, 300, 32))
    made = acts(form(box, to, Element("button", "Search")))
    box.focused = True

    def moves_on(entry):
        box.focused, to.focused = False, True
        if writes is not None:
            box.value = writes
    _offers(monkeypatch, made, box, [_entry("New York", "City in New York State")], moves_on)
    if writes != "New York (NYC)":
        with pytest.raises(pageacts.uia.Refused, match="does not show"):
            made.choose(made.ident("Where from?"), box, ["New York"])
        return
    made.choose(made.ident("Where from?"), box, ["New York"])
    assert made.took and [one for one in made.done if one[0] == "chosen"] == [("chosen", "New York City in New York State")]


def test_the_browsers_own_menus_are_never_offered(acts, monkeypatch):
    """Firefox tells its menu bar and its system menu in the window, beside the page."""
    box = Element("combobox", "Departing from", value="Man", expanded=0, text_edit=1, rect=(20, 200, 300, 32))
    made = acts(form(box, Element("button", "Show live trains")))
    doc = made.doc

    def window(hwnd, scope=0):
        # Firefox gives its menus new keys as the page changes.
        menus = Element("group", "", *(Element("menuitem", name) for name in ("System", "File", "Edit", "View")), aria_role="menubar")
        return Element("window", "Firefox", menus, doc.taken(None)).taken(None)
    monkeypatch.setattr(access, "window", window)
    _offers(monkeypatch, made, box, [_entry("Manchester Piccadilly (MAN)"), _entry("Manchester Airport (MIA)", top=330)], lambda entry: None)
    with pytest.raises(pageacts.uia.Refused) as failed:
        made.choose(made.ident("Departing from"), box, ["Manchester"])
    told = str(failed.value).partition("It offers: ")[2]
    assert told == "Manchester Piccadilly (MAN) | Manchester Airport (MIA)"


def test_a_choice_that_took_the_page_elsewhere_is_told_with_where(monkeypatch, tmp_path):
    box = Element("combobox", "Search Wikipedia", text_edit=1)
    hands = Hands(monkeypatch, tmp_path, URL, form(box, Element("button", "Search")))

    def choose(ident, node, values, written, once):
        hands.doc.value, hands.page.acts.moved = ARTICLE, ARTICLE
        return values[0]
    monkeypatch.setattr(hands.page.acts, "choose", choose)
    # The letters typed to bring the list up went with the page: they are not told as typed and never sent.
    hands.page.typed = [{"ident": hands.ref("Search Wikipedia"), "field": "Search Wikipedia", "text": "Marie Cur", "before": "", "url": URL}]
    done = hands.step("select_option", "Search Wikipedia", values=["Marie Curie"])
    line = done["lines"][0]
    assert done["status"] == "ok" and "moved on" in line and ARTICLE in line
    assert "not sent" not in done["noticed"] and hands.page.typed == []


def test_a_step_right_after_a_list_of_the_browsers_own_waits_for_the_window_to_answer(monkeypatch, tmp_path):
    """Chrome answered the reads of its window a step begins with by COMError 0x80040201 while the list of a select closed, once
    the app had been worked in it (M03, N1 and T06 of tools/webtasks.py after tools/whole_way.py, 2027-01-02)."""
    from mibo.desk import page
    hands = Hands(monkeypatch, tmp_path, URL, Element("button", "Book"))
    read, closing = page.shell, [OSError("closing"), OSError("closing")]

    def shell(hwnd):
        if closing:
            raise closing.pop()
        return read(hwnd)
    monkeypatch.setattr(page, "shell", shell)
    monkeypatch.setattr(page.time, "sleep", lambda s: None)
    assert hands.step("click", "Book")["status"] == "ok" and hands.pressed == ["Book"]
