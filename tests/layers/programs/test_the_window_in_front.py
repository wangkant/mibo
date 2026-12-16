"""Only a `program` left out means the window in front (the tool says "Left out for the window in front"); a name
such as "this window" or "当前窗口" is looked for like any other, and when nothing answers to it the result says how
to mean the window in front, so the model learns it from the answer and not from a list of such words. The programs
on this computer are stand-ins; nothing is started."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import names
from mibo.desk.panel import Desk
from mibo.system import win32


@pytest.mark.parametrize("found", [names.Found(names=["Notepad"]), names.Found(names=["Notepad", "Paint"],
                                                                                 several=True)])
@pytest.mark.parametrize("said", ["this window", "当前窗口"])
def test_a_name_nothing_answers_to_says_to_leave_program_out_for_the_window_in_front(monkeypatch, found, said):
    asked = []
    monkeypatch.setattr(names, "find", lambda name: asked.append(name) or found)
    monkeypatch.setattr(win32, "ui_language", lambda: "en_US")
    done = Desk._window(SimpleNamespace(front=0), said)
    assert asked == [said] and done["status"] == "unfound"
    assert "window in front of them, use the tool again with program left out" in done["line"], done["line"]
