"""The reply model's act in a program's window (engine/surface.py ACT) becomes the hands' actions (desk/hands.py
as_actions): what a window can do is mapped, and a part of a step it cannot honour is refused in act's own words
(ref, text, x and y), never dropped. The system prompt's guide names open, look and act for pages and windows alike."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.config import prompts
from mibo.desk import hands
from mibo.system import uia


def test_what_a_window_can_do_is_mapped_step_by_step():
    actions, refused = hands.as_actions([
        {"do": "click", "ref": 5}, {"do": "click", "text": "Save"}, {"do": "click", "ref": 6, "double": True},
        {"do": "click", "ref": 7, "right": True}, {"do": "type", "ref": 8, "text": "hi", "submit": True},
        {"do": "type", "ref": 8, "text": " there", "add": True}, {"do": "select_option", "ref": 9, "values": ["A4"]},
        {"do": "key", "keys": "Control+S"}, {"do": "scroll_to", "ref": 10, "up": True},
        {"do": "wait_for", "text": "Saved"}])
    assert refused == ""
    assert actions == [
        {"do": "press", "id": 5}, {"do": "press", "name": "Save"}, {"do": "double", "id": 6}, {"do": "menu", "id": 7},
        {"do": "set", "id": 8, "text": "hi"}, {"do": "key", "key": "Enter", "id": 8},
        {"do": "append", "id": 8, "text": " there"}, {"do": "select", "id": 9, "option": "A4"},
        {"do": "key", "key": "Ctrl+S"}, {"do": "scroll", "id": 10, "direction": "up"},
        {"do": "wait", "until": "Saved", "seconds": 8}]


def test_adding_text_with_no_ref_types_at_the_caret_of_the_focused_field():
    actions, refused = hands.as_actions([{"do": "type", "text": "more", "add": True}])
    assert refused == "" and actions == [{"do": "type", "text": "more"}]


@pytest.mark.parametrize("step, words", [
    ({"do": "click", "ref": 5, "x": 3, "y": 4}, ("x and y", "give its ref alone", "[5]")),
    ({"do": "click", "x": 120, "y": 40}, ("x and y", "nothing was clicked")),
    ({"do": "click"}, ("give the ref", "the words it shows")),
    ({"do": "select_option", "values": ["A4"]}, ("give the ref of the list",)),
    ({"do": "scroll_to", "text": "Total"}, ("whose ref is given", "nothing was scrolled")),
    ({"do": "wait_for", "gone": "Loading"}, ("until the words in text show", "not until words go")),
    ({"do": "hover", "ref": 5}, ("has no such step", "by the refs of your latest look")),
], ids=["ref and a point", "a point alone", "nothing named", "no list", "words to scroll to", "words to go", "hover"])
def test_a_part_a_window_cannot_honour_is_refused_in_acts_own_words_and_what_follows_is_not_done(step, words):
    actions, refused = hands.as_actions([{"do": "click", "ref": 2}, step, {"do": "click", "ref": 3}])
    # The step before it still goes; the refused one and those after it do not, and nothing of it is dropped in silence.
    assert actions == [{"do": "press", "id": 2}]
    assert refused.startswith("[failed]") and refused.endswith("What came after it was not done")
    for word in words:
        assert word in refused, refused
    assert "ask_person" not in refused and " id" not in refused


def test_the_hands_limits_and_names_speak_to_both_ways_of_working_a_window(tmp_path):
    hand = hands.Hands(tmp_path, ask=lambda card: None, lang="en")
    hand.task = "save it"
    for exe, tier in (("C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", "view"),
                      ("C:\\Windows\\System32\\cmd.exe", "click")):
        hand.program = {"name": "It", "exe": exe}
        hand.grants.tier = lambda program, tier=tier: tier
        line = hand._limit("type")
        assert line and "ask_person" not in line and "end and say so" not in line, line

    window = SimpleNamespace(nodes={i: uia.Node(role="button", name="OK", where="") for i in (1, 2)}, words={},
                             unnamed=[], describe=lambda i: f'[{i}] button "OK"')
    with pytest.raises(uia.Refused) as several:
        hands.find(window, {"do": "press", "name": "OK"})
    assert "number in brackets" in str(several.value) and "the id" not in str(several.value)


def test_the_guide_names_open_look_and_act_for_pages_and_windows():
    assert "Pages and windows: open, look, act; use_program for a longer job in one program." in prompts.OWNER_TOOL_GUIDE
