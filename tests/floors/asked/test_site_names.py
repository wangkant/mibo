"""A site is what the person and the public list of domains say it is (situation.site_of, crossing.named): a host
shared by many owners' sites (github.io, vercel.app) is one site per owner; a site is named by its host or a name the
app knows for it as whole words, never by a few letters inside other words; and only a whole span of the person's own
words is theirs to type. (2026-11-23 review of 8b57f6f: alice.github.io and bob.github.io were one site; "translate
this" named ate.xyz, "go translate" named go.dev, "open deepl translate" named deepl.xyz; typing "1" counted as the person's
words.)"""
from __future__ import annotations

import pytest

from mibo import crossing
from mibo.situation import site_of

SHARED = ("github.io", "vercel.app", "pages.dev", "herokuapp.com", "appspot.com", "azurewebsites.net", "netlify.app",
          "blogspot.com", "s3.amazonaws.com")


@pytest.mark.parametrize("suffix", SHARED)
def test_each_owner_on_a_shared_host_is_a_site_of_its_own(suffix):
    assert site_of(f"https://alice.{suffix}/") != site_of(f"https://bob.{suffix}/")
    assert site_of(f"https://www.alice.{suffix}/x") == site_of(f"https://alice.{suffix}/")


def test_the_public_suffix_list_ships_whole_with_its_private_section_and_its_rules_hold():
    from mibo.situation import SUFFIXES
    text = SUFFIXES.read_text(encoding="utf-8")
    assert "// VERSION:" in text and "===BEGIN ICANN DOMAINS===" in text and "===BEGIN PRIVATE DOMAINS===" in text
    # A plain rule, a wildcard and its exception.
    assert site_of("https://news.bbc.co.uk/") == "bbc.co.uk"
    assert site_of("https://shop.a.b.ck/") == "a.b.ck" and site_of("https://x.www.ck/") == "www.ck"


def test_a_site_is_named_by_whole_words_only():
    for site, words in (("ate.xyz", "translate this"), ("lat.top", "translate this"), ("go.dev", "go translate"),
                        ("deepl.xyz", "打开deepl翻译")):  # copy: voice
        assert not crossing.named(site, words, site=True), (site, words)
    for words in ("打开deepl然后将中文你好翻译成英文", "去 deepl.com 翻译一下", "open DEEPL"):  # copy: voice
        assert crossing.named("deepl.com", words, site=True), words


def test_only_a_whole_span_of_their_words_is_theirs_to_type():
    said = "打开 deepl 然后将中文你好翻译成英文, ok 1"  # copy: voice
    assert crossing.own_words("你好", said) and crossing.own_words("deepl", said)  # copy: voice
    for typed in ("1", "ok", "然", "e"):  # copy: voice
        assert not crossing.own_words(typed, said), typed


def test_an_address_in_brackets_is_its_own_site():
    """(2026-11-23 review of 0368fcc: [::1] was the site "[".)"""
    assert [site_of(a) for a in ("[::1]", "[::1]:8080/x", "http://[::1]:8080/x", "fe80::1")] == ["::1", "::1", "::1",
                                                                                                  "fe80::1"]
