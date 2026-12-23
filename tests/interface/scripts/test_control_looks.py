"""The shared controls (controls.css) as the app's page draws them, with every page sheet after them: each family has one
look under all its class names, taken from the tokens (tokens.css) of the scheme the page is in; words reach 4.5:1 on
every ground they stand on, edges and marks 3:1; a primary button keeps its ink while it works; and a contrast theme,
which drops fills and shadows, still shows what is on, chosen and focused."""
from __future__ import annotations

import re

import pytest
from harness.page import measured

from mibo.engine import kepthelpers
from mibo.store.appfiles import ASSETS

pytestmark = pytest.mark.browser

SCHEMES = ("light", "dark")
CLEAR = "transparent"


def button(cls: str, more: str = "") -> str:
    return f'<button class="{cls}" {more}>Words</button>'


def box(cls: str, more: str = "") -> str:
    return f'<input type="checkbox" class="{cls}" {more}>'


FIELDS = [f'<input class="{cls}" value="Words">' for cls in
          ("pa-input", "setup-input", "places-input", "pac-input", "rename-input")]
SELECTS = [f'<select class="{cls}"><option>Words</option></select>' for cls in ("pa-select", "setup-input setup-select")]
SWITCHES = ("pa-switch", "setup-switch")
PRIMARY = ("pa-btn pa-btn-primary", "setup-button setup-button-primary", "places-btn places-btn-primary",
           "pac-button pac-primary", "confirm-btn confirm-ok")
CHECKS = (box("pa-check", "{0}"), box("skm-check", "{0}"), f'<label class="setup-tick">{box("", "{0}")}</label>',
          f'<label class="confirm-also">{box("", "{0}")}</label>')
MENUS = ("side-menu", "find-menu", "browse-menu", "browse-suggest", "mp-list", "mb-ctx-tip")
DIALOGS = ("confirm", "places-sheet", "agent-form")
NOTES = ("browse-ask", "chat-summary", "chat-private", "skm-preview", "skm-reason", "skm-view-only")
TILES = ("mp-tile", "chat-idea", "skm-chip", "sites-pick")
ICONS = ("side-icon", "side-chat-more", "icon-btn", "chat-attach", "chat-quote-x", "chat-banner-close", "plus-chip-x",
         "browse-btn", "browse-tab-x", "browse-context-x", "places-sheet-close", "reply-panel-close", "compact-button",
         "setup-word-off")
ROWS = (button("who active"), button("side-item active"), f'<div class="side-chat active">{button("side-chat-open")}</div>',
        button("setup-nav-item active"))
