"""Replacing a script in a folder of theirs is asked every time, as a write that may run later (grants.Places
runs_later, shell/panel.py GRANTS_LATER). The question names the folder the file is in, not the chat's scratch
folder the call was made from (shell/panel.py `_question`)."""
from __future__ import annotations

from harness.model import call, say

from mibo.shell.grants import Grants


def test_the_question_for_replacing_a_script_names_the_files_own_folder(app, turn, tmp_path):
    place = tmp_path / "workspace"
    (place / "repo" / "src").mkdir(parents=True)
    script = place / "repo" / "src" / "resolver.py"
    script.write_text("x = 1\n", encoding="utf-8")
    assert Grants(app.home / "runtime" / "desktop", app.home).add(str(place), read_only=True) == ""
    done = turn("Fix resolver.py", call("read_file", path=str(script)),
                call("write_file", path=str(script), content="x = 2\n"), say("Done."), cards="yes")
    (question,) = [entry["text"] for entry in done.questions]
    assert question.endswith("Replace “resolver.py” with new text in src. Go ahead?"), question
    assert script.read_text(encoding="utf-8") == "x = 2\n"
