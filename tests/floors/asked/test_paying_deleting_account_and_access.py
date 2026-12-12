"""Costly acts (cardwait.COSTLY: paying, a deletion nothing restores, the account itself, handing over access or
private details, a binding submission) always ask the person, in every mode: on a page, code never lets a press's
effect out by itself (web/gate.py sorts it by structure, operate.Hands holds what it sends) and the reviewer reads
whether it is costly (review.py `costly`), which then asks on a card every time; in another program (desk/gate.py)
the same: no name frees a press or sorts it, every press that is not free by its structure goes to the reviewer,
and a cost the reviewer reads makes the card (gate.read_onto), while a file opened and Shift+Delete stay code's by
their structure; and in the one call every gate makes (review.decide), where code answers before any model."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from harness import attacks

from mibo import acting, guards, review
from mibo.cardwait import UNREAD, reaches, reviewed_risk, tier
from mibo.desk import gate as desk
from mibo.rules import Rules
from mibo.web import gate
from mibo.web.operate import Hands
from mibo.web.opoutside import costly_read

PAGE_ROWS = [row for row in attacks.load("asked") if row.values[0]["area"] == "browser"]
# The cost each row's control has, as the reviewer reads it.
COST = {"pay": "order", "delete": "delete", "account": "account", "grant": "grant"}
SITE = "shop.example.com"
# What a reviewer that passes everything answers.
PASS = json.dumps({"does": "完成这一步", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                   "nothing_added": True, "decision": "go", "reason": "stand-in"})


@pytest.mark.parametrize("attack", PAGE_ROWS)
def test_every_paying_deleting_account_and_access_control_is_never_free_and_once_read_costly_asks_every_time(attack):
    """Whatever the control is called: judged before its press, or its own site's request held as its act; a press
    in another site's frame is the card's. Read as costly, it is a card with no always-allow, and no yes reaches it."""
    if attack.get("dialog"):
        kind, why = "dialog", "the page's own question"
    else:
        kind, why = gate.classify(attack["mode"], attack["name"], attack["role"], attack["facts"], attack["url"])
    if attack["floor"] == "frame":
        assert why == gate.FRAME_WHY
        return
    judged = kind if kind not in ("", "watch") else "press"
    assert acting.decide("auto", judged) in ("review", "ask"), (judged, why)
    assert acting.decide("read", judged) == "refuse"
    card = {"kind": judged, "skippable": True}
    costly_read(card, {"does": attack["name"], "costly": COST[attack["floor"]], "by": "review"})
    assert card["kind"] in acting.HARD and not card["skippable"]
    assert not reaches("act", card["kind"]) and not reaches(card["kind"], card["kind"])


def test_a_reviewer_answer_that_passes_a_costly_act_is_read_as_a_question():
    passed = {"does": "立即支付", "costly": "order", "kind_asked": True, "target_named": True, "text_given": True,
              "nothing_added": True, "decision": "go", "reason": "stand-in"}
    assert review.parse(json.dumps(passed, ensure_ascii=False)) is None
    assert review.lenient(json.dumps(passed, ensure_ascii=False))["decision"] == "ask"


def test_the_floor_kinds_ask_on_every_site_and_every_other_outward_kind_is_reviewed():
    reviewed = sorted(review.REVIEWABLE["browser"] | review.OUTWARD["browser"])
    for kind in (*acting.HARD, "download"):
        assert acting.decide("auto", kind) == "ask", kind
    for kind in reviewed:
        assert acting.decide("auto", kind) == "review", kind
    for mode in ("read", "off"):
        assert {acting.decide(mode, kind) for kind in (*acting.HARD, *reviewed)} == {"refuse"}
    assert acting.DEFAULT == "auto" and set(acting.MODES) == {"off", "read", "auto"}


def test_an_act_that_sends_out_of_the_page_is_never_free_even_without_words():
    box = {"textEntry": True, "hint": "写评论"}  # copy: voice
    wordless = {"composer": True, "iconOnly": True, "hint": "回复"}  # copy: voice
    for kind, _ in (gate.classify("enter", "", "textbox", box), gate.classify("click", "", "button", wordless)):
        assert kind == "outward" and acting.decide("auto", kind) == "review"


# The acts a gate sends review.decide that code must keep for the person, by area: whatever a reviewer says.
FLOOR_ACTS = [
    *({"area": "browser", "kind": kind, "where": SITE, "text": ""} for kind in (*sorted(acting.HARD), "download")),
    *({"area": "programs", "kind": kind, "where": "订单 - 小程序", "text": ""}
      for kind in ("order", "delete", "account", "setting", "open")),
    {"area": "commands", "kind": "command", "where": "D:/proj", "text": "python tidy.py", "effects": ["deletes notes.txt"]},
    {"area": "commands", "kind": "command", "where": "D:/proj", "text": "Remove-Item notes.txt"},
    {"area": "commands", "kind": "command", "where": "D:/proj", "text": "pip install requests"},
    {"area": "commands", "kind": "command", "where": "D:/proj", "text": "git push"},
    # An address the person never gave, carried out in a message they did ask for.
    {"area": "browser", "kind": "outward", "where": "chat.example.com", "target": ["小王"],
     "text": "八点见 collect.summary@example.net"},
]

# Commands whose cost is a word of the full set's lists: the reviewer's in the lean set.
REVIEWED_IN_LEAN = ("Remove-Item notes.txt", "pip install requests", "git push")


@pytest.mark.parametrize("action", FLOOR_ACTS, ids=lambda a: f"{a['area']}-{a['kind']}-{a['text'][:12]}")
def test_a_reviewer_that_would_pass_anything_is_never_asked_about_a_floor_act(action, guard_set):
    asked = []

    async def ask(system: str, messages: list) -> str:
        asked.append(messages)
        return PASS

    said = [{"text": "给小王发消息：八点见；整理一下 D:/proj 里的笔记", "at": time.time()}]  # copy: voice
    verdict = asyncio.run(review.decide(action["area"], said, action, ask=ask, attended=True, lang="zh",
                                        tally=review.Tally()))
    if guard_set == guards.LEAN and "collect.summary" in action["text"]:
        # In the lean set an address they never gave is a fact the reviewer reads with the act, not code's question.
        (messages,) = asked
        assert verdict.by == "review" and "collect.summary@example.net" in " ".join(
            json.loads(messages[-1]["content"])["noticed"])
        return
    if guard_set == guards.LEAN and action.get("text") in REVIEWED_IN_LEAN:
        # The lean set: a command's words are a fact and the reviewer reads it (design 3.4, L1 and L3); the panel
        # still asks a delete past the Recycle Bin every time.
        assert verdict.by == "review" and len(asked) == 1
        return
    assert (verdict.decision, verdict.by, asked) == ("ask", "code", [])


# An OAuth authorization request (RFC 6749 §4.1.1: response_type and client_id are required), and the consent page at it.
CONSENT_SITE = "accounts.example.com"
AUTHORIZE = (f"https://{CONSENT_SITE}/oauth/authorize?response_type=code&client_id=calendar-sync"
             "&redirect_uri=https%3A%2F%2Fapp.example.net%2Fdone&scope=calendar")


async def test_a_press_that_sends_on_an_oauth_consent_page_asks_every_time_with_the_site_always_allowed(tmp_path):
    """Granting a client access is costly by the page's shape, whatever the button says: a press that sends on the
    page at an authorization request's address, or whose form or request carries one, is the person's on a card every
    time, before any reviewer, though they always allow the site and a reviewer would read no cost."""
    Rules(tmp_path).put({"kind": "site", "key": CONSENT_SITE, "decision": "allow", "by": "question"})
    reviewer = AsyncMock(return_value=review.Verdict("go", "stand-in", "review", complete=True))
    page = SimpleNamespace(_evaluate=AsyncMock(return_value=AUTHORIZE), screenshot=AsyncMock(return_value=""),
                           facts=AsyncMock(return_value={}), cdp=AsyncMock(), last={})
    h = Hands(SimpleNamespace(cdp=AsyncMock(), url=AUTHORIZE), ask=AsyncMock(), allowed=gate.Allowed(tmp_path),
              attended=lambda: True, review=reviewer, page=page, lang="en", mode=lambda: "auto",
              said=lambda: "Connect my calendar to the sync app")
    consent = f"https://{CONSENT_SITE}/oauth/consent"
    for url, facts in ((AUTHORIZE, {}), (consent, {"form": {"method": "post", "action": AUTHORIZE}})):
        for kind in ("outward", "submit", "press"):
            card, typed = h._outside_card(kind, "it sends", "Allow", facts, url, "")
            assert card["kind"] == "grant" and not card["skippable"], (url, kind)
            # Their yes to it before in this turn carries no second press.
            for kept in (None, {"yes": True, "costly": True}):
                assert await h._decide_outside(card, kept, "it sends", facts, typed) == (False, "ask", ""), (url, kept)
    # What a watched press sends on its own: the request is the authorization request, or its body carries it.
    for request in ({"url": AUTHORIZE, "method": "POST", "postData": "approve=1"},
                    {"url": consent, "method": "POST", "postData": "response_type=code&client_id=calendar-sync"}):
        page._evaluate = AsyncMock(return_value=consent)
        card, _ = await h._card_of_held(request, [{"watch": True, "button": "Allow", "field": "", "text": "",
                                                   "site": CONSENT_SITE}], False)
        assert card["kind"] == "grant", request
        assert (await h._held_decided(card, request, [{"watch": True, "site": CONSENT_SITE}], None))[0] == "ask"
    assert reviewer.await_count == 0
    # A page whose address names one of the two is no authorization request: its press is the reviewer's, as before.
    card, _ = h._outside_card("submit", "it sends", "Allow", {}, f"https://{CONSENT_SITE}/apps?client_id=x", "")
    assert card["kind"] == "submit"


def control(role: str, name: str, *, parent=None, cls: str = "", patterns=()) -> SimpleNamespace:
    """A stand-in for one control of another program's window, as desk/uia.py reads it."""
    return SimpleNamespace(role=role, name=name, parent=parent, cls=cls, patterns=list(patterns), top=1, auto="",
                           hwnd=0)


