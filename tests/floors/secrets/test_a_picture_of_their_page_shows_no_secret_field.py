"""A picture of a page of the person's own browser holds nothing that is theirs alone (desk/page.py PageView.picture): a
password field, one whose words make it secret (a card number, a code) and a payment, sign-in or bot-check frame are painted
over before the picture leaves, as Mibo's in-app browser did before 0.6.0. Everything to cover is red; a red field that is no secret
shows that the picture still shows red."""
from __future__ import annotations

import base64
import io
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from harness.theirpage import Element, Hands
from PIL import Image

RED = (255, 0, 0)


def test_secret_fields_and_the_persons_own_frames_are_painted_over_and_nothing_else(monkeypatch, tmp_path):
    shown = {"Password": (20, 100, 200, 40), "Card number": (20, 160, 200, 40), "City": (20, 220, 200, 40)}
    frame = (20, 300, 300, 100)
    hands = Hands(monkeypatch, tmp_path, "https://shop.example.com/pay", *(
        Element("textbox", name, secret=name == "Password", rect=rect) for name, rect in shown.items()),
        Element("document", "Card", Element("textbox", "CVC", rect=(30, 310, 100, 30)), value="https://js.stripe.com/v3/card", rect=frame))
    window = Image.new("RGB", (1000, 700), "white")
    for rect in (*shown.values(), frame):
        window.paste(RED, (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3]))
    hands.page.view.pictured = lambda: (window.copy(), (0, 0))
    hands.page.view.shell.doc.rect = (0, 0, 1000, 700)

    def taken(**how):
        return Image.open(io.BytesIO(base64.b64decode(hands.page.view.picture(**how)))).convert("RGB")

    def red(picture, rect) -> int:
        part = picture.crop((rect[0] + 4, rect[1] + 4, rect[0] + rect[2] - 4, rect[1] + rect[3] - 4))
        return sum(r > 180 and g < 60 and b < 60 for r, g, b in part.get_flattened_data())
    # As the model gets it, and as a question about the city field shows it to the person: a line round that alone, no ids.
    for picture in (taken(), taken(ring=shown["City"])):
        assert red(picture, shown["City"]) > 3000 and not any(red(picture, rect) for rect in (shown["Password"], shown["Card number"], frame))
    left, top, wide, high = shown["City"]
    assert all(b > 150 and r < 90 for r, _, b in (picture.getpixel(at) for at in ((left - 4, top + 20), (left + wide + 3, top + 20), (left + 90, top + high + 3))))
    assert not any(r > 200 and 60 < g < 130 and b < 60 for r, g, b in picture.get_flattened_data())
    assert "CVC" not in hands.look["state"] and "js.stripe.com" in hands.look["state"]
