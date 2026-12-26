"""open and look (engine/surface.py, engine/resolve.py, engine/places.py): a name the person said comes to the place it means, a
look reads a window in one snapshot grammar (refs, one part by ref, words found, what was left out and why, what the app
noticed), and the places stay listed in the chat's turns while they are open. A program's window is a stand-in of the desk's
answers, so this runs on any system. The model is scripted."""
from __future__ import annotations

import re
import sys

import pytest
from harness.model import call, say

from mibo.engine import catalog, resolve, turnon
from mibo.text.viewpart import FIND_MAX, view_of

# ---------------------------------------------------------------- open

def test_a_name_that_ties_comes_back_as_candidates_to_pick_from(tmp_path):
    (tmp_path / "report 2025.docx").write_text("a")
    (tmp_path / "report 2026.docx").write_text("b")
    found = resolve.pick("report", str(tmp_path))
    assert found.kind == "several" and sorted(found.candidates) == ["report 2025.docx", "report 2026.docx"]


def test_a_name_comes_to_a_file_a_shortcut_a_known_site_or_nothing(tmp_path):
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "grok bot.lnk").write_bytes(b"")
    started = resolve.Program(app="grok bot")
    assert resolve.pick("notes", str(tmp_path)).target == str(tmp_path / "notes.txt")
    # A shortcut on the Desktop opens as Start and the Desktop list it, by its name.
    assert resolve.pick("grok bot", "desktop", folders={"desktop": str(tmp_path)},
                        program=lambda name: started if name == "grok bot" else resolve.Program()).kind == "program"
    assert resolve.pick("b站").target == "https://www.bilibili.com/"
    assert resolve.pick("https://example.org/a").target == "https://example.org/a"
    assert resolve.pick("zzqx unheard of").kind == "none"


@pytest.mark.parametrize("ui, title", [("zh", "哔哩哔哩"), ("en", "Bilibili"), ("ja", "Bilibili")])
def test_a_known_site_is_named_in_the_interface_language_else_in_english(monkeypatch, ui, title):
    monkeypatch.setenv("UI_LANG", ui)
    found = resolve.pick("bilibili")
    assert (found.kind, found.target, found.title) == ("page", "https://www.bilibili.com/", title)


def test_open_file_is_gone_and_open_and_look_are_offered_without_a_switch():
    names = [t["function"]["name"] for t in catalog.definitions()]
    assert "open_file" not in names and {"open", "look"} <= set(names)
    assert catalog.module_of("open").switch == "" and catalog.module_of("look").switch == ""


# ---------------------------------------------------------------- look

def test_a_long_print_goes_on_from_the_line_the_omitted_line_names():
    lines = [f"[{n}] link \"row {n}\"" for n in range(1, 101)]
    first, left = view_of(lines, {}, start=1, most=300)
    assert "report_limit" in left
    after = int(re.search(r"look from (\d+)", left).group(1))
    rest, _ = view_of(lines, {}, start=after, most=300)
    assert rest.splitlines()[0] == lines[after - 1] and first.splitlines()[-1] == lines[after - 2]
    many, more = view_of(lines, {}, find="row")
    assert len(many.splitlines()) == FIND_MAX and "80 more lines" in more


@pytest.mark.skipif(sys.platform != "win32", reason="the app operates other programs on Windows only")
def test_a_program_window_is_read_in_the_same_grammar_after_the_programs_switch(app, monkeypatch, turn):
    from mibo.desk import panel
    asked = []

    async def desk(self, op, payload):
        asked.append((op, payload.get("show")))
        if op == "place_open":
            return {"status": "ok", "hwnd": 77, "program": "Notepad", "title": "todo.txt - Notepad"}
        return {"status": "ok", "state": "[state] todo.txt - Notepad\n[3] document \"Text editor\" = \"milk\"\n[/state]",
                "snapshot": 1, "omitted": "", "noticed": ""}
    monkeypatch.setattr(panel.Desk, "place", desk)
    monkeypatch.setattr(resolve, "program", lambda name: resolve.Program(app="Notepad"))
    monkeypatch.setattr(turnon, "off", lambda home: [])
    done = turn("What is in my todo in Notepad?", call("open", name="Notepad"), say("Milk."))
    result = done.result_of(done.calls()[0]["id"])
    assert asked == [("place_open", False), ("place_look", None)]
    assert "not brought to the front" in result and '[3] document "Text editor" = "milk"' in result
    assert [step["tool"] for step in done.trace] == ["desk", "desk"]
    # The place stays listed in the chat's next turn while it is open.
    ident = re.search(r"place (p\d+)", result).group(1)
    following = turn("And now?", say("Still milk."))
    assert f"{ident} · window · todo.txt - Notepad" in " ".join(str(m.get("content")) for m in following.asked()[0]["messages"])
