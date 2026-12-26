"""An SVG a reply gives is a picture and nothing more, whoever drew it (shell/pictures.py). One that would draw shapes
without end, by elements that name one another, by entities or by depth, is not drawn at all, however it spells it; the
answer that holds one lets no script of it run and nothing be fetched, wherever it is opened. What a browser makes of a
hostile one in the reply is in interface/scripts/test_a_drawing_in_the_reply.py."""
from __future__ import annotations

import base64

import pytest
from harness.folders import granted
from harness.model import call, say

SVG = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"'


def drawing(inside: str) -> str:
    return f'<svg {SVG} viewBox="0 0 400 300" width="400" height="300">{inside}</svg>'


def tower(link, levels: int = 30) -> str:
    """Thirty shapes, each made of the one before twice: a billion drawn."""
    held = "".join(f'<g id="l{n}">{link(n - 1)}{link(n - 1)}</g>' for n in range(1, levels))
    return drawing(f'<defs><g id="l0"><rect width="9" height="9"/></g>{held}</defs><use href="#l{levels - 1}"/>')


def layers(kind: str, refer: str, sheet: str = "") -> str:
    def holding(n: int) -> str:
        return f"<rect class='c{n}' width='400' height='300' {refer.format(n - 1)}/>"
    held = "".join(f"<{kind} id='m{n}' width='1' height='1'>{holding(n) * 4}</{kind}>" for n in range(1, 16))
    return drawing(f"<style>{sheet}</style><{kind} id='m0'><rect width='9' height='9'/></{kind}>{held}"
                   f"<rect width='400' height='300' {refer.format(15)}/>")


ENTITIES = "".join(f'<!ENTITY e{n} "{f"&e{n - 1};" * 10}">' for n in range(1, 10))
USED = tower(lambda n: f'<use href="#l{n}"/>')
HELD = base64.b64encode(USED.encode()).decode()
ENDLESS = {
    "use": USED,
    "the older use": tower(lambda n: f'<use xlink:href="#l{n}"/>'),
    "a name written in percents": tower(lambda n: f'<use href="#%6C{n}"/>'),
    "a name with a line break in it": tower(lambda n: f'<use href="&#10;#&#9;l{n}"/>'),
    "a name set later": tower(lambda n: f'<use href="#no"><set attributeName="href" to="#l{n}"/></use>'),
    "one another": drawing("".join(f'<g id="g{n}">' + "".join(f'<use href="#g{k}"/>' for k in range(12) if k != n) + "</g>"
                                   for n in range(12))),
    "masks": layers("mask", 'mask="url(#m{0})"'),
    "masks by a style": layers("mask", "style='mask:URL( &quot;#m{0}&quot; )'"),
    "masks by a sheet": layers("mask", "", "".join(f".c{n}{{m\\61sk:url(#m{n - 1})}}" for n in range(1, 16))
                               + "svg>rect{mask:url(#m15)}"),
    "patterns": layers("pattern", 'fill="url(#m{0})"'),
    "a drawing in it": drawing(f'<image href="data:image/svg+xml;base64,{HELD}" width="9" height="9"/>'),
    "a drawing in its sheet": drawing("<style>rect{mask-image:url('data:image/svg+xml,<svg/>')}</style><rect/>"),
    "entities": f'<!DOCTYPE svg [<!ENTITY e0 "ha">{ENTITIES}]>' + drawing("<text>&e9;</text>"),
    "depth": drawing("<g>" * 5000 + "</g>" * 5000),
    "number": drawing("<circle r='2'/>" * 120_000),
    "filters": drawing("<filter id='f'>" + "<feTurbulence numOctaves='99999'/>" * 40 + "</filter><rect filter='url(#f)'/>"),
}


def _given(app, turn, folder, *names: str):
    turn("Draw it", call("present_files", paths=list(names), folder=str(folder)), say("Here it is."))


@pytest.fixture
def folder(app, tmp_path):
    place = tmp_path / "work"
    place.mkdir()
    return granted(app, place)


def test_a_drawing_without_end_is_never_drawn(app, turn, folder):
    names = [f"{n}.svg" for n in range(len(ENDLESS))]
    for name, text in zip(names, ENDLESS.values(), strict=True):
        (folder / name).write_text(text, encoding="utf-8")
    (folder / "plain.svg").write_text(drawing("<rect width='400' height='300' fill='teal'/>"), encoding="utf-8")
    _given(app, turn, folder, *names, "plain.svg")
    name = next((app.home / "library" / "turns").glob("*.json")).stem
    listed = app.get(f"/api/shell/made/list?turn={name}").json()["files"]
    assert {what: (row.get("unseen"), row.get("picture")) for what, row in zip(ENDLESS, listed, strict=False)} == (
        dict.fromkeys(ENDLESS, ("large", None)))
    assert listed[-1]["picture"]["svg"] is True
    for n in range(len(ENDLESS)):
        assert app.get(f"/api/shell/made/picture?turn={name}&n={n}").status_code == 404
    drawn = app.get(f"/api/shell/made/picture?turn={name}&n={len(ENDLESS)}")
    assert drawn.headers["content-type"].startswith("image/svg+xml") and drawn.headers["x-content-type-options"] == "nosniff"
    policy = drawn.headers["content-security-policy"].split("; ")
    assert policy[:2] == ["sandbox", "default-src 'none'"] and not any("http" in rule or "script" in rule for rule in policy)
