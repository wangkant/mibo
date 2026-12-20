"""The facts a page declares about itself, checked and typed; the addresses a visitor never reaches by rule; and a
cover made small for the library."""
from __future__ import annotations

import io
import json

from PIL import Image
from roam_standin import picture

from mibo.store.library import PICTURE_MAX_BYTES
from mibo.web import pagefacts


def test_facts_are_checked_and_typed():
    data = {"meta": [["og:title", "  A  title "], ["og:image", "/c.jpg"], ["og:video:duration", "90"], ["bad"]],
            "ld": ["not json", json.dumps({"@type": "Article", "author": "https://x/author", "isAccessibleForFree": True})],
            "title": 5, "text": "line one\n\n\n\nline two"}
    facts = pagefacts.facts_from(data, "https://news.example/a")
    assert facts["title"] == "A title"
    assert facts["picture"] == "https://news.example/c.jpg"
    assert facts["length"] == 90 and facts["kind"] == "article"
    assert facts["author"] == "" and facts["site"] == "news.example"
    assert facts["text"] == "line one\n\nline two" and not facts["paywall"]
    assert pagefacts._seconds("PT1H2M3S") == 3723 and pagefacts._seconds("P") is None
    assert pagefacts.facts_from(None, "https://a.example/")["title"] == ""
    # A platform's video page plays in its official player; its text is the page around the video.
    bili = pagefacts.facts_from({"meta": [["og:title", "T"], ["description", "Real words."],
                                         ["og:site_name", "哔哩哔哩"]], "text": "page chrome"},
                               "https://www.bilibili.com/video/BV1xx411c7mD/")
    assert (bili["title"], bili["description"], bili["site"], bili["text"]) == ("T", "Real words.", "Bilibili", "")
    assert bili["embed"].startswith("https://player.bilibili.com/") and bili["kind"] == "video"


def test_internal_addresses_are_refused_by_rule():
    for host in ("localhost", "127.0.0.1", "10.1.2.3", "192.168.0.1", "169.254.169.254", "::1", "[::1]",
                 "100.64.0.1", "x.localhost", "0.0.0.0"):
        assert not pagefacts.host_ok(host), host
    assert pagefacts.host_ok("example.com") and pagefacts.host_ok("93.184.216.34")


def test_a_small_cover_is_made_and_a_huge_one_skipped():
    made = pagefacts.small_picture(picture(1600, 900))
    with Image.open(io.BytesIO(made)) as shown:
        assert shown.size == (480, 270)
    assert 0 < len(made) <= PICTURE_MAX_BYTES
    assert pagefacts.small_picture(b"not a picture") == b""