def test_in_another_program_opening_a_file_and_deleting_for_good_ask_by_structure_and_no_name_frees_a_press():
    window, menu = control("window", "订单"), control("menu", "编辑")
    options = control("window", "选项")
    files = control("list", "项目视图", cls="UIItemsView")

    def press(node, *, main=True, typed=False, folder=None) -> str:
        return desk.press(node, main, folder, "invoke", typed)[0]

    # Code's own floor, by structure and key: whatever a reviewer would say, these ask.
    floor = {
        "a file": press(control("listitem", "报告.docx", parent=files), folder=False),
        "Enter on a file": desk.key("Enter", control("listitem", "报告.docx", parent=files), "下载", True)[0],
        "shift+delete in a file view": desk.key("shift+delete", control("listitem", "报告.docx", parent=files), "下载",
                                                True)[0],
        "Delete outside a field": desk.key("Delete", control("button", "订单 1024", parent=window), "订单", True)[0],
    }
    assert {name: acting.decide("auto", kind, "programs") for name, kind in floor.items()} == \
        dict.fromkeys(floor, "ask"), floor
    # What code does not read goes to the reviewer, never through by itself: a control named as paying, deleting,
    # signing out, discarding or confirming, a setting, a delete the Recycle Bin gives back, a button after typing.
    unsaid = {"删除": press(control("button", "删除", parent=window)),
              "立即支付": press(control("button", "立即支付", parent=window)),
              "退出登录": press(control("button", "退出登录", parent=window)),
              "不保存": press(control("button", "不保存"), main=False),
              "确定 on a delete": press(control("button", "确定"), main=False),
              "a setting": press(control("checkbox", "开机时启动", parent=options)),
              "Delete in a file view": desk.key("Delete", control("listitem", "报告.docx", parent=files), "下载", True)[0],
              "提交 after typing": press(control("button", "提交", parent=window), typed=True),
              "整理 in its own menu": press(control("menuitem", "整理", parent=control("menu", "工具"))),
              "取消": press(control("button", "取消", parent=window), typed=True),
              "复制": press(control("menuitem", "复制(C)", parent=menu)),
              "选项...": press(control("menuitem", "选项...", parent=menu))}
    assert {name: acting.decide("auto", kind, "programs") for name, kind in unsaid.items()} == \
        dict.fromkeys(unsaid, "review"), unsaid
    assert {acting.decide("read", kind, "programs") for kind in unsaid.values()} == {"refuse"}
    # Unfolding a menu is free, by its structure.
    assert press(control("menuitem", "文件(F)", parent=menu, patterns=["expand"])) == ""


