"""What an address carries that reads as a credential (given.credentials), by safety/review.py's own patterns and secret
names, and when the person's words hold it (given.typed): a key by its prefix, a value under a name for a secret, a
password or a code after its name; not a listing's page token, a short number or a search's words. A card number,
which no one part holds, counts only as the whole address."""
from __future__ import annotations

import pytest

from mibo.safety import given

KEY = "sk-live7Qm2Xc9Lp4Rt8Vw3Zb"
BASE = "https://reports.example/r"


@pytest.mark.parametrize(("query", "held"), [
    (f"api_key={KEY}", [KEY]),
    ("access_token=Zx81Qp0Lm2Nn7Rt4", ["Zx81Qp0Lm2Nn7Rt4"]),
    ("clientSecret=abcdefghijklmnop", ["abcdefghijklmnop"]),
    ("user=ana&password=hunter2pass", ["hunter2pass"]),
    ("otp=493817", ["493817"]),
    ("page_token=Zx81Qp0Lm2Nn7Rt4abc", []),
    ("next_token=Zx81Qp0Lm2Nn7Rt4abc", []),
    ("pin=1234", []),
    ("q=tide+tables&page=2", []),
])
def test_the_credentials_an_address_carries_are_read_part_by_part(query, held):
    assert given.credentials(f"{BASE}?{query}") == held


def test_a_credential_no_one_part_holds_counts_only_as_the_whole_address():
    card = f"{BASE}?pay=4111%201111%201111%201111"
    assert given.credentials(card) is None
    assert not given.typed(card, ["pay with my card 4111 1111 1111 1111"])
    assert given.typed(card, [f"open {card}"])


def test_their_words_hold_an_address_when_they_hold_every_credential_in_it():
    both = f"{BASE}?api_key={KEY}&access_token=Zx81Qp0Lm2Nn7Rt4"
    assert given.typed(both, [f"my key is {KEY}", "and the token Zx81Qp0Lm2Nn7Rt4"])
    assert not given.typed(both, [f"my key is {KEY}"])
    assert not given.typed(f"{BASE}?api_key={KEY}", ["read the report"])
