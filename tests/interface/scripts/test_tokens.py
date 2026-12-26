"""The design tokens as one sheet (tokens.css): custom properties alone, linked before any other sheet wherever the
app's sheets are, the shared controls (controls.css) right after it on the app's page, and the window's own copies of
its canvas and the card's corner equal to it."""
from __future__ import annotations

import re
from pathlib import Path

import mibo
from mibo.panels import signin
from mibo.shell.office import look
from mibo.window import pet

STATIC = Path(mibo.__file__).parent / "static" / "welcome"
TOKENS = (STATIC / "tokens.css").read_text(encoding="utf-8")
DARK = "@media (prefers-color-scheme: dark)"
SHEET = re.compile(r'<link rel="stylesheet" href="/assets/([\w./-]+\.css)"')


def _rules(text: str, media: str = "") -> list[tuple[str, str, dict]]:
    """(the @media it sits in, selector, {property: value}) of each rule, comments left out."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    out = []
    while text.strip():
        head, _, rest = text.partition("{")
        if head.strip().startswith("@"):
            depth, end = 1, 0
            while depth:
                depth += {"{": 1, "}": -1}.get(rest[end], 0)
                end += 1
            out += _rules(rest[:end - 1], head.strip())
            text = rest[end:]
            continue
        body, _, text = rest.partition("}")
        pairs = (part.split(":", 1) for part in body.split(";") if part.strip())
        out.append((media, head.strip(), {name.strip(): " ".join(value.split()) for name, value in pairs}))
    return out


def _token(name: str, dark: bool) -> str:
    """A token's value on the page's root in light or dark, its var() references followed."""
    values = {}
    for media, selector, found in _rules(TOKENS):
        if (selector == ":root" and not media) or (dark and media == DARK):
            values.update(found)
    return re.sub(r"var\((--[\w-]+)\)", lambda m: _token(m.group(1), dark), values[name])


def test_the_sheet_declares_custom_properties_alone():
    # A root declaration here would reach the pet's window, transparent over the desktop.
    written = [f"{selector} {name}" for _, selector, found in _rules(TOKENS) for name in found
               if not name.startswith("--")]
    assert written == []


def test_every_page_links_the_tokens_before_its_other_sheets():
    pages = {name: (STATIC / name).read_text(encoding="utf-8") for name in ("app.html", "pet.html", "pill.html")}
    pages["sign-in result"] = signin.result_page("en", "Signed in", "<p>Done</p>", False)
    assert {name: SHEET.findall(text)[0] for name, text in pages.items()} == dict.fromkeys(pages, "tokens.css")
    # The shared controls come second on the app's page and the pill's; the pet and the sign-in result draw none of them.
    assert {name: SHEET.findall(text)[1] for name, text in pages.items()} == {
        "app.html": "controls.css", "pill.html": "controls.css", "pet.html": "pet.css", "sign-in result": "signin.css"}
    assert {name: SHEET.findall(text).count("controls.css") for name, text in pages.items()} == {
        "app.html": 1, "pill.html": 1, "pet.html": 0, "sign-in result": 0}
    preview = look.page("pages", {"blocks": []})
    controls, app = ((STATIC / name).read_text(encoding="utf-8") for name in ("controls.css", "app.css"))
    assert TOKENS in preview and preview.index(TOKENS) < preview.index(controls) < preview.index(app)


def test_a_mac_draws_latin_and_code_in_its_own_faces_before_its_chinese_ones():
    """Each Han font a Mac has draws Latin too, in proportional letters: a system face must come before it. The names
    are ones neither Windows nor Linux has, and on Windows Segoe UI comes first."""
    faces = {name: re.findall(r'"[^"]+"|[\w-]+', _token(name, dark=False)) for name in ("--pa-font", "--pa-font-title",
                                                                                      "--pa-font-mono")}
    for name, own, before in (("--pa-font", "-apple-system", '"Segoe UI"'), ("--pa-font-title", "-apple-system", '"Segoe UI"'),
                              ("--pa-font-mono", "Menlo", "Consolas")):
        assert faces[name].index(before) < faces[name].index(own) < faces[name].index('"Microsoft YaHei UI"') \
            < faces[name].index('"PingFang SC"')
    # A title's Medium, which YaHei has not, before it.
    title = faces["--pa-font-title"]
    assert title.index("-apple-system") < title.index('"Noto Sans SC"') < title.index('"Microsoft YaHei UI"')


def test_the_pet_draws_the_card_corner_of_the_tokens():
    assert _token("--pa-card-radius", dark=False) == _token("--pa-card-radius", dark=True) == f"{pet.CARD_RADIUS}px"

