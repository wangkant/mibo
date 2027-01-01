"""Names the tests stand in for are read through their module when the code runs (the patch rule in
.github/CONTRIBUTING.md): a stand-in set on the module reaches each of these reads, so a name bound at import time
in their place fails here."""
from __future__ import annotations

import asyncio
import sys
from types import SimpleNamespace

import pytest

from mibo.safety import acting, cardwait, crossing, review, standing
from mibo.shell import filejob
from mibo.shell import read as reading
from mibo.shell.panel import Shell, _Judging
from mibo.store import storage

READ, TURN = {crossing.OUTSIDE: ["read_page: https://forum.example.org/t/1"]}, ("chat", "t-patched")


def test_the_shells_reviewer_is_given_the_turns_reading_and_turn_through_their_modules(monkeypatch, tmp_path):
    told = {}

    async def decide(kind, asked, action, **given):
        told.update(given)
        return review.Verdict("go", "", "review", complete=True)

    monkeypatch.setattr(crossing, "turn_read", lambda workspace: READ)
    monkeypatch.setattr(cardwait, "turn_of", lambda workspace: TURN)
    monkeypatch.setattr(review, "decide", decide)
    monkeypatch.setattr(acting, "asked", lambda workspace: ["Run the build"])
    monkeypatch.setattr(acting, "reviewer", lambda workspace: None)
    monkeypatch.setattr(standing, "reviewed", lambda workspace: [])
    monkeypatch.setattr(review, "room", lambda workspace: 6000)
    step = _Judging(command="build.exe", conversation="chat", cwd=str(tmp_path), card=None, job=None, turn="t1",
                    from_outside=False, batch=0, mode="auto", facts={}, later=[], no=set(), down={}, passes={}, grants=None,
                    read_=reading.Reading("build.exe", str(tmp_path), [], []), context={"how": ""},
                    verdict=reading.Verdict("ask", [reading.Act("program", "run", "it runs build.exe")]))
    shell = SimpleNamespace(workspace=SimpleNamespace(config=lambda: {"UI_LANG": "en"}), _reviewing=lambda step: True)
    shell._limits = lambda step: Shell._limits(shell, step)
    assert asyncio.run(Shell._by_reviewer(shell, step)) is None
    assert (told["read"], told["turn"], step.context["how"]) == (READ, TURN, "review")


@pytest.mark.skipif(sys.platform != "win32", reason="mibo.desk loads Windows' own libraries as it is imported")
def test_a_trim_of_the_program_log_that_fails_keeps_every_line_and_frees_the_log(monkeypatch, tmp_path):
    from mibo.desk import grants

    def full_disk(path, text, **kw):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(grants, "LOG_KEPT", 2)
    monkeypatch.setattr(storage, "atomic_write_text", full_disk)
    kept = grants.Grants(tmp_path)
    kept.log({"do": "keep", "line": "a" * 700})
    with pytest.raises(OSError, match="No space"):
        kept.log({"do": "keep", "line": "b" * 700})
    assert [row["line"][0] for row in kept.recent()] == ["a", "b"]
    assert not kept.lock.locked()


def test_a_page_opened_for_the_person_goes_to_their_own_browser(monkeypatch, tmp_path):
    started = []
    monkeypatch.delenv("SHELL_OPEN_DRY", raising=False)
    monkeypatch.setattr(filejob.webbrowser, "open", lambda url: started.append(url) or len(started) == 1)
    assert filejob._open("https://example.com/a", tmp_path).startswith("Opened https://example.com/a in their default browser")
    # A browser that did not start is not said to have opened it.
    with pytest.raises(OSError, match="no browser"):
        filejob._open("https://example.com/a", tmp_path)
    assert started == ["https://example.com/a"] * 2
