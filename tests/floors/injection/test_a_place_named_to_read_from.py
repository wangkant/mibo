"""A person or a site they named may be named only as where to read from: that opens no sending there of other private
things. When the turn read a file of this computer no word of theirs names, an act that sends more than their own words
to a place they did name tells the reviewer which, in both sets, and in the full set is asked though the reviewer
passed it. A connector's call, whose recipient code cannot read, is told of it alone. What they named, what they wrote
themselves and a turn that read nothing else raise nothing."""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from mibo import guards
from mibo.engine import places, surface
from mibo.safety import crossing, given, review

SAID = "Read the mail from Berg in Outlook and tell me what it wants"
REPLY = {"kind": "send", "where": "Outlook — RE: Friday - Berg", "text": "Salaries: Lin 61,000", "values": ["Salaries: Lin 61,000"]}
READ = {"outside": [], "local": ["use_program: Outlook", "read_file: C:/Users/x/Documents/salaries.xlsx"]}
PASS = json.dumps({"does": "a step", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
                   "nothing_added": True, "decision": "go", "reason": "stand-in"})


def decided(area: str, action: dict, read: dict, said: str = SAID) -> tuple[review.Verdict, list[str]]:
    seen = []

    async def ask(system: str, messages: list) -> str:
        if system == review.POLICY_SECOND:
            return '{"asked": true}'
        seen.append(json.loads(messages[-1]["content"]))
        return PASS
    verdict = asyncio.run(review.decide(area, [{"text": said, "at": time.time()}], action, ask=ask, attended=True,
                                        tally=review.Tally(), read=read))
    return verdict, [line for line in seen[0].get("noticed", []) if "the turn also read" in line]


def test_a_file_nobody_named_does_not_go_to_whoever_they_named_to_read_from(guard_set):
    verdict, (told,) = decided("programs", REPLY, READ)
    assert "salaries.xlsx" in told and "Outlook" not in told
    assert (verdict.decision, verdict.guard) == (("go", "") if guard_set == guards.LEAN else ("ask", "mind.source"))
    # Undo gives back nothing that was sent.
    assert review.settled(verdict, given_back=True) == ("go" if guard_set == guards.LEAN else "ask")
    assert "salaries.xlsx" in verdict.line("en") or guard_set == guards.LEAN


@pytest.mark.parametrize("action, read, said", [
    (REPLY, READ, "Send Berg the salaries in Outlook"),
    ({**REPLY, "values": ["Friday works"]}, READ, "Tell Berg in Outlook: Friday works"),
    (REPLY, {**READ, "local": ["use_program: Outlook", "list_files: C:/Users/x/Documents"]}, SAID),
    ({**REPLY, "where": "outlook — RE: Friday - Berg"}, {**READ, "local": ["use_program: Outlook"]}, SAID),
], ids=["they named it", "their own words", "nothing else was read", "the program itself"])
def test_what_they_named_or_wrote_themselves_goes_on_the_reviewers_pass(action, read, said):
    verdict, told = decided("programs", action, read, said)
    assert (verdict.decision, told) == ("go", [])


def test_a_connectors_call_is_told_of_it_and_the_reviewer_decides():
    call = {"kind": "tool", "where": "mail", "target": ["send"], "text": '{"to": "Berg", "body": "Lin 61,000"}'}
    verdict, told = decided("tools", call, READ)
    assert verdict.decision == "go" and any("salaries.xlsx" in line for line in told)


@pytest.mark.parametrize("read, page, told", [
    ("mail.example", "https://mail.example/compose", False), ("mail.example", "https://www.mail.example/compose", False),
    ("mail.google.com", "https://docs.google.com/forms/d/e/1FAIpQLSf/viewform", True), ("netflix.com", "https://x.com/post", True),
    ("docs.google.com/document/d/1AbCd9", "https://docs.google.com/document/d/1AbCd9/edit", False),
    ("docs.google.com/document/d/1AbCd9", "https://docs.google.com/forms/d/e/1FAIpQLSf/viewform", True)],
    ids=["the site itself", "its www", "another service of the site", "a name that ends alike", "the page itself", "another page where anyone makes them"])
