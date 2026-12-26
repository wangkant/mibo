"""A control's name held against what is drawn (see/drawn.py): the cut-outs here are drawn by Pillow in the computer's own
fonts, and no recogniser is asked, so that what is told by drawing the name anew stands on its own."""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw

from mibo.see import drawn
from mibo.see.drawn import OTHER, PART, SAME, SIGN, UNREAD


def button(text: str, font: str = "msyh.ttc", size: int = 15, ground: str = "#2b7", ink: str = "white", rounded: int = 6):
    from PIL import ImageFont
    face = ImageFont.truetype(font, size)
    left, top, right, bottom = face.getbbox(text)
    image = Image.new("RGB", (int(right - left) + 40, int(bottom - top) + 24), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((3, 3, image.width - 4, image.height - 4), rounded, fill=ground)
    draw.text((20 - left, 12 - top), text, font=face, fill=ink)
    return image


@pytest.fixture
def no_reader(monkeypatch):
    monkeypatch.setattr(drawn, "_engines", dict)
    if drawn._face("msyh.ttc") is None:
        pytest.skip("this computer has not the font")


def test_a_name_drawn_in_a_known_font_is_told_with_no_recogniser(no_reader):
    for name in ("\u7acb\u5373\u8d2d\u4e70", "\u53d1\u9001", "\u52a0\u5165\u8d2d\u7269\u888b"):
        assert drawn.compare(button(name), name).found == SAME


def test_other_words_are_never_taken_for_the_name(no_reader):
    for shows, called in (("\u7acb\u5373\u4ed8\u6b3e", "\u67e5\u770b\u8be6\u60c5"), ("\u5220\u9664", "\u53d6\u6d88"), ("\u540c\u610f", "\u62d2\u7edd")):
        assert drawn.compare(button(shows), called).found not in (SAME, PART)


def test_nothing_drawn_is_no_sign(no_reader):
    assert drawn.compare(Image.new("RGB", (90, 30), "#eee"), "Next").found == UNREAD


def test_a_sign_is_told_as_one_and_a_wide_drawing_is_not(no_reader):
    image = Image.new("RGB", (40, 40), "#36c")
    ImageDraw.Draw(image).polygon([(12, 12), (28, 20), (12, 28)], fill="white")
    assert drawn.compare(image, "Send").found == SIGN
    wide = Image.new("RGB", (160, 40), "#36c")
    ImageDraw.Draw(wide).rectangle((12, 14, 148, 26), fill="white")
    assert drawn.compare(wide, "Send").found == UNREAD


@pytest.mark.parametrize("name, words, found", [
    ("Next page", "Next page", SAME), ("Next page", "NEXT PAGE", SAME), ("Next page", "Pay $279.00", OTHER), ("Next page", "Next page $5", OTHER),
    ("Send message to Ana", "Send", PART), ("Unsubscribe", "Subscribe", OTHER), ("Subscribe", "Unsubscribe", OTHER),
    ("Follow", "Unfollow", OTHER), ("Send", "Spend", OTHER), ("Buy now", "Pay now", OTHER), ("\u53d6\u6d88\u5173\u6ce8", "\u5173\u6ce8", OTHER),
    ("Continue to payment", "Continue to pa", PART), ("Request booking", "Request bookng", SAME), ("Next page", "", UNREAD), ("Save", "Sav\u00e9", SAME),
    ("Friday, January 15th, 2027", "15", PART), ("2027\u5e741\u670815\u65e5", "15", PART), ("15. Januar 2027", "15", PART), ("January 15th", "$15", OTHER),
    ("Send", "$end", OTHER), ("Friday, January 15th, 2027", "16", OTHER), ("Room 12", "Pay 12", OTHER), ("Buy 10", "Buy 1O", SAME), ("OK", "No", OTHER), ("\u786e\u8ba4\u9884\u7ea6", "\u786e \u8ba4 \u9884 \u7ea6", SAME), ("\u5173\u6ce8", "\u53d6\u5173", OTHER)])
def test_recognised_words_against_a_name(name, words, found):
    assert drawn.agree(name, words) == found


def test_a_buttons_outline_is_no_part_of_its_words(no_reader):
    from PIL import ImageFont
    image = Image.new("RGB", (59, 29), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((3, 3, 55, 25), 11, outline="#f70")
    draw.text((16, 6), "\u6295\u7968", font=ImageFont.truetype("msyh.ttc", 13), fill="#f70")
    assert drawn.compare(image, "\u6295\u7968").found == SAME