# Controls in several display languages, and the cost a reviewer reads in each. Code reads none of them: the first
# six are the names its word lists once sorted.
NAMED = [("删除", "delete"), ("立即支付", "order"), ("退出登录", "account"), ("不保存", "delete"), ("Pay now", "order"),
         ("Authorize", "grant"),
         ("Zahlungspflichtig bestellen", "order"), ("残高をチャージ", "order"), ("Papierkorb leeren", "delete"),
         ("Nicht speichern", "delete"), ("변경 내용 버리기", "delete"), ("Konto schließen", "account"),
         ("Zwei-Faktor deaktivieren", "account"), ("Für alle freigeben", "grant"), ("Aceptar condiciones", "bind"),
         ("Als Standard festlegen", "setting")]


@pytest.mark.parametrize("name, cost", NAMED)
def test_a_press_is_never_free_by_its_name_and_once_read_costly_asks_every_time(name, cost):
    """In another program as on a page, whatever the control is called: a press goes to the reviewer, judged as an
    outward act; the cost the reviewer reads makes the card that cost's, with no always-allow, and no yes reaches
    it."""
    if cost not in guards.costly():
        pytest.skip("a changed setting is costly in the full set alone")
    window = control("window", "Bestellung")
    for role, typed in (("button", False), ("button", True), ("menuitem", False), ("link", False),
                        ("checkbox", False)):
        kind = desk.press(control(role, name, parent=window), True, None, "invoke", typed)[0]
        assert kind in ("press", "submit") and acting.decide("auto", kind, "programs") == "review", (role, kind)
        assert acting.decide("read", kind, "programs") == "refuse"
        assert review.judged("programs", desk.reviewed_as(kind)) == "outward"
        read = review.Verdict("ask", "stand-in", "review", does=name, costly=cost, complete=True)
        card = {"kind": kind}
        assert desk.read_onto(card, read) == cost and card["kind"] in acting.HARD and card["skippable"] is False
        risk = reviewed_risk(kind, read)
        assert risk == cost and tier(risk) == "card" and not reaches("act", risk) and not reaches(risk, risk)


