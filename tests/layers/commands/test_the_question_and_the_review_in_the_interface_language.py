"""The question a step asks and the reviewer's verdict on it are said to the person in the interface's language, and
told to the model in English: a command from a skill's folder names the skill in every language, a file card's own
difference stands in for the overwrite line in any language, and the reviewer writes its reason in English whatever
the character speaks, while the step log shows the verdict's line in the page's language."""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace

import pytest
from harness.model import call, say, text

from mibo.shell import words
from mibo.shell.acts import Act, Reading
from mibo.shell.grants import Grants
from mibo.shell.panel import Shell
from mibo.shell.read import Verdict
from mibo.skills import store
from mibo.store import settingsfile
from mibo.text import i18n

SAID = words.each(lambda lang: "step")


async def _question(tmp_path, verdict: Verdict, card: dict | None = None) -> dict:
    return await Shell._question(SimpleNamespace(home=tmp_path), "tool.exe", str(tmp_path),
                                 Reading("tool.exe", str(tmp_path), [], []), verdict, card, SAID, None)


@pytest.mark.parametrize("lang", ["de", "ja", "ru", "en"])
async def test_a_command_from_a_skill_names_the_skill_in_every_language(tmp_path, monkeypatch, lang):
    monkeypatch.setattr(store, "skill_in", lambda command, home: "demo")
    asked = await _question(tmp_path, Verdict("ask", [Act("program", "run", "", name="tool.exe")]))
    assert any("demo" in line for line in asked[lang]["lines"]), asked[lang]["lines"]


@pytest.mark.parametrize("lang", ["zh", "de", "ru"])
async def test_a_file_card_drops_the_overwrite_line_and_none_drops_it_otherwise(tmp_path, monkeypatch, lang):
    monkeypatch.setattr(store, "skill_in", lambda command, home: "")
    verdict = Verdict("ask", [Act("overwrite", "write", "", paths=[str(tmp_path / "b.txt")])])
    replaced = [line for kind, line in words.card_lines(Reading("x", str(tmp_path), [], []), verdict, lang)
                if kind == "overwrite"]
    assert replaced
    bare = await _question(tmp_path, verdict)
    carded = await _question(tmp_path, verdict, words.each(lambda code: {"lines": ["edit"]}))
    assert all(line in bare[lang]["lines"] for line in replaced)
    assert carded[lang]["lines"][0] == "edit" and not any(line in carded[lang]["lines"] for line in replaced)


windows = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
REASON = "They did not ask to run code."


def _reviewer(decision: str) -> dict:
    return text(json.dumps({"does": "run code", "costly": "", "kind_asked": False, "target_named": False,
                            "text_given": False, "nothing_added": False, "decision": decision, "reason": REASON}))


@windows
@pytest.mark.usefixtures("kept_powershells")
@pytest.mark.parametrize(("decision", "told"), [("ask", f"did not pass this step ({REASON})"),
                                              ("refuse", f"the app's review declined: {REASON}")])
def test_the_reviewer_writes_in_the_page_language_and_the_person_reads_its_line_there(
        app, turn, tmp_path, decision, told):
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(tmp_path)) == ""
    settingsfile.write(app.home, {"AGENT_LANG": "zh", "UI_LANG": "zh"})
    app.model.script(_reviewer(decision), purpose="reviewer")
    done = turn("看看", call("use_computer", command='python -c "print(1)"', folder=str(tmp_path)), say("没有做。"),
                cards="no")
    (asked,) = done.asked("reviewer")
    assert '{"reason_language": "Simplified Chinese"}' in [m["content"] for m in asked["messages"]]
    (step,) = [s for s in done.trace if s.get("tool") == "shell"]
    shown = i18n.t(f"review.lines.{decision}", "zh", reason=REASON)
    assert step["out"] == shown
    (made,) = done.calls()
    assert told in done.result_of(made["id"])
