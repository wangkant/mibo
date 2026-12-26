"""A picture a turn made (shell/pictures.py): the reply is told how large it is before it is loaded, and which cannot be
seen and why; an SVG written comes back to the model as it looks, one that is no drawing with what is wrong; and the model
is told that the person sees a picture itself. A file the turn both changed and gave is told of once."""
from __future__ import annotations

import asyncio
import base64
import io
import os

import pytest
from harness.model import call, say
from harness.page import measured
from PIL import Image

from mibo.shell import made, office, pictures
from mibo.shell.office import look
from mibo.web import installed_browser

# The drawing itself, taken before every test's stand-in draws nothing (conftest.py).
DRAW = look.pictures
SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 40"><title>A  red\n sun</title><circle r="9" fill="red"/></svg>'
BROKEN = '<svg xmlns="http://www.w3.org/2000/svg"><g></svg>'


def _picture(kind: str, size=(60, 40), **saved) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, "teal").save(out, kind, **saved)
    return out.getvalue()


def _head(rest: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" {rest}/>'


@pytest.mark.parametrize("text, size", [
    (_head('width="300" height="200"'), (300, 200)), (_head('width="2in" height="72pt"'), (192, 96)),
    (_head('viewBox="0 0 80 40"'), (80, 40)), (_head('width="160" viewBox="0,0,80,40"'), (160, 80)),
    (_head('width="100%" height="100%" viewBox="0 0 80 40"'), (80, 40)), (_head(""), (300, 150)),
    (_head('width="1e999" viewBox="0 0 inf nan"'), (1e6, 150))])
def test_a_drawing_is_as_large_as_a_browser_has_it(tmp_path, text, size):
    path = tmp_path / "a.svg"
    path.write_text(text, encoding="utf-8")
    shown = pictures.measured(str(path))
    assert (shown["w"], shown["h"]) == size and shown["svg"] is True


def test_a_picture_is_told_by_its_bytes_upright_and_one_that_cannot_be_seen_by_why(tmp_path):
    turned = Image.Exif()
    turned[0x0112] = 6
    for name, data in (("a.png", _picture("PNG")), ("b.jpg", _picture("JPEG", exif=turned)), ("c.bin", _picture("GIF")),
                       ("d.webp", _picture("WEBP")), ("e.png", b"no picture"), ("f.svg", BROKEN.encode()),
                       ("g.svg", b"<html></html>"), ("h.txt", SVG.encode()), ("i.svg", SVG.encode("utf-16"))):
        (tmp_path / name).write_bytes(data)
    seen = {name.name: pictures.seen(str(name), name.name) for name in tmp_path.iterdir()}
    size = {"w": 60, "h": 40}
    assert seen == {"a.png": {"picture": size}, "b.jpg": {"picture": {"w": 40, "h": 60}}, "c.bin": {"picture": size},
                    "d.webp": {"picture": size}, "e.png": {"unseen": "broken"}, "f.svg": {"unseen": "broken"},
                    "g.svg": {"unseen": "broken"}, "h.txt": {},
                    "i.svg": {"picture": {"w": 80, "h": 40, "svg": True, "title": "A red sun"}}}
    assert "line 1" in pictures.fault(str(tmp_path / "f.svg")) and pictures.fault(str(tmp_path / "a.png")) == ""


def test_a_deck_and_a_document_give_their_first_page_and_no_other_file_does(tmp_path):
    deck, document, text = tmp_path / "a.pptx", tmp_path / "b.docx", tmp_path / "c.txt"
    deck.write_bytes(office.make(".pptx", "# One\n- a\n\n# Two\n- b\n"))
    document.write_bytes(office.make(".docx", "# Plan\n\n" + "A line.\n\n" * 200))
    text.write_text("plain", encoding="utf-8")
    first = made.first(str(deck), deck.name)
    # A deck's first slide is drawn from the deck itself, in the frame its panel uses (tests/interface/scripts/test_pictures_in_a_reply.py).
    assert first == {"shows": "deck", "preview": {}} and made.deck(str(deck)) == deck.read_bytes()
    assert len(made.first(str(document), document.name)["preview"]["blocks"]) == made.FIRST_BLOCKS
    assert made.first(str(text), text.name) == {}


def test_the_model_is_told_what_the_person_sees_and_a_lone_drawing_is_given_for_it(app, turn):
    good, bad = call("write_file", path="sun.svg", content=SVG), call("write_file", path="moon.svg", content=BROKEN)
    done = turn("Draw a sun and a moon", good, bad, call("present_files", paths=["sun.svg", "moon.svg"]), say("Done."))
    told = done.result_of(done.calls()[2]["id"])
    assert "moon.svg cannot be seen as a picture there: " in told and "they see each picture itself there" in told
    done = turn("Draw only the sun", call("write_file", path="again.svg", content=SVG), say("Here it is."))
    name = next(step["what"] for step in done.trace if step.get("tool") == "presented")
    listed = app.get(f"/api/shell/made/list?turn={name}").json()["files"]
    assert [(file["name"], file["picture"]["w"]) for file in listed] == [("again.svg", 80)]
    # The turn changed nothing but what it gave: one line tells of both.
    view = app.get(f"/api/shell/changes?turn={name}").json()
    assert view["given"] is True and [item["chat"] for item in view["items"]] == [True]


def test_a_file_changed_and_not_given_is_told_of_by_itself(app, turn):
    done = turn("Draw it and note it", call("write_file", path="sun.svg", content=SVG),
                call("write_file", path="notes.txt", content="drawn"), call("present_files", paths=["sun.svg"]), say("Done."))
    name = next(step["what"] for step in done.trace if step.get("tool") == "changes")
    assert app.get(f"/api/shell/changes?turn={name}").json()["given"] is False


@pytest.mark.browser
def test_a_drawing_written_comes_back_as_it_looks_and_a_broken_one_with_what_is_wrong(app, turn, monkeypatch, tmp_path):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    monkeypatch.setattr(look, "pictures", DRAW)
    # Pictures are drawn only for a model that can look at them.
    measured(app, pictures="yes")
    done = turn("Draw it", call("write_file", path="sun.svg", content=SVG),
                call("write_file", path="moon.svg", content=BROKEN), say("Done."))
    drawn, broken = (done.result_of(one["id"]) for one in done.calls())
    assert "Pictures of it as the app shows it follow" in drawn
    assert "It could not be drawn to look at, and they could not see it either: " in broken and "line 1" in broken
    path = tmp_path / "sun.svg"
    path.write_text(SVG, encoding="utf-8")
    shots = asyncio.run(DRAW(app.home, os.fspath(path)))
    image = Image.open(io.BytesIO(base64.b64decode(shots[0]))).convert("RGB")
    # The sun in the corner of an otherwise white picture.
    assert len(shots) == 1 and image.getpixel((40, 40))[0] > 200 > 90 > image.getpixel((40, 40))[1]
    assert min(image.getpixel((image.width - 60, image.height - 40))) > 240
