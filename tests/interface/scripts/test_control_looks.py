"""The shared controls (controls.css) as the app's page draws them, with every page sheet after them: each family has one
look under all its class names, taken from the tokens (tokens.css) of the scheme the page is in; words reach 4.5:1 on
every ground they stand on, marks 3:1; a primary button keeps its ink while it works; and a contrast theme, which drops
fills and shadows, still shows what is on, chosen and focused."""
from __future__ import annotations

import re

import pytest
from harness.page import measured

from mibo.store.appfiles import ASSETS

pytestmark = pytest.mark.browser

SCHEMES = ("light", "dark")
CLEAR = "transparent"


def button(cls: str, more: str = "") -> str:
    return f'<button class="{cls}" {more}>Words</button>'


def box(cls: str, more: str = "") -> str:
    return f'<input type="checkbox" class="{cls}" {more}>'


FIELDS = [f'<input class="{cls}" value="Words">' for cls in
          ("pa-input", "setup-input", "rename-input")]
SELECTS = [f'<select class="{cls}"><option>Words</option></select>' for cls in ("pa-select", "setup-input setup-select")]
SWITCHES = ("setup-switch",)
PLAIN = ("pa-btn", "setup-button", "confirm-btn")
PRIMARY = ("pa-btn pa-btn-primary", "setup-button setup-button-primary",
           "confirm-btn confirm-ok")
CHECKS = (box("pa-check", "{0}"), box("skm-check", "{0}"), f'<label class="confirm-also">{box("", "{0}")}</label>')
MENUS = ("side-menu", "find-menu", "mp-list", "mb-ctx-tip")
DIALOGS = ("confirm", "agent-form")
NOTES = ("lk-ask",)
ICONS = ("side-icon", "side-chat-more", "icon-btn", "chat-attach", "chat-quote-x", "chat-banner-close", "plus-chip-x",
         "reply-panel-close", "compact-button",
         "setup-word-off")
ROWS = (button("who{0}"), button("side-item{0}"), '<div class="side-chat{0}">' + button("side-chat-open") + "</div>",
        button("setup-nav-item{0}"))
