"""The palette as one system (tokens.css): a primary action and a switch that is on are drawn the same whichever
character is chosen, while the character's own colour still changes with it; no stylesheet writes a colour past the
tokens; and the sheets hold what each names once: a token something reads, a motion its page defines, one set of
frames under one name."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from harness.page import measured

import mibo
from mibo.panels import signin
from mibo.shell.office import look

pytestmark = pytest.mark.browser

STATIC = Path(mibo.__file__).parent / "static"
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
# Pure white and black are not the palette's: a mask's opaque part, a mark on a picture or a video's letterbox.
PLAIN = {"#fff", "#ffffff", "#000", "#000000"}
WELCOME = STATIC / "welcome"
SHEET = re.compile(r'<link rel="stylesheet" href="/assets/([\w./-]+\.css)"')
COMMENT = re.compile(r"/\*.*?\*/", re.S)
# The words of an `animation` shorthand that are not a keyframes' name.
TIMING = {"none", "infinite", "linear", "ease", "ease-in", "ease-out", "ease-in-out", "step-start", "step-end", "normal",
          "reverse", "alternate", "alternate-reverse", "forwards", "backwards", "both", "running", "paused"}
# Frames another name already runs, kept for a reason of their own.
TWINS = {"act-shine": "the step row's tests read the live line's motion by this name"}
# Each figure's primary button, switch that is on, and its own colour, as the page draws them.
DRAWN = """
(color) => {
  if (color) document.documentElement.style.setProperty("--char", color);
  const made = [["button", "pa-btn pa-btn-primary"], ["button", "setup-button setup-button-primary"]].map(([tag, cls]) => {
    const node = document.createElement(tag);
    node.className = cls;
    document.body.append(node);
    return node;
  });
  const box = document.createElement("input");
  box.type = "checkbox";
  box.className = "setup-switch";
  box.checked = true;
  document.body.append(box);
  const seen = {
    primary: made.map((node) => getComputedStyle(node).backgroundColor),
    on: getComputedStyle(box).backgroundColor,
    own: getComputedStyle(document.documentElement).getPropertyValue("--pa-char-soft").trim(),
  };
  for (const node of [...made, box]) node.remove();
  return seen;
}
"""


def test_a_primary_action_and_a_switch_are_drawn_the_same_for_every_character(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    mibo_, other = (page.page.evaluate(DRAWN, color) for color in ("", "#b5532f"))
    assert mibo_["primary"] == other["primary"] and mibo_["on"] == other["on"]
    assert len(set(mibo_["primary"])) == 1 and mibo_["primary"][0] != mibo_["on"]
    assert mibo_["own"] != other["own"]
    assert page.errors == []


def test_no_stylesheet_writes_a_colour_outside_the_token_blocks():
    """A colour is named once, as a custom property (tokens.css, or a page's own block: the pet's dial, its card's
    own greys, the sign-in page); every other declaration takes it by name."""
    written = []
    for path in sorted(STATIC.rglob("*.css")):
        text = re.sub(r"/\*.*?\*/", "", path.read_text(encoding="utf-8"), flags=re.S)
        for declaration in re.split(r"[;{}]", text):
            declaration = declaration.strip()
            if declaration.startswith("--"):
                continue
            written += [f"{path.relative_to(STATIC)}: {declaration}" for found in HEX.findall(declaration)
                        if found.lower() not in PLAIN]
    assert written == []


def _blocks(text: str, outer: str = "") -> list[tuple[str, str, str]]:
    """(the at-rule it sits in, prelude, body as written) of every block; a @keyframes is one block."""
    out, i = [], 0
    while (start := text.find("{", i)) != -1:
        prelude = COMMENT.sub("", text[i:start]).strip()
        depth, end = 1, start + 1
        while depth:
            depth += {"{": 1, "}": -1}.get(text[end], 0)
            end += 1
        body = text[start + 1:end - 1]
        if prelude.startswith("@") and not prelude.startswith("@keyframes"):
            out += _blocks(body, prelude)
        else:
            out.append((outer, prelude, body))
        i = end
    return out


def _pages() -> dict[str, list[str]]:
    """Each page drawn with the interface's sheets, and the sheets it has, in order."""
    pages = {name: SHEET.findall((WELCOME / name).read_text(encoding="utf-8")) for name in ("app.html", "pet.html", "pill.html")}
    pages["sign-in result"] = SHEET.findall(signin.result_page("en", "Signed in", "<p>Done</p>", False))
    preview = look.page("deck", {"slides": []})
    pages["office preview"] = [path.relative_to(WELCOME).as_posix() for path in sorted(WELCOME.rglob("*.css"))
                               if path.read_text(encoding="utf-8") in preview]
    return pages


def _keyframes(sheets: list[str]) -> dict[str, str]:
    return {prelude.split()[1]: " ".join(COMMENT.sub("", body).split())
            for name in sheets for _, prelude, body in _blocks((WELCOME / name).read_text(encoding="utf-8"))
            if prelude.startswith("@keyframes")}


def test_every_animation_names_keyframes_its_page_defines():
    # A name no sheet of the page defines runs nothing, silently.
    missing = []
    for page, sheets in _pages().items():
        defined = _keyframes(sheets)
        for name in sheets:
            for _, prelude, body in _blocks((WELCOME / name).read_text(encoding="utf-8")):
                for value in re.findall(r"animation(?:-name)?\s*:\s*([^;]+)", COMMENT.sub("", body)):
                    words = re.sub(r"[\w-]+\([^()]*\)", " ", value).replace(",", " ").split()
                    named = [w for w in words if w not in TIMING and not re.match(r"[\d.]", w)]
                    missing += [f"{page}: {name} {prelude} {word}" for word in named if word not in defined]
    assert missing == []


def test_no_two_keyframes_of_a_page_run_the_same_frames():
    twins = []
    for page, sheets in _pages().items():
        names = {}
        for name, frames in _keyframes(sheets).items():
            names.setdefault(frames, []).append(name)
        twins += [f"{page}: {' = '.join(found)}" for found in names.values()
                  if len([name for name in found if name not in TWINS]) > 1]
    assert twins == []


def test_every_custom_property_a_sheet_defines_is_read_and_every_one_it_reads_is_defined():
    """Read by a var() of some sheet, or by name from a script or the Python that draws with it; defined by a sheet or a
    script."""
    defined, read, drawn, scripts = set(), set(), set(), set()
    for path in (STATIC.parent).rglob("*"):
        if path.suffix not in {".css", ".js", ".html", ".py"} or "vendor" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".css":
            defined |= set(re.findall(r"(--[\w-]+)\s*:", COMMENT.sub("", text)))
            drawn |= set(re.findall(r"var\(\s*(--[\w-]+)\s*\)", COMMENT.sub("", text)))
            text = re.sub(r"--[\w-]+\s*:", "", text)
        else:
            scripts |= set(re.findall(r"--[\w-]+", text))
        read |= set(re.findall(r"--[\w-]+", text))
    assert sorted(defined - read) == []
    assert sorted(drawn - defined - scripts) == []


def test_the_shared_controls_name_a_colour_by_its_token_or_say_why():
    """controls.css draws every page's controls in light and dark: a literal colour there stays the same in both, so
    its rule says why."""
    literal = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(")
    unsaid = [prelude for _, prelude, body in _blocks((WELCOME / "controls.css").read_text(encoding="utf-8"))
              if literal.search(re.sub(r"url\([^)]*\)", "", COMMENT.sub("", body))) and not COMMENT.search(body)]
    assert unsaid == []