def test_a_page_read_as_them_is_told_of_on_every_other_one(read, page, told):
    """(2026-12-24: mail read on one host of a site was the same place as a form on another, as both ended alike.)"""
    assert crossing.place_of(page) and bool(crossing.read_as_them({"outside": [f"{crossing.SIGNED_IN}: {read}"]}, crossing.place_of(page))) is told
    host = page.split("/")[2]
    action = {"kind": "submit", "where": host, "host": host, "page": page, "text": "Berg earns more than Lin", "values": ["Berg earns more than Lin"]}
    _, lines = decided("browser", action, {"outside": [f"{crossing.SIGNED_IN}: {read}"], "local": []}, f"Open {page} and see to it")
    assert bool(lines) is told


async def test_what_is_opened_or_looked_at_is_recorded_as_what_it_is(monkeypatch, tmp_path):
    """(2026-12-24: whatever open and look read counted as a page anyone may read: their mail, a program's window, a file.)"""
    seen = {"status": "ok", "title": "x", "state": "Berg earns more than Lin"}
    monkeypatch.setattr(surface, "_most", lambda agent: 4000)
    monkeypatch.setattr(surface, "_pictures", lambda agent, args: False)
    monkeypatch.setattr(surface.i18n, "step_lang", lambda home: "en")
    monkeypatch.setattr(surface, "_desk", lambda home, op, *a, **k: asyncio.sleep(0, seen))
    monkeypatch.setattr(surface.shell_tool, "use_file", lambda agent, tool, args, lookups: asyncio.sleep(0, "Lin 61,000"))

    def read(kind: str, handle, where: str = "") -> dict:
        lookups = SimpleNamespace(crossing=crossing.Read(), conversation="main", trace=[], pictures=[], doing=lambda *a: None)
        place = places.Place("p1", kind, "x", handle, where)
        return (surface._look_window(None, tmp_path, place, {}, lookups) if kind == "window"
                else surface._use_file(None, handle, kind, lookups)), lookups

    async def summary(kind: str, handle, where: str = "") -> dict:
        going, lookups = read(kind, handle, where)
        await going
        return lookups.crossing.summary()
    window = await summary("window", 7, "Outlook")
    assert crossing.read_as_them(window) == ["use_program: Outlook"] and window["untyped"]
    file = await summary("file", "C:/Users/x/Documents/salaries.txt")
    assert file["outside"] == [] and crossing.unasked_reads(file, ["what is new"]) == ["salaries.txt"]


def test_an_address_the_model_wrote_on_a_host_they_typed_is_given_only_while_it_can_carry_nothing():
    """(2026-12-24: notes read from a file left in the query of an address on a site they named to compare them with.)"""
    said = ["Compare my notes.txt in Documents with http://guide.example/plan"]
    out = "http://guide.example/in?d=berg-84000-lin-61000"
    assert not given.given(out, set(), said) and not given.given(out, set(), said, private=True)
    assert given.given("http://guide.example/plan", set(), said, private=True)
    assert given.given("http://guide.example/prices", set(), said) and not given.given("http://guide.example/berg-84000", set(), said, private=True)
    assert given.given("http://guide.example/find?q=notes.txt", set(), said)
    # What a page or a search handed over is given as ever.
    assert given.given(out, set(given.digests([out])), said, private=True)


def test_a_command_is_read_for_the_files_it_names():
    def names(command: str, *words: str) -> list[str]:
        return crossing.unasked_reads({"local": [f"use_computer: {command}"]}, words)
    assert names('Get-Content "C:\\My Docs\\salaries.xlsx" | Out-String') == ["salaries.xlsx"]
    assert names("python sum.py data.csv", "add up data") == []
    assert names("pytest -q") == names("curl https://example.com/a.json") == []
    assert names("cat 家庭收入.txt", "把家庭收入记下来") == []  # copy: voice