# Per family: every way the pages write it (the innermost element is the control), and each computed property with the
# value it must equal, tokens and all.
FAMILIES = {
    "primary": ([button(cls) for cls in PRIMARY], {
        "background-color": "var(--pa-primary)", "color": "var(--pa-on-primary)", "box-shadow": "none",
        "border-top-left-radius": "var(--pa-r-sm)", "height": "32px", "font-size": "var(--pa-fs-md)", "font-weight": "400"}),
    "plain": ([button(cls) for cls in PLAIN], {
        "background-color": "var(--pa-fill)", "border-top-color": CLEAR, "box-shadow": "none", "color": "var(--pa-ink)",
        "height": "32px", "font-weight": "400"}),
    "small": ([button(f"{cls} {cls}-primary {cls}-sm") for cls in ("pa-btn", "setup-button")], {
        "height": "28px", "font-size": "var(--pa-fs-md)"}),
    "red": ([button("confirm-btn confirm-ok confirm-danger"),
             f'<div class="ask-buttons">{button("pa-btn pa-btn-primary loses")}</div>'], {
        "background-color": "var(--pa-danger)", "color": "var(--pa-white)", "height": "32px"}),
    "word to press": ([*(button(cls) for cls in ("pa-btn pa-btn-link", "pa-btn pa-btn-link pa-btn-sm",
                                                 "setup-button setup-button-link"))], {
        "background-color": CLEAR, "color": "var(--pa-ink)", "font-size": "var(--pa-fs-md)", "text-decoration-line": "none"}),
    "link": ([f'<a class="{cls}" href="#">Words</a>' for cls in ("setup-link", "mb-link", "say-link", "fv-md-link")], {
        "color": "var(--pa-accent)", "text-decoration-line": "none"}),
    "field": ([*FIELDS[:-1], *SELECTS], {
        "background-color": "var(--pa-field)", "border-top-width": "1px", "border-top-color": CLEAR, "height": "36px",
        "color": "var(--pa-ink)", "box-shadow": "none", "border-bottom-left-radius": "var(--pa-r-sm)"}),
    "name being changed": (FIELDS[-1:], {
        "background-color": "var(--pa-surface)", "border-top-color": CLEAR, "color": "var(--pa-ink)", "box-shadow": "none"}),
    "search in a menu": (['<label class="mp-search"></label>', '<label class="mb-search"></label>'], {
        "background-color": "var(--pa-sunken)", "box-shadow": "none", "border-top-width": "0px",
        "border-top-left-radius": "var(--pa-r-sm)"}),
    "text box": ([f'<textarea class="{cls}"></textarea>' for cls in
                  ("pa-input", "setup-input setup-textarea")], {
        "background-color": "var(--pa-field)", "padding-top": "8px", "padding-left": "12px", "resize": "vertical"}),
    "tick box": ([one.format("") for one in CHECKS], {
        "background-color": CLEAR, "border-top-color": "var(--pa-switch-off)", "width": "18px"}),
    "tick box on": ([one.format("checked") for one in CHECKS], {
        "background-color": "var(--pa-accent)", "border-top-color": "var(--pa-accent)"}),
    "switch": ([box(cls) for cls in SWITCHES], {"background-color": "var(--pa-switch-off)", "width": "36px", "height": "22px"}),
    "switch on": ([box(cls, "checked") for cls in SWITCHES], {"background-color": "var(--pa-switch)"}),
    "menu": ([f'<div class="{cls}"></div>' for cls in MENUS], {
        "background-color": "var(--pa-surface)", "border-top-color": CLEAR, "border-top-width": "1px",
        "box-shadow": "var(--pa-shadow-dialog)", "border-top-left-radius": "var(--pa-r-md)"}),
    "menu item": ([button("side-menu-item"), f'<div class="find-menu" data-look="display: block">{button("")}</div>'], {
        "background-color": CLEAR, "color": "var(--pa-ink)", "height": "34px", "font-size": "var(--pa-fs-md)",
        "border-top-left-radius": "var(--pa-r-sm)"}),
    "dialog": ([f'<div class="{cls}"></div>' for cls in DIALOGS], {
        "background-color": "var(--pa-surface)", "border-top-color": CLEAR, "border-top-width": "1px",
        "box-shadow": "var(--pa-shadow-dialog)", "border-top-left-radius": "var(--pa-r-sheet)"}),
    "note": ([f'<div class="{cls}">Words</div>' for cls in NOTES], {
        "background-color": "var(--pa-pale)", "border-top-color": CLEAR, "border-top-width": "1px", "box-shadow": "none"}),
    "group": (['<div class="setup-options"></div>'], {
        "background-color": "var(--pa-pale)", "box-shadow": "none", "border-top-left-radius": "var(--pa-r-md)"}),
    "row of a group": (['<div class="setup-option"></div>', '<details class="setup-fold-row"><summary class="setup-fold-summary"></summary></details>'], {
        "background-color": CLEAR, "min-height": "48px", "padding-left": "16px"}),
    "message box": (['<div class="chat-composer"></div>'], {
        "background-color": "var(--pa-surface)", "border-top-width": "0px",
        "border-top-left-radius": "var(--pa-r-sheet)", "box-shadow": "var(--pa-shadow-composer)"}),
    "row a reply leaves": ([button("made-card out-row"), '<div class="task-note out-row"></div>', '<a class="lk out-row"></a>'], {
        "background-color": CLEAR, "border-top-width": "0px", "padding-left": "10px", "box-shadow": "none",
        "min-height": "40px", "border-top-left-radius": "var(--pa-r-md)"}),
    "what is pending in the box": ([f'<div class="chat-composer"><div class="{cls}"></div></div>' for cls in
                                    ("chat-queue", "chat-refused")], {
        "background-color": CLEAR, "border-top-width": "0px", "border-bottom-width": "1px",
        "border-bottom-color": "var(--pa-line)", "border-top-left-radius": "0px"}),
    "cell of a table": ([f'<div class="{cls}"><table><tbody><tr><td>Words</td></tr><tr><td>Words</td></tr></tbody></table></div>'
                         for cls in ("say-table", "fv-md")], {
        "border-left-width": "0px", "border-top-width": "0px", "border-bottom-width": "1px",
        "border-bottom-color": "var(--pa-line)", "padding-left": "0px"}),
    "chip": ([f'<div class="{cls}">Words</div>' for cls in ("att", "plus-chip")], {
        "background-color": "var(--pa-pale)", "border-top-color": CLEAR}),
    "list in a row": (['<select class="setup-select setup-select-row"><option>Words</option></select>'], {
        "background-color": CLEAR, "border-bottom-color": CLEAR, "height": "32px", "color": "var(--pa-muted)"}),
    "icon button": ([button(cls) for cls in ICONS], {
        "background-color": CLEAR, "border-top-width": "0px"}),
    "row": ([row.format("") for row in ROWS], {
        "background-color": CLEAR, "color": "var(--pa-ink)", "height": "36px", "padding-left": "10px", "font-size": "var(--pa-fs-md)",
        "border-top-left-radius": "var(--pa-r-sm)"}),
    "open row": ([row.format(" active") for row in ROWS], {"background-color": "var(--pa-press)", "box-shadow": "none", "font-weight": "400"}),
    "choice that is on": ([button("setup-segment", 'aria-checked="true"'), button("setup-tab", 'aria-selected="true"'),
                           '<div class="fv-switch">' + button("", 'aria-pressed="true"') + "</div>",
                           button("fv-tab", 'aria-selected="true"')], {
        "background-color": "var(--pa-thumb)", "color": "var(--pa-ink)", "box-shadow": "var(--pa-shadow-knob)"}),
    "track of the choices": ([f'<div class="{cls}"></div>' for cls in ("setup-segments", "setup-tabs", "fv-switch", "fv-tabs")], {
        "background-color": "var(--pa-pale)"}),
}
# A sheet of its own over the page: `draw` puts one piece of markup on it and gives the innermost element, `seen` the
# colour the eye gets where an element stands, every fill under it laid one over another and `over` last.
BOARD = """
(() => {
  const board = document.createElement("div");
  board.id = "board";
  board.style.cssText = "position: fixed; inset: 0; z-index: 9999; padding: 40px; background: var(--pa-canvas)";
  document.body.append(board);
  window.draw = (html) => {
    board.innerHTML = html;
    // The page's policy takes no style written in markup; one set by a script it takes.
    for (const node of board.querySelectorAll("*")) node.style.cssText = `${node.dataset.look || ""}; transition: none`;
    let node = board.firstElementChild;
    while (node.firstElementChild && node.tagName !== "SELECT") node = node.firstElementChild;
    node.classList.add("drawn");
    return node;
  };
  window.seen = (node, over = []) => {
    const fills = [];
    for (let at = node; at && at !== document; at = at.parentElement) fills.unshift(getComputedStyle(at).backgroundColor);
    const canvas = Object.assign(document.createElement("canvas"), { width: 1, height: 1 });
    const pen = canvas.getContext("2d");
    for (const fill of [...fills, ...over]) {
      pen.fillStyle = fill;
      pen.fillRect(0, 0, 1, 1);
    }
    return [...pen.getImageData(0, 0, 1, 1).data].slice(0, 3);
  };
})()
"""
COMPARED = """
(families) => {
  const other = {};
  for (const [name, [drawn, props]] of Object.entries(families))
    for (const html of drawn)
      for (const [prop, value] of Object.entries(props)) {
        const got = getComputedStyle(draw(html)).getPropertyValue(prop);
        const bare = draw("<div data-look='border: 1px solid'></div>");
        bare.style.setProperty(prop, value);
        const want = getComputedStyle(bare).getPropertyValue(prop);
        if (got !== want) other[`${name}: ${html} ${prop}`] = [got, want];
      }
  return other;
}
"""
COLOUR = "(name) => getComputedStyle(draw(`<i data-look='forced-color-adjust: none; color: ${name}'></i>`)).color"
SEEN = "() => seen(document.querySelector('.drawn'))"


