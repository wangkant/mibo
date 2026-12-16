"""The person's tastes live in two files with two owners: person.json holds the facts (recall/person.py), profile.json the
lines the finds are ranked by and the manner lines a prompt reads (feed/profile.py), and a fact reaches its line through
profile.tell alone. A reply's block reads both, a manner line of either once, so a home in step, out of step either
way, with one file or none reads as it always did."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from mibo.feed import profile
from mibo.recall import person, personview
from mibo.text.clock import env_tz

SAM = "Call me Sam"


def _block(folder: Path, fact: bool, line: bool) -> str:
    runtime = folder / "runtime"
    runtime.mkdir()
    now = time.time()
    store = person.Person(runtime / person.FILE)
    if fact:
        store.put_fact("manner", "", SAM, now, src="page")
        store.save()
    if line:
        profile.manner(runtime, SAM, now)
    store = person.Person(runtime / person.FILE)
    return personview.recall_block(store, "", now, env_tz(), "en", 4000, manner=profile.manner_lines(runtime))[0]


@pytest.mark.parametrize(("fact", "line", "shown"), [
    (True, True, 1),    # in step: once
    (False, True, 1),   # a line no fact holds still reaches the reply
    (True, False, 1),   # a fact with no line too
    (False, False, 0)])
def test_a_manner_is_read_from_either_file_and_once_from_both(tmp_path, fact, line, shown):
    assert _block(tmp_path, fact, line).count(SAM) == shown


def test_a_line_written_by_the_profile_leaves_person_json_as_it_was(tmp_path):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    profile.manner(runtime, SAM, time.time())
    assert not (runtime / person.FILE).exists()


def test_a_fact_reaches_its_line_by_its_typed_fields(tmp_path):
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    now = time.time()
    profile.tell(runtime, {"kind": "dislike", "text": "news sites, none", "source_class": "news"}, now)
    profile.tell(runtime, {"kind": "like", "text": "F1, this week"}, now, until=now - 1)
    profile.tell(runtime, {"kind": "form", "text": "short ones"}, now)
    profile.tell(runtime, {"kind": "like", "text": "sailing, small boats"}, now)
    kept = profile.load(runtime, False)
    assert [(r["kind"], r["key"]) for r in kept["rules"]] == [("source_class", "news")]
    assert [x["topic"] for x in kept["likes"]] == ["sailing"]
    assert kept["form"] == {}
