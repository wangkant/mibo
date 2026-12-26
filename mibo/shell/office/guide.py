"""How a deck, a Word document or a workbook is made well here, and how one that is there is changed (guides/), given with the
answers of the tools that make them when it is needed, one way at a time: by a script of the model's own (run_python's `guide`),
or from Markdown (a write_file with nothing in it) for a quick plain one and for a model that would not get far with scripts
(shell/tool.py _by_markdown). A first new file made before either was read is answered with the way that suits the model, as
Claude Code's Write refuses a file the session has not read; the first read_file of a kind with how such a file is changed."""
from __future__ import annotations

import functools
import re
from pathlib import Path

GUIDES = Path(__file__).with_name("guides")
SCRIPT, MARKDOWN = "with run_python", "from Markdown"
_FOLDERS = {SCRIPT: "script", MARKDOWN: "markdown"}
_CHANGING = "\n## Changing\n"
_HEAD = "This is how a new {kind} is made {way}."
_HANDED = re.compile(r"\bThis is how a new (\.\w+) is made (with run_python|from Markdown)\.")
_SHOWN = {".pptx": ("python-pptx", "slides"), ".docx": ("python-docx", "pages"), ".xlsx": ("openpyxl", "sheets")}
_ROUNDS = (" Work in rounds: write it with {library}, `show` the {parts}, look at every one as a stranger would, and change the "
           "script (edit_file, then run it by its name) until there is nothing left to better.")
_UNSEEN = (" No picture of it can be shown to you: keep the layouts plain, with room to spare, work out in the script where each "
           "thing and its words end, read the file back with {library}, and mend what the answer tells of it.")
_QUICK = " A quick plain one can also be written in Markdown: write_file it with content empty for how."
# The app's own layouts hold the words where nobody sees them spill.
_QUICK_UNSEEN = {".pptx": " Markdown (write_file it with content empty for how) has the app fit the words into its own layouts: "
                          "the surer way where a slide holds much."}
_PLAIN = (" It is the quick plain way: one to present, to hand in or with a design, charts or pictures of its own is made with "
          "run_python (its `guide`).")
_ONLY = " Follow it: open no Office program and write no script for it, and say so when they ask for what it cannot hold."


@functools.cache
def _parts(way: str, ext: str) -> tuple[str, str]:
    making, _, changing = (GUIDES / _FOLDERS[way] / f"{ext[1:]}.md").read_text(encoding="utf-8").partition(_CHANGING)
    return making.strip(), changing.strip()


def making(ext: str, given: set, way: str, *, alone: bool = False, seen: bool = True) -> str:
    """How a new file of kind `ext` is made that way; the turn has read it from now on. `alone`: the only way for this model;
    `seen`: pictures of what it makes can be shown to it."""
    given.update({ext, (way, ext)})
    library, parts = _SHOWN[ext]
    about = (_ONLY if alone else _PLAIN) if way == MARKDOWN else (
        _ROUNDS + _QUICK if seen else _UNSEEN + _QUICK_UNSEEN.get(ext, _QUICK)).format(library=library, parts=parts)
    return _HEAD.format(kind=ext, way=way) + about + "\n\n" + _parts(way, ext)[0]


def changing(ext: str, given: set, way: str) -> str:
    """What read_file adds to the first file of the kind the turn reads: what edit_file does with it, and what that way adds."""
    if ("changing", ext) in given:
        return ""
    given.add(("changing", ext))
    shared = (GUIDES / "changing" / f"{ext[1:]}.md").read_text(encoding="utf-8").strip()
    return f"\n\n{shared}\n{_parts(way, ext)[1]}"


def cut_out(convo: list, brought: dict, cut: set, given: set) -> None:
    """Called once a turn's request is fitted (engine/loop.py): what an older result said of a making, now cut by the fit
    (context.Fit), is no longer read, so the next new file of that kind is answered with it whole again. `brought` keeps,
    by id, each result and what it told, read while it is the newest; one cut as it came in counts as read, since
    handing it again would be cut the same way."""
    for message in convo:
        if message.get("role") == "tool" and id(message) not in brought:
            brought[id(message)] = (message, _HANDED.findall(str(message.get("content") or "")))
    for key, (message, told) in brought.items():
        if told and key in cut:
            given.difference_update({mark for ext, way in told for mark in (ext, (way, ext))})
            brought[key] = (message, [])