@pytest.fixture
def board(app, browser):
    """The app's page with the drawing sheet over it."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    page.in_front()
    page.page.evaluate(BOARD)
    yield page.page
    assert page.errors == []


@pytest.mark.parametrize("scheme", SCHEMES)
def test_every_shared_control_has_one_look_under_each_of_its_names(board, scheme):
    board.emulate_media(color_scheme=scheme)
    assert board.evaluate(COMPARED, FAMILIES) == {}


def test_the_colours_of_the_controls_change_with_the_scheme(board):
    # The table compares with the scheme's own tokens; this says those are two sets.
    tokens = sorted({token for _, props in FAMILIES.values() for value in props.values()
                     for token in re.findall(r"var\((--pa-[\w-]+)\)", value) if not re.match(r"--pa-(r|fs|fw)-|--pa-(shadow-knob|danger|white)$", token)})
    look = """(tokens) => tokens.map((token) => {
      const style = getComputedStyle(draw(`<i data-look="background-color: var(${token}); box-shadow: var(${token})"></i>`));
      return style.backgroundColor + style.boxShadow; })"""
    seen = []
    for scheme in SCHEMES:
        board.emulate_media(color_scheme=scheme)
        seen.append(board.evaluate(look, tokens))
    assert [token for token, light, dark in zip(tokens, *seen) if light == dark] == []


def luminance(rgb) -> float:
    r, g, b = (v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one, other) -> float:
    low, high = sorted((luminance(one), luminance(other)))
    return (high + 0.05) / (low + 0.05)


GROUNDS = {"the page": "{0}", "the sidebar": '<div data-look="background: var(--pa-chrome)">{0}</div>',
           "a dialog": '<div class="confirm">{0}</div>', "a note": '<div class="lk-ask">{0}</div>',
           "the message box": '<div class="chat-composer">{0}</div>',
           "a group": '<div class="setup-options">{0}</div>', "a chip": '<div class="att">{0}</div>',
           "a note in a note": '<div class="lk-ask"><p class="lk-ask-address">{0}</p></div>',
           "the open row": '<div data-look="background: var(--pa-chrome)"><div class="side-item active">{0}</div></div>'}
PLACES = ("the page", "a dialog", "a note", "a group")


def words(token: str) -> str:
    return f'<span data-look="color: var({token})">Words</span>'


# What is read (a colour of the innermost element or of a pseudo-element of it), and on which grounds: words need 4.5:1
# on their own fill (WCAG 2.2, 1.4.3).
WORDS = [
    *((words(token), "", GROUNDS) for token in ("--pa-ink", "--pa-muted")),
    (words("--pa-accent"), "", [name for name in GROUNDS if name not in ("the open row", "a note in a note")]),
    # What went wrong.
    (words("--pa-error"), "", GROUNDS),
    ('<div class="bubble">Words</div>', "", ["the page"]), ('<div class="bubble"><span class="quote-title">Words</span></div>', "", ["the page"]),
    (f'<div class="ask-buttons">{button("pa-btn pa-btn-primary loses")}</div>', "", ["the message box"]),
    *((button(cls), "", PLACES) for cls in (PRIMARY[0], "pa-btn", "pa-btn pa-btn-link",
                                            "confirm-btn confirm-ok confirm-danger")),
    *((f'<span class="{cls}">Words</span>', "", ("the page", "a group")) for cls in
      ("mp-state mp-state-ok", "mp-state mp-state-key", "skm-end", "setup-option-text")),
    ('<input class="pa-input" value="Words">', "", PLACES),
    ('<input class="pa-input" placeholder="Words">', "::placeholder", PLACES),
    *((f'<div class="side-chat" data-run="{run}"><span class="side-when">Words</span></div>', "", ("the sidebar", "the open row"))
      for run in ("asking", "running")),
    ('<div class="side-chat" data-run="failed"><span class="side-when">Words</span></div>', "", ("the sidebar", "the open row")),
    ('<span class="mb-free">Words</span>', "", ["a dialog"]),
    *((f'<div class="{cls}">Words</div>', "", ["the page"]) for cls in
      ("skm-end", "side-menu-danger")),
]
# An edge or a mark needs 3:1 (1.4.11) against what is round it, or, where it lies in the control, against the control.
MARKS = [
    (box("pa-check"), "", "border-bottom-color", False), (box("pa-check", "checked"), "", "background-color", False),
    (box("setup-switch"), "", "background-color", False), (box("setup-switch", "checked"), "", "background-color", False),
    ('<input class="pa-input" aria-invalid="true">', "", "border-bottom-color", True),
    *((f'<span class="run-badge" data-run="{run}"></span>', "", "background-color", False) for run in ("asking", "finished", "failed")),
    *((f'<span class="run-badge" data-run="{run}"></span>', "", "color", True)
      for run in ("asking", "finished", "failed", "running", "queued", "stopped")),
    ('<div class="setup-choice" aria-checked="true"><svg class="setup-icon setup-choice-tick"></svg></div>', "", "color", False),
    ('<i class="pa-dot"></i>', "", "background-color", False),
    (box("pa-check", "checked"), "::after", "background-color", True), (box("setup-switch"), "::after", "background-color", True),
]
READ = """([html, pseudo, prop, inside]) => {
  const node = draw(html), ground = inside ? node : node.parentElement;
  return [seen(ground, [getComputedStyle(node, pseudo || null).getPropertyValue(prop)]), seen(ground)]; }"""


@pytest.mark.parametrize("scheme", SCHEMES)
def test_words_and_marks_stand_out_from_every_ground_they_are_drawn_on(board, scheme):
    board.emulate_media(color_scheme=scheme)
    weak = {}
    for html, pseudo, grounds in WORDS:
        for ground in grounds:
            found = contrast(*board.evaluate(READ, [GROUNDS[ground].format(html), pseudo, "color", True]))
            if found < 4.5:
                weak[f"{html} on {ground}"] = round(found, 2)
    for html, pseudo, prop, inside in MARKS:
        for ground in PLACES:
            found = contrast(*board.evaluate(READ, [GROUNDS[ground].format(html), pseudo, prop, inside]))
            if found < 3:
                weak[f"{html}{pseudo} {prop} on {ground}"] = round(found, 2)
    # The outline of the focus is the accent, whose words pass above on every ground but this.
    found = contrast(*board.evaluate(READ, [GROUNDS["the open row"].format(words("--pa-accent")), "", "color", True]))
    assert weak == {} and found >= 3


def pointed_at(page, html: str) -> tuple:
    """The fill of a control at rest, under the pointer and pressed."""
    page.mouse.move(0, 0)
    page.evaluate("(html) => void draw(html)", html)
    rest = page.evaluate(SEEN)
    page.locator(".drawn").hover()
    over = page.evaluate(SEEN)
    page.mouse.down()
    pressed = page.evaluate(SEEN)
    page.mouse.up()
    return rest, over, pressed


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_button_is_deeper_under_the_pointer_and_deeper_still_pressed(board, scheme):
    board.emulate_media(color_scheme=scheme)
    for ground in PLACES:
        for cls in (*PLAIN, "icon-btn"):
            rest, over, pressed = pointed_at(board, GROUNDS[ground].format(button(cls)))
            assert contrast(rest, over) >= 1.05 and contrast(rest, pressed) > contrast(rest, over), (ground, cls)


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_open_row_and_the_row_under_the_pointer_are_told_apart(board, scheme):
    board.emulate_media(color_scheme=scheme)
    for cls in ("who", "side-item", "setup-nav-item"):
        page, hovered, _ = pointed_at(board, GROUNDS["the sidebar"].format(button(cls)))
        opened, still, _ = pointed_at(board, GROUNDS["the sidebar"].format(button(f"{cls} active")))
        assert opened == still
        assert 1.05 <= contrast(page, hovered) < contrast(page, opened) and contrast(hovered, opened) >= 1.05


def test_a_primary_button_keeps_its_ink_while_it_works_and_other_controls_dim(board):
    read = """(html) => { const style = getComputedStyle(draw(html));
      return [style.backgroundColor, style.color, style.opacity, style.cursor]; }"""
    for cls in PRIMARY:
        fill, ink, *_ = board.evaluate(read, button(cls))
        assert board.evaluate(read, button(cls, "disabled")) == [fill, ink, "0.86", "progress"], cls
    for busy in (button("pa-btn", 'disabled aria-busy="true"'), button("setup-button setup-busy", "disabled")):
        assert board.evaluate(read, busy)[2:] == ["0.86", "progress"], busy
    spinner = "(html) => { const style = getComputedStyle(draw(html), '::before'); return [style.width, style.animationName]; }"
    assert board.evaluate(spinner, button("setup-button setup-button-primary setup-busy", "disabled")) == ["14px", "pa-spin"]
    for html in (button("pa-btn", "disabled"), button("confirm-btn", "disabled"), button("side-menu-item", "disabled"),
                 '<input class="setup-input" disabled>', *(box(cls, "disabled") for cls in (*SWITCHES, "pa-check"))):
        assert board.evaluate(read, html)[2] == "0.5", html


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_field_shows_an_error_by_a_red_edge_focused_and_under_the_pointer(board, scheme):
    board.emulate_media(color_scheme=scheme)
    red = board.evaluate(COLOUR, "var(--pa-error)")
    edge = "(n) => ((n || document.querySelector('.drawn')).focus(), getComputedStyle(document.querySelector('.drawn')).borderTopColor)"
    for cls in ("pa-input", "setup-input", "rename-input"):
        pointed_at(board, f'<input class="{cls}" aria-invalid="true">')
        assert board.evaluate(edge) == red, cls


def test_the_keyboard_shows_where_it_is_on_every_control(board):
    outline = """(html) => { const node = draw(html); node.focus(); const style = getComputedStyle(node);
      return [style.outlineStyle, style.outlineWidth, style.outlineColor]; }"""
    accent = board.evaluate(COLOUR, "var(--pa-accent)")
    drawn = [html for name in ("primary", "plain", "red", "word to press", "link", "field", "name being changed", "tick box", "switch",
                               "menu item", "icon button", "row", "open row", "choice that is on") for html in FAMILIES[name][0]]
    assert [html for html in (*drawn, button("mp-row"), button("confirm-btn confirm-ok confirm-danger"))
            if board.evaluate(outline, html) != ["solid", "2px", accent]] == []


def test_an_opened_list_is_one_of_the_app_s_menus_where_the_engine_draws_it_in_the_page(board):
    if not board.evaluate("CSS.supports('appearance', 'base-select')"):
        pytest.skip("this browser leaves an opened list to the system")
    looks = ("background-color", "border-top-left-radius", "box-shadow", "padding-top")
    read = "([node, part, names]) => names.map((name) => getComputedStyle(node, part).getPropertyValue(name))"
    menu = board.evaluate_handle("draw('<div class=\"side-menu\"></div>')")
    wanted = board.evaluate(read, [menu, None, looks])
    for html in (*SELECTS, *FAMILIES["list in a row"][0]):
        assert board.evaluate(read, [board.evaluate_handle("(html) => draw(html)", html), "::picker(select)", looks]) == wanted, html


def test_a_small_cross_and_a_link_take_a_press_from_24_pixels(board):
    reach = """(html) => { const node = draw(html), style = getComputedStyle(node, "::after");
      return [parseFloat(style.width) >= 24 && parseFloat(style.height) >= 24, style.position,
              getComputedStyle(node).position !== "static"]; }"""
    for html in (f'<div class="chat">{button("att-x")}</div>', button("plus-chip-x"),
                 button("setup-button setup-button-link"), button("pa-btn pa-btn-link")):
        assert board.evaluate(reach, html) == [True, "absolute", True], html


def test_a_contrast_theme_still_shows_what_is_on_chosen_and_focused(board):
    board.emulate_media(forced_colors="active")
    look = """(html) => { const node = draw(html); node.focus(); const style = getComputedStyle(node);
      return { fill: style.backgroundColor, edge: [style.borderTopWidth, style.borderTopColor], outline: style.outlineColor }; }"""
    on, clear = board.evaluate(COLOUR, "Highlight"), "rgba(0, 0, 0, 0)"

    def seen(html: str) -> dict:
        return board.evaluate(look, html)

    for off, checked in zip((*(box(cls) for cls in SWITCHES), *FAMILIES["tick box"][0]),
                            (*(box(cls, "checked") for cls in SWITCHES), *FAMILIES["tick box on"][0])):
        assert seen(checked)["fill"] == on != seen(off)["fill"], checked
        assert seen(off)["edge"][0] != "0px" and seen(off)["edge"][1] != clear, off
    for html in FAMILIES["choice that is on"][0]:
        assert seen(html)["fill"] == on, html
    for html in FAMILIES["open row"][0]:
        assert seen(html)["edge"] == ["1px", on], html
    # An edge that is clear in every other theme is painted.
    for name in ("primary", "plain", "field", "note", "chip", "group", "message box"):
        for html in FAMILIES[name][0]:
            assert seen(html)["edge"][0] == "1px" and seen(html)["edge"][1] != clear, html
    # The round of a sign, whose own colour the theme would take from under its mark.
    sign = "(html) => getComputedStyle(draw(html)).backgroundColor"
    for cls in ("asks-mark", "say-coming"):
        assert board.evaluate(sign, f'<p class="{cls}">x</p>') not in (clear, board.evaluate(COLOUR, "Canvas")), cls


def test_the_cards_of_a_reply_reach_both_edges_of_its_words(board):
    edges = """(cls) => { const card = draw(`<div data-look="width: 676px"><div class="${cls}"></div></div>`);
      const [one, line] = [card, card.parentElement].map((node) => node.getBoundingClientRect());
      return [one.left - line.left, line.right - one.right]; }"""
    for cls in ("ask-card", "task-proposals", "made-card", "find", "lk-ask"):
        assert board.evaluate(edges, cls) == [0, 0], cls


# The pet's float over the desktop.
DESKTOP = {"pet.css", "petux.css", "card.css"}


def test_no_sheet_draws_a_white_box_with_an_edge_in_the_flow_of_a_page():
    boxes = []
    for path in sorted(ASSETS.rglob("*.css")):
        text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            if (path.name not in DESKTOP and re.search(r"(?<![\w-])border:\s*[\d.]+px solid var\(--pa-line", body)
                    and re.search(r"background(-color)?:\s*var\(--pa-(surface|canvas)\)", body)):
                boxes += [f"{path.name}: {one.strip()}" for one in selectors.split(",")]
    assert boxes == []
