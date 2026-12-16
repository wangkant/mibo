"""What the character reads of what its person is doing (system/activity.py) and says of it (feed/remarks.py): the kind
comes from which program is in front, never from what its window or page holds; every kind has a phrase the
model is told; the line is always the model's, and without a model, or when its call fails, none is said."""
from __future__ import annotations

import asyncio

import pytest
from harness.model import fail, text

from mibo.feed import remarks
from mibo.system import activity

NOW = 1_800_000_000
DUE = {"kind": "start", "activity": "coding", "minutes": 12}


@pytest.mark.parametrize("program, title, kind", [
    ("chrome.exe", "Homework 3 - Gradescope - Google Chrome", "browsing"),
    ("chrome.exe", "Google Meet - abc-defg-hij", "browsing"),
    ("WINWORD.EXE", "Lab report.docx - Word", "writing"),
    ("wps.exe", "budget.xlsx - WPS Office", "writing"),
    ("POWERPNT.EXE", "Lecture 4.pptx - PowerPoint", "studying"),
    ("WeChat.exe", "视频通话", "chatting"),
    ("Zoom.exe", "", "meeting"),
    ("ApplicationFrameHost.exe", "Netflix", "video"),
    ("javaw.exe", "Minecraft 1.21", "gaming"),
    ("unknown-tool.exe", "Homework 3", "none"),
])
def test_the_kind_is_the_programs_and_no_title_says_more(program, title, kind):
    assert activity.classify(program, title) == kind


def test_every_kind_a_program_gives_has_a_phrase_the_model_is_told():
    kinds = {activity.classify(name, "") for name in activity.PROGRAMS} | {"meeting", "gaming", "none"}
    assert kinds <= set(remarks.DOING), kinds - set(remarks.DOING)


def test_without_a_model_or_when_its_call_fails_no_line_is_said(tmp_path, model):
    values = {"LLM_API_KEY": "key", "LLM_BASE_URL": model.url, "LLM_MODEL": "scripted"}
    assert asyncio.run(remarks.write(tmp_path, {}, DUE, NOW)) == ""
    line = "Coding again? Hope the bugs behave today."  # copy: voice
    model.script(fail(401), text(line))
    assert asyncio.run(remarks.write(tmp_path, values, DUE, NOW)) == ""
    assert asyncio.run(remarks.write(tmp_path, values, DUE, NOW)) == line
    # The model is told the kind of activity and how long, and nothing of what the window holds.
    assert "writing code for about 12 minutes" in model.asked()[-1]["body"]["messages"][-1]["content"]
