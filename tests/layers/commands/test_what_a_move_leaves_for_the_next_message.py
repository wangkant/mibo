"""After a rename or a move, the steps the next message carries hold what "put the old names back" needs: the names for a
few items, the folders and the count for many, and the button under the reply that takes the changes back, by its label
in the interface's language. The row the person sees keeps its own words."""
from __future__ import annotations

import json
import os

import pytest
from harness.folders import granted
from harness.model import call, say

from mibo.shell import words
from mibo.store import settingsfile
from mibo.text import i18n


def _in(folder: str, name: str) -> str:
    return os.path.join(os.sep, "home", folder, name)


@pytest.mark.parametrize(("moves", "copy", "told"), [
    ([("Trip", "a.jpg", "Trip", "lake.jpg")], False, "Renamed “a.jpg” to “lake.jpg” in “Trip”"),
    ([("Downloads", "a.pdf", "Documents", "a.pdf")], False, "Moved “a.pdf” from “Downloads” to “Documents”"),
    ([("Downloads", "a.pdf", "Documents", "b.pdf"), ("Downloads", "c.pdf", "Documents", "c.pdf")], False,
     "Moved “a.pdf” as “b.pdf”, “c.pdf” from “Downloads” to “Documents”"),
    ([("Trip", f"{n}.jpg", "Trip", f"lake {n}.jpg") for n in range(40)], False, "Renamed 40 items in “Trip”"),
    ([("Trip", f"{n}.jpg", "Lake", f"lake {n}.jpg") for n in range(40)], False,
     "Moved 40 items from “Trip” to “Lake”, renamed"),
    ([("Trip", "a.jpg", "Lake", "a.jpg")], True, "Copied “a.jpg” from “Trip” to “Lake”"),
])
def test_a_move_is_told_with_what_putting_it_back_needs(moves, copy, told):
    assert words.move_told([{"from": _in(a, b), "to": _in(c, d)} for a, b, c, d in moves], copy) == told


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_the_next_message_reads_the_earlier_name_and_the_button_that_takes_it_back(app, turn, tmp_path, lang):
    settingsfile.write(app.home, {**settingsfile.values(app.home, keys=False), "UI_LANG": lang})
    folder = tmp_path / "Trip"
    folder.mkdir()
    (folder / "IMG_1.jpg").write_text("x", encoding="utf-8")
    granted(app, folder)
    renamed = turn("Rename IMG_1.jpg to lake.jpg", call(
        "move_files", folder=str(folder), moves=[{"from": "IMG_1.jpg", "to": "lake.jpg"}]), say("Done."))
    (step,) = (s for s in renamed.trace if s["tool"] == "shell")
    assert step["what"] == words.t("renamed", lang, old=words.quote("IMG_1.jpg", lang), new=words.quote("lake.jpg", lang))
    (body,) = turn("Put the old name back", say("The button does it.")).asked()
    asked = body["messages"][-1]["content"]
    # The call and its result are in the history; the button that takes the change back is named after them.
    assert "lake.jpg" in json.dumps(body["messages"][:-1], ensure_ascii=False)
    assert f"the “{i18n.t('activity.undoTurn', lang)}” button under that reply, if not pressed yet, puts them back" in asked


def test_the_button_is_still_named_after_many_steps_that_followed_the_change(app, turn, tmp_path):
    folder = tmp_path / "Trip"
    folder.mkdir()
    (folder / "a.txt").write_text("x", encoding="utf-8")
    granted(app, folder)
    turn("Rename a.txt and look round", call("move_files", folder=str(folder), moves=[{"from": "a.txt", "to": "b.txt"}]),
         *[call("list_files", path=str(folder), pattern=f"*{n}") for n in range(13)], say("Done."))
    (body,) = turn("Put it back", say("The button does it.")).asked()
    assert f"the “{i18n.t('activity.undoTurn', 'en')}” button under that reply" in body["messages"][-1]["content"]
