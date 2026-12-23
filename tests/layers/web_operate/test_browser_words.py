"""The browser's words for the person come from the locales in every interface language (panels/browser.py act_of
and the column's lines, opoutside's field lines, opsteps' quoted words), Chinese and English as they read before; the
pane's bar searches Bing by its own query parameters; and the code that drives the page holds no interface text."""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from mibo.panels.browser import address_of
from mibo.safety.asked import ACTS, act_of
from mibo.text import i18n, langs
from mibo.web import gate
from mibo.web.operate import Hands

ROOT = Path(__file__).resolve().parents[3] / "mibo"
# CJK ideographs and their punctuation, and full-width forms.
CJK = re.compile("[\\u3000-\\u303f\\u3400-\\u9fff\\uff00-\\uffef]")


@pytest.mark.parametrize("code", langs.CODES)
def test_every_act_a_card_names_reads_its_words_in_the_interface_language(code):
    for kind in ACTS:
        plain = act_of({"kind": kind, "button": "Send"}, code)
        assert plain == i18n.t(f"browser.acts.{kind}", code, button="Send") and "{" not in plain, kind
        aimed = act_of({"kind": kind, "to": "Ana", "button": "Send"}, code)
        assert aimed == i18n.t(f"browser.acts.{kind}To", code, to="Ana", button="Send") and "{" not in aimed, kind
    # The reviewer's own reading of the act comes first; a kind of no card reads as a form submitted.
    assert act_of({"kind": "order", "does": "buy the blue kettle"}, code) == "buy the blue kettle"
    assert act_of({"kind": "unknown"}, code) == i18n.t("browser.acts.submit", code)
    for step in ("wait", "yes", "no", "none"):
        assert "Ana" in i18n.t(f"browser.steps.{step}", code, act="Ana")


def test_chinese_and_english_say_the_act():
    order = {"kind": "order", "to": "蓝色水壶", "amount": "¥129"}
    assert act_of(order, "zh") == "下单：蓝色水壶（¥129）"
    assert act_of({**order, "to": "the blue kettle"}, "en") == "Order the blue kettle (¥129)"
    assert act_of({"kind": "outward", "button": "发送"}, "zh") == "点击“发送”"
    assert i18n.t("browser.steps.wait", "zh", act="下单") == "等待确认：下单"
    assert i18n.t("browser.steps.unfinished", "en") == "Stopped at this step"


def test_the_bar_searches_bing_in_the_interface_language_for_the_persons_region():
    url, search = address_of("tide tables", "zh", "TW")
    assert search and url == "https://www.bing.com/search?q=tide+tables&setlang=zh&cc=TW"
    assert address_of("tide tables", "de", "")[0] == "https://www.bing.com/search?q=tide+tables&setlang=de"
    assert address_of("example.org/tides", "zh", "CN") == ("https://example.org/tides", False)
    for bare in ("localhost:8000/", "192.168.1.1/", "[::1]:9/x"):
        assert address_of(bare, "zh", "CN") == (f"http://{bare}", False)
    assert address_of("https://192.168.1.1/", "zh", "CN") == ("https://192.168.1.1/", False)


@pytest.mark.parametrize("code", ["en", "zh", "fr"])
def test_a_cards_fields_take_the_languages_colon_and_a_labels_own_colon_is_not_doubled(code, tmp_path):
    h = Hands(SimpleNamespace(cdp=AsyncMock()), ask=AsyncMock(), allowed=gate.Allowed(tmp_path),
              attended=lambda: True, page=SimpleNamespace(), lang=code)
    lines = h._fields({"fields": [["Visit date:", "2026-12-05"], ["Name：", "Ana"], ["", "note"]]}).split("\n")
    assert lines == [i18n.t("browser.field", code, name="Visit date", value="2026-12-05"),
                     i18n.t("browser.field", code, name="Name", value="Ana"), "note"]


def test_the_code_that_drives_the_page_holds_no_interface_text():
    for name in ("panels/browser.py", "web/opsteps.py", "web/opoutside.py"):
        assert not CJK.search((ROOT / name).read_text(encoding="utf-8")), name
    # The page's own wall check is a script of the page's words, not text for the person.
    operate = (ROOT / "web/operate.py").read_text(encoding="utf-8")
    start, end = operate.index('WALL_JS = r"""'), operate.index('"""', operate.index('WALL_JS = r"""') + 14)
    assert not CJK.search(operate[:start] + operate[end:])
