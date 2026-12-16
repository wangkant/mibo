"""One same-site rule, the public suffix list's (situation.site_of): two owners' hosts under a shared domain
(alice.github.io, bob.github.io) are two sites wherever the app asks whether pages are of one site; an ordinary
site's sub-domains are still that site."""
from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace

import pytest

from mibo.feed import reactions as feed
from mibo.web import browsed, signin
from mibo.web.tabs import TabError
from mibo.window import signedread, signwatch


def test_the_read_pace_keeps_each_owner_on_a_shared_host_apart(tmp_path):
    pace = browsed.Pace(tmp_path, clock=lambda: 1000.0)
    pace.done("https://alice.github.io/a", wall="check")
    pace.done("https://www.example.com/a")
    pace.done("https://news.example.com/b")
    assert set(pace.walls()) == {"alice.github.io"}
    assert sorted(site for _, site in pace.counts) == ["alice.github.io", "example.com"]
    assert pace.counts[next(k for k in pace.counts if k[1] == "example.com")] == 2


@pytest.mark.parametrize("address", ["https:evil.example/x", "https:/evil.example/x", "http:accounts.example/x",
                                     "https://", "ftp://files.example/x", ""])
def test_an_address_with_no_host_is_not_read(tmp_path, address):
    assert browsed.Pace(tmp_path, clock=lambda: 1000.0).refuse(address) == "not_web"


def test_forgetting_one_owner_s_wall_leaves_the_other_s(tmp_path):
    pace = browsed.Pace(tmp_path)
    pace.done("https://alice.github.io/", wall="check")
    pace.done("https://bob.github.io/", wall="check")
    signin.forget_wall(tmp_path, "https://alice.github.io/x")
    assert set(json.loads(pace.path.read_text(encoding="utf-8"))) == {"bob.github.io"}


def _hidden(url: str) -> signedread._Hidden:
    return signedread._Hidden(SimpleNamespace(ui=lambda work: None), url)


def test_a_read_with_their_session_stays_on_its_owner_s_host():
    hidden = _hidden("https://alice.github.io/notes")
    with pytest.raises(TabError):
        hidden.goto("https://bob.github.io/")
    args = SimpleNamespace(Uri="https://bob.github.io/", Cancel=False)
    hidden._starting(None, args)
    assert args.Cancel and hidden.left == "https://bob.github.io/"
    blocked = []
    request = SimpleNamespace(Request=SimpleNamespace(Uri="https://bob.github.io/x.js", Method="GET"), Response=None)
    hidden._requested(SimpleNamespace(Environment=SimpleNamespace(
        CreateWebResourceResponse=lambda *a: blocked.append(a) or "403")), request)
    assert blocked and request.Response == "403"


def test_a_read_with_their_session_goes_across_an_ordinary_site_s_hosts():
    hidden = _hidden("https://www.example.com/")
    args = SimpleNamespace(Uri="https://news.example.com/today", Cancel=False)
    hidden._starting(None, args)
    assert not args.Cancel and not hidden.left
    request = SimpleNamespace(Request=SimpleNamespace(Uri="https://cdn.example.com/x.js", Method="GET"),
                              Response=None)
    hidden._requested(None, request)
    assert request.Response is None


def test_signing_out_of_one_owner_s_page_keeps_another_owner_s_cookies(monkeypatch):
    cookies = [{"name": "a", "domain": ".alice.github.io"}, {"name": "b", "domain": "bob.github.io"},
               {"name": "c", "domain": ".www.alice.github.io"}]
    deleted = []

    def cdp(method, params):
        if method == "Storage.getCookies":
            return {"cookies": cookies}
        if method == "Network.deleteCookies":
            deleted.append(params["name"])
        return {}

    @contextlib.contextmanager
    def page(self):
        yield cdp, None

    monkeypatch.setattr(signwatch.Profile, "page", page)
    assert signwatch.Profile(None).sign_out("alice.github.io") == 2
    assert sorted(deleted) == ["a", "c"]


def test_a_shop_is_an_errand_on_any_of_its_hosts():
    assert feed.errand("https://item.jd.com/100.html")
    assert feed.errand("https://www.amazon.co.uk/dp/B01?ref=x")
    assert not feed.errand("https://news.example.com/story/1")
