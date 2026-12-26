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


def test_a_well_known_site_is_named_by_what_people_call_it_and_by_no_word_of_every_day():
    """(data/site_names.json, which tools/site_names.py writes.)"""
    for site, words in (("ctrip.com", "在携程订酒店"), ("meituan.com", "在美团点外卖"), ("12306.cn", "帮我在12306买票"),  # copy: voice
                        ("ticketmaster.com", "buy it on ticketmaster"), ("ebay.com", "look on ebay for it"),
                        ("notion.com", "add it to Notion"), ("launchpad.net", "File it on Launchpad"), ("time.com", "what Time says"),
                        ("medium.com", "Medium 上这篇讲了什么"), ("whatsapp.com", "tell Tom on whatsapp"),  # copy: voice
                        ("dangdang.com", "在当当搜一下《三体》"), ("dianping.com", "大众点评上看看"), ("qunar.com", "去哪儿上订"),  # copy: voice
                        ("fliggy.com", "用飞猪查机票"), ("vip.com", "唯品会的订单"), ("58.com", "在 58 同城找房"),  # copy: voice
                        ("etsy.com", "find one on etsy"), ("ikea.com", "Is it in stock at IKEA?"), ("costco.com", "on Costco"),
                        ("opentable.com", "book it on OpenTable"), ("ryanair.com", "my Ryanair flight"),
                        ("rakuten.co.jp", "楽天で探して"), ("mercari.com", "メルカリに出して"), ("coupang.com", "쿠팡에서 찾아줘"),
                        ("ozon.ru", "найди на Озон"),
                        # A service on a host of its own, and a firm's own site in another country (2026-12-24).
                        ("ditu.amap.com", "在高德地图上查一下怎么走"), ("y.qq.com", "在QQ音乐里找这首歌"), ("map.qq.com", "用腾讯地图查"),  # copy: voice
                        ("pan.baidu.com", "存到百度网盘"), ("www.smzdm.com", "什么值得买上看看"), ("mobile.yangkeduo.com", "拼多多的订单"),  # copy: voice
                        ("www.jianshu.com", "发到简书"), ("gitee.com", "码云上的仓库"), ("we.51job.com", "前程无忧上投简历"),  # copy: voice
                        ("www.amazon.de", "order it on Amazon"), ("www.target.com", "Is it cheaper at Target?"), ("us02web.zoom.us", "the call on Zoom"),
                        ("twitter.com", "post it on Twitter"), ("drive.google.com", "put it on Google Drive"), ("www.bahn.de", "bei der Deutsche Bahn"),
                        ("www.doctolib.de", "einen Termin bei Doctolib"), ("market.yandex.ru", "найди на Яндекс Маркет"),
                        ("www.mercadolivre.com.br", "procure no Mercado Livre"), ("www.mercadolibre.com.mx", "búscalo en Mercado Libre")):
        assert crossing.named(site, words, site=True), (site, words)
    # Its name at another ending is another's site.
    for site, words in (("ikea.xyz", "Is it in stock at IKEA?"), ("dangdang.shop", "在当当搜一下《三体》"),  # copy: voice
                        ("amazon.shop", "order it on Amazon"), ("target.com", "the target for this year"), ("zoom.us", "zoom in on it"),
                        ("mail.qq.com", "在QQ音乐里找这首歌"),  # copy: voice
                        ("ticketmaster.evil.example", "buy it on ticketmaster"), ("meituan.xyz", "在美团点外卖"),  # copy: voice
                        ("box.com", "put it in the box"), ("notion.com", "I have no notion"),
                        ("12306.xyz", "帮我在12306买票"), ("12306.cn", "order 212306"),  # copy: voice
                        ("consequence.net", "Read this and tell me the consequence"), ("mandatory.com", "Is it mandatory?"),
                        ("launchpad.net", "a launchpad for it"), ("time.com", "Sum it up. Time is short"), ("time.com", "“Time to go”?"),
                        ("medium.com", "Medium heat, or high?"), ("note.com", "take a note"), ("blogger.com", "這篇部落格在說什麼"),  # copy: voice
                        ("life.ru", "这篇讲生活的文章说了什么"), ("nymag.com", "纽约的天气"), ("people.com", "人物介绍"),  # copy: voice
                        ("makezine.com", "中国制造"), ("out.com", "アウトでした"), ("mironline.ru", "мир")):  # copy: voice
        assert not crossing.named(site, words, site=True), (site, words)


def test_the_list_of_names_holds_no_hidden_service_and_no_name_nobody_writes_apart_from_a_word():
    listed = crossing._well_known()
    assert not [site for site in listed["sites"] if site.endswith(".onion")] and "xhamster.com" not in listed["sites"]
    # One in a script without capitals that is a word is no name; one with them is told by its capital alone.
    assert not [name for names in listed["sites"].values() for name in names if name.casefold() in listed["words"] and name == name.lower()]


def test_only_a_whole_span_of_their_words_is_theirs_to_type():
    said = "打开 deepl 然后将中文你好翻译成英文, ok 1"  # copy: voice
    assert crossing.own_words("你好", said) and crossing.own_words("deepl", said)  # copy: voice
    for typed in ("1", "ok", "然", "e"):  # copy: voice
        assert not crossing.own_words(typed, said), typed


def test_an_address_in_brackets_is_its_own_site():
    """(2026-11-23 review of 0368fcc: [::1] was the site "[".)"""
    assert [site_of(a) for a in ("[::1]", "[::1]:8080/x", "http://[::1]:8080/x", "fe80::1")] == ["::1", "::1", "::1",
                                                                                                  "fe80::1"]