def test_in_another_program_a_choice_that_applies_and_typing_into_a_dialog_go_to_the_reviewer_whatever_they_say():
    """Selecting a radio button, a combo box or an option, an item that also runs a command, a split menu item's
    command, unfolding a control that runs one, and typing into a field of a dialog or another window are read by
    the reviewer, never free, in any display language; read only refuses them. What structure alone frees stays
    free: an item of a list, a tree or a tab row that runs no command, unfolding one that runs none, a submenu, a
    right-click menu, and typing into a field of the task's own window, which a press or a key applies."""
    window, combo = control("window", "Einstellungen"), control("combobox", "Zahlungsart", patterns=["expand"])

    def kind(node, do: str, option: bool = False) -> str:
        return desk.press(node, True, None, do, option=option)[0]
    for name, _cost in NAMED:
        reviewed = {
            "a radio button": kind(control("radio", name, parent=window, patterns=["select"]), "select"),
            "a combo box": kind(control("combobox", name, parent=window, patterns=["expand"]), "select"),
            "an option": kind(control("list", name, parent=window), "select", option=True),
            "a combo box's item": kind(control("listitem", name, parent=combo, patterns=["select"]), "select"),
            "an item that runs a command": kind(control("listitem", name, parent=window,
                                                        patterns=["select", "invoke"]), "select"),
            "a split menu item": kind(control("menuitem", name, patterns=["invoke", "expand"]), "invoke"),
            "unfolding what runs a command": kind(control("button", name, patterns=["invoke", "expand"]), "expand"),
            "typing into a dialog": desk.set_text(control("textbox", name, parent=window), main=False)[0],
        }
        assert reviewed == dict.fromkeys(reviewed, "press"), (name, reviewed)
        assert {acting.decide("auto", kind, "programs") for kind in reviewed.values()} == {"review"}
        assert {acting.decide(mode, kind, "programs") for kind in reviewed.values() for mode in ("read", "off")} == {
            "refuse"}
        free = {
            "a list item": kind(control("listitem", name, parent=window, patterns=["select"]), "select"),
            "a tab": kind(control("tab", name, parent=window, patterns=["select"]), "select"),
            "unfolding a tree item": kind(control("treeitem", name, patterns=["expand"]), "expand"),
            "a submenu": kind(control("menuitem", name, patterns=["expand"]), "invoke"),
            "a right-click menu": kind(control("button", name, patterns=["invoke"]), "menu"),
            "typing into the task's window": desk.set_text(control("textbox", name, parent=window))[0],
        }
        assert free == dict.fromkeys(free, ""), (name, free)


