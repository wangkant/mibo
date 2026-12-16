"""Where an address in a message ends, on the server (given.found) as on the chat page (chattext.js, linkcard.js):
at white space, <>"' or any non-ASCII punctuation, separator or control, linkify-it's rule; letters of any script
stay in the path. One table, address_ends.json, is run on both sides (the page's side:
tests/interface/scripts/test_chat_formats.py)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from mibo.safety import given

ROOT = Path(__file__).resolve().parents[3]
TABLE = json.loads((Path(__file__).with_name("address_ends.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", TABLE, ids=[case["text"] for case in TABLE])
def test_the_server_ends_an_address_where_the_page_does(case):
    assert given.found(case["text"]) == case["addresses"]


def test_the_chat_text_and_the_link_cards_find_addresses_by_one_expression():
    def expression(name: str) -> str:
        source = (ROOT / "mibo" / "static" / "welcome" / name).read_text(encoding="utf-8")
        (found,) = re.findall(r"const URL_RE = (.+);", source)
        return found

    assert expression("chattext.js") == expression("linkcard.js")


def test_an_address_cut_by_punctuation_leaves_the_bare_host_after_it_found():
    assert given.found("https://a.example/x，www.wikipedia.org/wiki/Tide") == [
        "https://a.example/x", "www.wikipedia.org/wiki/Tide"]