# Per family: every way the pages write it (the innermost element is the control), and each computed property with the
# value it must equal, tokens and all.
FAMILIES = {
    "primary": ([button(cls) for cls in PRIMARY], {
        "background-color": "var(--pa-primary)", "color": "var(--pa-on-primary)", "box-shadow": "var(--pa-shadow-raise)",
        "border-top-left-radius": "var(--pa-r-sm)", "height": "36px", "font-size": "var(--pa-fs-md)",
        "font-weight": "var(--pa-fw-label)"}),
    "secondary": ([*(button(f"{cls} {cls}-secondary") for cls in ("pa-btn", "setup-button", "places-btn")),
                   button("pac-button")], {
        "background-color": CLEAR, "border-top-color": CLEAR, "box-shadow": "none", "color": "var(--pa-accent)",
        "height": "36px", "font-weight": "var(--pa-fw-label)"}),
    "ghost": ([button(cls) for cls in ("pa-btn pa-btn-ghost", "setup-button setup-button-ghost", "pac-button pac-quiet",
                                       "places-btn places-btn-secondary places-btn-quiet", "confirm-btn")], {
        "background-color": CLEAR, "border-top-color": CLEAR, "box-shadow": "none", "color": "var(--pa-muted)",
        "height": "36px", "font-weight": "var(--pa-fw-label)"}),
    "small": ([button(f"{cls} {cls}-primary {cls}-sm") for cls in ("pa-btn", "setup-button", "places-btn")], {
        "height": "30px", "font-size": "var(--pa-fs-sm)"}),
    "link": ([*(button(cls) for cls in ("pa-btn pa-btn-link", "pa-btn pa-btn-link pa-btn-sm", "sites-follow",
                                        "setup-button setup-button-link")),
              '<a class="setup-link" href="#">Words</a>'], {
        "background-color": CLEAR, "color": "var(--pa-accent)", "font-size": "var(--pa-fs-sm)",
        "text-decoration-line": "underline"}),
    "field": ([*FIELDS[:-1], *SELECTS], {
        "background-color": "var(--pa-field)", "border-top-width": "0px", "border-left-width": "0px",
        "border-bottom-width": "1px", "border-bottom-color": "var(--pa-field-line)", "color": "var(--pa-ink)",
        "box-shadow": "none", "border-bottom-left-radius": "0px"}),
    "name being changed": (FIELDS[-1:], {
        "background-color": "var(--pa-surface)", "border-top-width": "0px", "border-bottom-width": "1px",
        "border-bottom-color": "var(--pa-field-line)", "color": "var(--pa-ink)", "box-shadow": "none"}),
    "search in a menu": (['<label class="mp-search"></label>', '<label class="mb-search"></label>'], {
        "background-color": "var(--pa-sunken)", "box-shadow": "none", "border-top-width": "0px",
        "border-top-left-radius": "var(--pa-r-sm)"}),
    "text box": ([f'<textarea class="{cls}"></textarea>' for cls in
                  ("pa-input", "setup-input setup-textarea", "pac-input pac-about")], {
        "background-color": "var(--pa-field)", "padding-top": "9px", "padding-left": "12px", "resize": "vertical"}),
    "tick box": ([one.format("") for one in CHECKS], {
        "background-color": CLEAR, "border-top-color": "var(--pa-field-line)", "width": "18px"}),
    "tick box on": ([one.format("checked") for one in CHECKS], {
        "background-color": "var(--pa-accent)", "border-top-color": "var(--pa-accent)"}),
    "switch": ([box(cls) for cls in SWITCHES], {"background-color": "var(--pa-n500)"}),
    "switch on": ([box(cls, "checked") for cls in SWITCHES], {"background-color": "var(--pa-accent)"}),
    "menu": ([f'<div class="{cls}"></div>' for cls in MENUS], {
        "background-color": "var(--pa-surface)", "border-top-color": CLEAR, "border-top-width": "1px",
        "box-shadow": "var(--pa-shadow-dialog)", "border-top-left-radius": "var(--pa-r-menu)"}),
    "menu item": ([button("side-menu-item"), f'<div class="find-menu" data-look="display: block">{button("")}</div>',
                   button("browse-menu-item")], {
        "background-color": CLEAR, "color": "var(--pa-text)", "height": "34px", "font-size": "var(--pa-fs-sm)",
        "border-top-left-radius": "var(--pa-r-sm)"}),
    "dialog": ([f'<div class="{cls}"></div>' for cls in DIALOGS], {
        "background-color": "var(--pa-surface)", "border-top-color": CLEAR, "border-top-width": "1px",
        "box-shadow": "var(--pa-shadow-dialog)", "border-top-left-radius": "var(--pa-r-sheet)"}),
    "note": ([f'<div class="{cls}">Words</div>' for cls in NOTES], {
        "background-color": "var(--pa-pale)", "border-top-color": CLEAR, "border-top-width": "1px", "box-shadow": "none"}),
    "message box": ([f'<div class="{cls}"></div>' for cls in ("chat-composer", "start-connect", "setup-stage", "pac-cast")], {
        "background-color": "var(--pa-surface)", "border-top-color": CLEAR, "border-top-width": "1px",
        "border-top-left-radius": "22px", "box-shadow": "var(--pa-shadow-composer)"}),
    "row a reply leaves": ([button("made-card out-row"), button("browse-card out-row"), '<div class="task-note out-row"></div>',
                            '<a class="lk out-row"></a>', '<details><summary class="out-row"></summary></details>'], {
        "background-color": CLEAR, "border-top-width": "0px", "padding-left": "12px", "box-shadow": "none",
        "min-height": "64px", "border-top-left-radius": "var(--pa-r-md)"}),
    "what is pending in the box": ([f'<div class="chat-composer"><div class="{cls}"></div></div>' for cls in
                                    ("chat-queue", "chat-refused", "chat-banner")], {
        "background-color": CLEAR, "border-top-width": "0px", "border-bottom-width": "1px",
        "border-bottom-color": "var(--pa-line)", "border-top-left-radius": "0px"}),
    "tile": ([button(cls) for cls in TILES], {
        "background-color": "var(--pa-pale)", "border-top-color": CLEAR, "border-top-width": "1px", "box-shadow": "none"}),
    "cell of a table": ([f'<div class="{cls}"><table><tbody><tr><td>Words</td></tr><tr><td>Words</td></tr></tbody></table></div>'
                         for cls in ("say-table", "fv-md")], {
        "border-left-width": "0px", "border-top-width": "0px", "border-bottom-width": "1px",
        "border-bottom-color": "var(--pa-line)", "padding-left": "0px"}),
    "chip": ([f'<div class="{cls}">Words</div>' for cls in ("att", "plus-chip", "browse-context-chip", "skm-badge")], {
        "background-color": "var(--pa-n150)", "border-top-color": CLEAR}),
    "chosen tile": ([button("mp-tile", 'aria-checked="true"'), button("chat-idea", 'aria-pressed="true"')], {
        "background-color": "var(--pa-chosen)", "border-top-color": CLEAR, "box-shadow": "none",
        "color": "var(--pa-accent-ink)"}),
    "chosen character": ([button("pac-card", 'aria-pressed="true"')], {
        "background-color": "color-mix(in srgb, var(--pa-char) 10%, var(--pa-surface))", "border-top-color": CLEAR,
        "box-shadow": "none"}),
    "list in a row": (['<select class="setup-select setup-select-row"><option>Words</option></select>'], {
        "background-color": CLEAR, "border-bottom-width": "0px", "height": "32px", "color": "var(--pa-ink)"}),
    "chosen filter": ([button("skm-chip", 'aria-pressed="true"')], {
        "background-color": "var(--pa-primary)", "border-top-color": CLEAR, "color": "var(--pa-on-primary)"}),
    "icon button": ([button(cls) for cls in ICONS], {
        "background-color": CLEAR, "border-top-width": "0px", "color": "var(--pa-muted)"}),
    "open row": (ROWS, {"background-color": "var(--pa-side-on)", "color": "var(--pa-ink)", "box-shadow": "none"}),
    "choice that is on": ([button("setup-segment", 'aria-checked="true"'),
                           '<div class="fv-switch">' + button("", 'aria-pressed="true"') + "</div>",
                           button("fv-tab", 'aria-selected="true"')], {
        "background-color": "var(--pa-thumb)", "color": "var(--pa-ink)", "box-shadow": "var(--pa-shadow-raise)"}),
    "track of the choices": ([f'<div class="{cls}"></div>' for cls in ("setup-segments", "fv-switch", "fv-tabs")], {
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
                     for token in re.findall(r"var\((--pa-[\w-]+)\)", value) if not re.match(r"--pa-(r|fs|fw)-", token)})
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
           "a dialog": '<div class="confirm">{0}</div>', "a note": '<div class="browse-ask">{0}</div>',
           "a tile in the start panel": '<div class="start-connect"><div class="mp-tile">{0}</div></div>',
           "a tile": '<div class="mp-tile">{0}</div>',
           "the message box": '<div class="chat-composer">{0}</div>',
           "the settings surface": '<div class="setup-stage">{0}</div>', "a chip": '<div class="att">{0}</div>',
           "a note in a note": '<div class="browse-ask"><p class="lk-ask-address">{0}</p></div>',
           "the open row": '<div class="side-item active">{0}</div>',
           "a chosen tile": '<div class="mp-tile" aria-checked="true">{0}</div>',
           "the steps on the person's turn": '<div class="browse-run yours">{0}</div>'}