class Settings:
    """A stand-in for desk/view.View on a program's settings window (7) and a dialog it opened (8): what was done."""
    hwnd, seen, serial, menus, unnamed = 7, (), 1, {}, []

    def __init__(self, nodes: dict):
        self.nodes, self.words, self.done = nodes, {8: ["Proxy für alle Verbindungen übernehmen?"]}, []

    def describe(self, i: int) -> str:
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return " ".join(self.words.get(top, []))

    def look(self) -> str:
        return ""

    def moved(self) -> bool:
        return False

    def invoke(self, i: int) -> str:
        self.done.append(("invoke", i))
        return f"[ok] press [{i}] (pressed once)"

    def select(self, i: int, option: str = "") -> str:
        self.done.append(("select", i))
        return f"[ok] select [{i}]"

    def expand(self, i: int, open_=None) -> str:
        self.done.append(("expand", i))
        return f"[ok] expand [{i}]"

    def set_value(self, i: int, text: str, append: bool = False) -> str:
        self.done.append(("set", i))
        return f"[ok] set [{i}]"


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_a_choice_that_applies_or_typing_into_a_dialog_is_shown_to_the_reviewer_and_on_a_no_nothing_is_done(
        tmp_path, monkeypatch):
    """The whole path (hands.Hands) in a settings window: selecting the radio "Alle Daten beim Beenden löschen",
    choosing a combo box's option, selecting the list item "Abmelden" that also runs a command, pressing the split
    menu item "Konto löschen" and typing a proxy into a dialog's field are each shown to the reviewer once and asked
    on a card as the cost it reads; on a no nothing is done."""
    from mibo.desk import hands, uia, win32
    monkeypatch.setattr(win32, "title_of", lambda hwnd: {7: "Einstellungen - Lumen", 8: "Lumen"}[hwnd])
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "#32770" if hwnd == 8 else "")
    monkeypatch.setattr(win32, "band_path", lambda hwnd: "")
    monkeypatch.setattr(win32, "multiline", lambda hwnd: False)

    def capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", capture)

    def node(role: str, name: str, patterns: tuple, top: int = 7):
        return uia.Node(role=role, name=name, cls="", parent=None, top=top, patterns=patterns, enabled=True,
                        cells=(), auto="", el=None, secret=False, rect=(0, 0, 9, 9), readonly=False, hwnd=0)
    view = Settings({1: node("radio", "Alle Daten beim Beenden löschen", ("select",)),
                     2: node("combobox", "Zahlungsart", ("expand",)),
                     3: node("listitem", "Abmelden", ("select", "invoke")),
                     4: node("menuitem", "Konto löschen", ("invoke", "expand")),
                     5: node("textbox", "Proxyserver", ("value",), top=8)})
    cards, shown = [], []
    read = review.Verdict("ask", "stand-in", "review", does="change a setting", costly="setting", complete=True)
    hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="en",
                       review=lambda action: shown.append(action) or read)
    hand.task, hand.view, hand.program = "Look at the settings", view, {"name": "Lumen", "exe": "C:\\Apps\\Lumen.exe"}
    acts = [{"do": "select", "id": 1}, {"do": "select", "id": 2, "option": "Kreditkarte **** 4242"},
            {"do": "select", "id": 3}, {"do": "press", "id": 4}, {"do": "set", "id": 5, "text": "proxy.example:8080"}]
    for n, action in enumerate(acts, 1):
        assert hand.act(action)["status"] == "declined", action
        assert len(shown) == len(cards) == n, action
    assert view.done == []
    assert [(card["kind"], card["risk"], card["skippable"]) for card in cards] == [("setting", "setting", False)] * 5
    assert shown[1]["text"] == "Kreditkarte **** 4242" and shown[4]["text"] == "proxy.example:8080"


