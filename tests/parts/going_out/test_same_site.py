"""One same-site rule, the public suffix list's (situation.site_of): two owners' hosts under a shared domain
(alice.github.io, bob.github.io) are two sites wherever the app asks whether pages are of one site; an ordinary
site's sub-domains are still that site."""
from __future__ import annotations

import pytest

from mibo.feed import reactions as feed
from mibo.safety import crossing
from mibo.store import situation
from mibo.web import gate


@pytest.mark.parametrize(("address", "site"), [
    ("https://alice.github.io/a", "alice.github.io"), ("https://bob.github.io/", "bob.github.io"),
    ("https://www.example.com/a", "example.com"), ("https://news.example.com/b", "example.com")])
def test_each_owner_on_a_shared_host_is_a_site_of_its_own(address, site):
    assert gate.site_of(address) == site


def test_what_a_site_made_itself_is_that_sites_too():
    """As the site beside the chat and in what a gate is told."""
    invoice = "blob:https://bills.shop.example/0c1"
    assert situation.host_of(invoice) == gate.host_of(invoice) == crossing.beside_of(invoice) == "bills.shop.example"


def test_a_shop_is_an_errand_on_any_of_its_hosts():
    assert feed.errand("https://item.jd.com/100.html")
    assert feed.errand("https://www.amazon.co.uk/dp/B01?ref=x")
    assert not feed.errand("https://news.example.com/story/1")