PLACES = ("the page", "a dialog", "a note")
# The strip over a page, on the character's turn and on the person's, where ink and text alone are set (browse.css).
STRIPS = {"the strip over a page": '<div class="browse-strip browse-run-strip">{0}</div>',
          "the strip on the person's turn": '<div class="op-yours"><div class="browse-strip browse-run-strip">{0}</div></div>'}


def words(token: str) -> str:
    return f'<span data-look="color: var({token})">Words</span>'


# What is read (a colour of the innermost element or of a pseudo-element of it), and on which grounds: words need 4.5:1
# on their own fill (WCAG 2.2, 1.4.3).
WORDS = [
    *((words(token), "", GROUNDS) for token in ("--pa-ink", "--pa-text", "--pa-muted", "--pa-accent-ink")),
    (words("--pa-accent"), "", [name for name in GROUNDS if name != "the open row"]),
    (words("--pa-faint"), "", [name for name in GROUNDS if name not in ("the open row", "the steps on the person's turn")]),
    (words("--pa-green600"), "", ("a tile", "a chosen tile")),
    # What waits for the person, on the page and in the sidebar, and what went wrong.
    *((words(token), "", ("the page", "the message box")) for token in ("--pa-amber700", "--pa-error")),
    ('<div class="bubble">Words</div>', "", ["the page"]), ('<div class="bubble"><span class="quote-title">Words</span></div>', "", ["the page"]),
    (f'<div class="ask-buttons">{button("pa-btn pa-btn-primary loses")}</div>', "", ["the message box"]),
    # A page that has no icon by its letter, and what a file, a schedule or a failure is told by.
    *((f'<div class="out-tile {tone}">W</div>', "", ["the page"]) for tone in ("", "web", "time", "err", "not")),
    *((button(cls), "", PLACES) for cls in (PRIMARY[0], "pa-btn pa-btn-secondary", "pa-btn pa-btn-ghost", "pa-btn pa-btn-link",
                                            "confirm-btn confirm-ok confirm-danger")),
    *((html, "", STRIPS) for html in (words("--pa-ink"), words("--pa-text"),
                                      *(button(f"pa-btn pa-btn-{look} pa-btn-sm") for look in ("primary", "secondary", "ghost")))),
    *((f'<span class="{cls}">Words</span>', "", ("the page", "the settings surface")) for cls in
      ("mp-state mp-state-ok", "mp-state mp-state-key", "skm-state skm-state-signin", "setup-option-text")),
    ('<input class="pa-input" value="Words">', "", PLACES),
    ('<input class="pa-input" placeholder="Words">', "::placeholder", PLACES),
    *((f'<span class="agent-mark" data-tone="{tone}">A</span>', "", ("the sidebar", "the open row", "a dialog"))
      for tone in range(kepthelpers.TONES)),
    *((f'<div class="side-chat" data-run="{run}"><span class="side-state">Words</span></div>', "", ("the sidebar", "the open row"))
      for run in ("asking", "running")),
    ('<div class="side-agent" data-run="failed"><span class="side-state">Words</span></div>', "", ("the sidebar", "the open row")),
    ('<span class="mb-free">Words</span>', "", ["a dialog"]),
    *((f'<div class="{cls}">Words</div>', "", ["the page"]) for cls in
      ("setup-option-other", "places-alert", "side-menu-danger")),
]
# An edge or a mark needs 3:1 (1.4.11) against what is round it, or, where it lies in the control, against the control.
MARKS = [
    (box("pa-check"), "", "border-bottom-color", False), (box("pa-check", "checked"), "", "background-color", False),
    (box("setup-switch"), "", "background-color", False), (box("setup-switch", "checked"), "", "background-color", False),
    (FIELDS[0], "", "border-bottom-color", False), (FIELDS[0], "", "border-bottom-color", True),
    ('<input class="pa-input" aria-invalid="true">', "", "border-bottom-color", True),
    *((f'<span class="run-badge" data-run="{run}"></span>', "", "background-color", False) for run in ("asking", "finished", "failed")),
    *((f'<span class="run-badge" data-run="{run}"></span>', "", "color", True)
      for run in ("asking", "finished", "failed", "running", "queued", "stopped")),
    ('<div class="mp-tile" aria-checked="true"><svg class="setup-icon mp-tile-tick"></svg></div>', "", "color", False),
    ('<div class="chat-idea" aria-pressed="true"><svg class="i chat-idea-tick"></svg></div>', "", "color", False),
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
            found = contrast(*board.evaluate(READ, [{**GROUNDS, **STRIPS}[ground].format(html), pseudo, "color", True]))
            if found < 4.5:
                weak[f"{html} on {ground}"] = round(found, 2)
    # The line round the page and the ring on the strip, against the app, the strip and a white page.
    for ground in ("{0}", GROUNDS["the sidebar"], STRIPS["the strip on the person's turn"],
                   '<div data-look="background: var(--pa-white)">{0}</div>'):
        found = contrast(*board.evaluate(READ, [ground.format(words("--pa-turn")), "", "color", True]))
        if found < 3:
            weak[f"--pa-turn on {ground}"] = round(found, 2)
    for html, pseudo, prop, inside in MARKS:
        for ground in PLACES:
            found = contrast(*board.evaluate(READ, [GROUNDS[ground].format(html), pseudo, prop, inside]))
            if found < 3:
                weak[f"{html}{pseudo} {prop} on {ground}"] = round(found, 2)
    # The bar of the open row and the outline of the focus are the accent, whose words pass above on every ground but this.
    found = contrast(*board.evaluate(READ, [GROUNDS["the open row"].format(words("--pa-accent")), "", "color", True]))
    assert weak == {} and found >= 3


@pytest.mark.parametrize("scheme", SCHEMES)
def test_the_box_to_type_in_is_brighter_than_the_tiles_and_notes_beside_it(board, scheme):
    board.emulate_media(color_scheme=scheme)
    drawn = "(cls) => seen(draw(`<div class='${cls}'></div>`))"
    for box_of in ("chat-composer", "start-connect"):
        for cls in (*TILES, *NOTES):
            assert luminance(board.evaluate(drawn, box_of)) > luminance(board.evaluate(drawn, cls)), (box_of, cls)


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
def test_a_text_button_shows_a_fill_under_the_pointer_and_a_deeper_one_pressed(board, scheme):
    board.emulate_media(color_scheme=scheme)
    for ground in PLACES:
        for cls in ("pa-btn pa-btn-secondary", "pa-btn pa-btn-ghost", "icon-btn"):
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
        bar = board.evaluate("""() => { const look = getComputedStyle(document.querySelector(".drawn"), "::after");
          return [look.left, look.width, look.height, look.backgroundColor]; }""")
        assert bar == ["0px", "3px", "16px", board.evaluate(COLOUR, "var(--pa-accent)")]


def test_a_chosen_tile_stays_chosen_under_the_pointer(board):
    for html in (*FAMILIES["chosen tile"][0], *FAMILIES["chosen character"][0], *FAMILIES["chosen filter"][0]):
        rest, over, _ = pointed_at(board, html)
        assert rest == over, html
    for cls in TILES:
        rest, over, _ = pointed_at(board, button(cls))
        assert rest != over, cls


def test_a_primary_button_keeps_its_ink_while_it_works_and_other_controls_dim(board):
    read = """(html) => { const style = getComputedStyle(draw(html));
      return [style.backgroundColor, style.color, style.opacity, style.cursor]; }"""
    for cls in PRIMARY:
        fill, ink, *_ = board.evaluate(read, button(cls))
        assert board.evaluate(read, button(cls, "disabled")) == [fill, ink, "0.86", "progress"], cls
    for busy in (button("pa-btn pa-btn-secondary", 'disabled aria-busy="true"'),
                 button("setup-button setup-button-secondary setup-busy", "disabled")):
        assert board.evaluate(read, busy)[2:] == ["0.86", "progress"], busy
    spinner = "(html) => { const style = getComputedStyle(draw(html), '::before'); return [style.width, style.animationName]; }"
    assert board.evaluate(spinner, button("setup-button setup-button-primary setup-busy", "disabled")) == ["14px", "pa-spin"]
    for html in (button("pa-btn pa-btn-secondary", "disabled"), button("confirm-btn", "disabled"),
                 button("side-menu-item", "disabled"), button("browse-btn", "disabled"), button("mp-tile", "disabled"),
                 '<input class="setup-input" disabled>', *(box(cls, "disabled") for cls in (*SWITCHES, "pa-check"))):
        assert board.evaluate(read, html)[2] == "0.5", html


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_field_shows_the_focus_by_a_line_of_ink_and_an_error_by_a_red_one(board, scheme):
    board.emulate_media(color_scheme=scheme)
    focused = """(html) => { const node = draw(html); node.focus(); const style = getComputedStyle(node);
      return [style.borderBottomColor, style.boxShadow, style.outlineStyle, style.outlineColor]; }"""
    ink, red = (board.evaluate(COLOUR, f"var({token})") for token in ("--pa-ink", "--pa-error"))
    for html in (*FIELDS, *SELECTS):
        # The outline is clear: only a contrast theme paints it.
        assert board.evaluate(focused, html) == [ink, f"{ink} 0px -1px 0px 0px inset", "solid", "rgba(0, 0, 0, 0)"], html
    line = "() => getComputedStyle(document.querySelector('.drawn')).borderBottomColor"
    for cls in ("pa-input", "setup-input", "places-input", "pac-input", "rename-input"):
        wrong = f'<input class="{cls}" aria-invalid="true">'
        assert board.evaluate(focused, wrong)[:2] == [red, f"{red} 0px -1px 0px 0px inset"], cls
        pointed_at(board, wrong)
        assert board.evaluate(line) == red, cls


def test_the_keyboard_shows_where_it_is_on_every_control_but_a_field(board):
    outline = """(html) => { const node = draw(html); node.focus(); const style = getComputedStyle(node);
      return [style.outlineStyle, style.outlineWidth, style.outlineColor]; }"""
    accent = board.evaluate(COLOUR, "var(--pa-accent)")
    drawn = [html for name in ("primary", "secondary", "ghost", "link", "tick box", "switch", "menu item", "tile", "chosen tile",
                               "icon button", "open row", "choice that is on") for html in FAMILIES[name][0]]
    assert [html for html in (*drawn, button("mp-row"), button("confirm-btn confirm-ok confirm-danger"))
            if board.evaluate(outline, html) != ["solid", "2px", accent]] == []


def test_a_small_cross_and_a_link_take_a_press_from_24_pixels(board):
    reach = """(html) => { const node = draw(html), style = getComputedStyle(node, "::after");
      return [parseFloat(style.width) >= 24 && parseFloat(style.height) >= 24, style.position,
              getComputedStyle(node).position !== "static"]; }"""
    for html in (f'<div class="chat">{button("att-x")}</div>', button("plus-chip-x"), button("browse-context-x"),
                 f'<div class="browse-tab">{button("browse-tab-x")}</div>',
                 f'<div class="browse-tab active">{button("browse-tab-x")}</div>',
                 button("setup-button setup-button-link"), button("pa-btn pa-btn-link"), button("sites-follow")):
        assert board.evaluate(reach, html) == [True, "absolute", True], html


def test_a_contrast_theme_still_shows_what_is_on_chosen_and_focused(board):
    board.emulate_media(forced_colors="active")
    look = """(html) => { const node = draw(html); node.focus(); const style = getComputedStyle(node);
      return { fill: style.backgroundColor, edge: [style.borderTopWidth, style.borderTopColor],
               bar: getComputedStyle(node, "::after").backgroundColor, outline: style.outlineColor }; }"""
    on, clear = board.evaluate(COLOUR, "Highlight"), "rgba(0, 0, 0, 0)"

    def seen(html: str) -> dict:
        return board.evaluate(look, html)

    for off, checked in zip((*(box(cls) for cls in SWITCHES), *FAMILIES["tick box"][0]),
                            (*(box(cls, "checked") for cls in SWITCHES), *FAMILIES["tick box on"][0])):
        assert seen(checked)["fill"] == on != seen(off)["fill"], checked
        assert seen(off)["edge"][0] != "0px" and seen(off)["edge"][1] != clear, off
    for html in FAMILIES["choice that is on"][0]:
        assert seen(html)["fill"] == on, html
    for html in (*FAMILIES["chosen tile"][0], *FAMILIES["chosen character"][0], *FAMILIES["chosen filter"][0]):
        assert seen(html)["edge"] == ["1px", on], html
    for html in ROWS:
        assert seen(html)["bar"] == on, html
    # A field's outline, clear in every other theme, is painted, and so is the edge of a button, a tile and a note.
    for html in (*FIELDS, *SELECTS):
        assert seen(html)["outline"] != clear, html
    for name in ("primary", "secondary", "ghost", "tile", "note", "chip", "message box"):
        for html in FAMILIES[name][0]:
            assert seen(html)["edge"][0] == "1px" and seen(html)["edge"][1] != clear, html
    # The round of a sign, whose own colour the theme would take from under its mark.
    sign = """(html) => { const node = draw(html), style = getComputedStyle(node, node.className.startsWith("setup") ? "::before" : null);
      return style.backgroundColor; }"""
    for cls in ("setup-error", "setup-note", "asks-mark", "say-coming"):
        assert board.evaluate(sign, f'<p class="{cls}">x</p>') not in (clear, board.evaluate(COLOUR, "Canvas")), cls


@pytest.mark.parametrize("scheme", SCHEMES)
def test_a_key_s_name_and_fit_width_stand_on_a_fill_with_no_frame(board, scheme):
    board.emulate_media(color_scheme=scheme)
    look = """(html) => { const style = getComputedStyle(draw(html)); return [style.borderTopColor, style.borderTopWidth]; }"""
    for html, edge in (('<kbd class="browse-key">Esc</kbd>', "0px"), (button("browse-menu-fit"), "1px")):
        colour, wide = board.evaluate(look, html)
        assert wide == "0px" or (wide == edge and colour == "rgba(0, 0, 0, 0)"), html
        for ground in ("a dialog", "a note"):
            assert contrast(*board.evaluate(READ, [GROUNDS[ground].format(html), "", "color", True])) >= 4.5, (html, ground)


def test_the_cards_of_a_reply_reach_both_edges_of_its_words(board):
    edges = """(cls) => { const card = draw(`<div data-look="width: 676px"><div class="${cls}"></div></div>`);
      const [one, line] = [card, card.parentElement].map((node) => node.getBoundingClientRect());
      return [one.left - line.left, line.right - one.right]; }"""
    for cls in ("ask-card", "task-proposals", "made-card", "find", "browse-ask lk-ask"):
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