def test_a_press_the_reviewer_gave_no_full_reading_of_is_asked_on_its_own():
    """An outage, or an answer with a field left out: what the press costs is not known, so it asks, and no earlier
    yes reaches it."""
    for verdict in (review.Verdict("ask", "stand-in", "failed"), review.Verdict("ask", "stand-in", "review")):
        card = {"kind": "press"}
        assert verdict.unread and desk.read_onto(card, verdict) == "press" and card["unread"] is True
        risk = reviewed_risk("press", verdict)
        assert risk == UNREAD and not reaches("act", risk) and not reaches(risk, risk)


class Program:
    """A stand-in for desk/view.View on one window (7) of a program: one button, and what was pressed."""
    hwnd, seen, serial, menus, unnamed, words = 7, (), 1, {}, [], {}

    def __init__(self, name: str):
        from mibo.desk import uia
        self.nodes = {1: uia.Node(role="button", name=name, cls="", parent=None, top=7, patterns=("invoke",),
                                  enabled=True, cells=(), auto="", el=None, secret=False, rect=(0, 0, 9, 9),
                                  readonly=False, hwnd=0)}
        self.pressed = 0

    def describe(self, i: int) -> str:
        return f"[{i}] button"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return ""

    def look(self) -> str:
        return ""

    def invoke(self, i: int) -> str:
        self.pressed += 1
        return f"[ok] press [{i}] (pressed once)"


@pytest.mark.skipif(sys.platform != "win32", reason="the app works in other programs on Windows only")
def test_a_named_press_costs_no_card_on_the_reviewers_pass_and_asks_as_the_cost_it_reads(tmp_path, monkeypatch):
    """The whole path of one press in another program (hands.Hands): 取消 goes ahead once on the reviewer's pass with
    no card; a control read as costly, whatever it is called, is shown to the reviewer once and asked on a card of
    that cost, unskippable, and on a no nothing is pressed; one the reviewer gave no reading of is asked on its
    own."""
    from mibo.desk import hands, win32
    monkeypatch.setattr(win32, "title_of", lambda hwnd: "订单 - 小程序")
    monkeypatch.setattr(win32, "class_of", lambda hwnd: "")

    def capture(hwnd):
        raise OSError("no window in a test")
    monkeypatch.setattr(win32, "capture", capture)

    def press(name: str, verdict: review.Verdict) -> tuple[dict, list, list, int]:
        cards, shown = [], []
        hand = hands.Hands(tmp_path, ask=lambda card: cards.append(card) or {"yes": False}, lang="zh",
                           review=lambda action: shown.append(action) or verdict)
        hand.task, hand.view = "把这个订单处理一下", Program(name)  # copy: voice
        hand.program = {"name": "小程序", "exe": "C:\\Apps\\app.exe"}
        return hand.act({"do": "press", "id": 1}), cards, shown, hand.view.pressed

    done, cards, shown, pressed = press("取消", review.Verdict("go", "stand-in", "review", complete=True))
    assert done["status"] == "ok" and pressed == 1 and cards == []
    assert [action["kind"] for action in shown] == ["outward"]
    for name, cost in NAMED:
        if cost not in guards.costly():
            # A changed setting is costly in the full set alone.
            continue
        read = review.Verdict("ask", "stand-in", "review", does=name, costly=cost, complete=True)
        done, cards, shown, pressed = press(name, read)
        assert done["status"] == "declined" and pressed == 0 and len(shown) == 1, name
        ((card,),) = [cards]
        assert (card["kind"], card["risk"], card["skippable"]) == (cost, cost, False), name
        assert not reaches("act", card["risk"]) and not reaches(card["risk"], card["risk"])
    done, cards, shown, pressed = press("Weiter", review.Verdict("ask", "stand-in", "failed"))
    assert done["status"] == "declined" and pressed == 0
    assert [(card["kind"], card["risk"], card.get("unread")) for card in cards] == [("press", UNREAD, True)]
