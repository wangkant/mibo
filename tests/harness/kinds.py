"""A stand-in for the model that reads what kind a program is (mibo/desk/kind.py): it answers by the file's
description, or by the Start name it is shown, from a table, keeps every request it was shown, and never calls a model;
it reads a window's title from a table of its own. `programs` makes stand-in program files whose version resource
Windows would read as the descriptions given."""
from __future__ import annotations

import json
from pathlib import Path


class Reader:
    """The kind model: `kinds` by Start name or description ("other" for one in neither), or `answer` word for word
    every time; a title by `titles` ("none" for one not in it). Kind requests go to `requests` and `raw`, titles to
    `titled`."""

    def __init__(self, kinds: dict[str, str] | None = None, answer: str | None = None,
                 titles: dict[str, str] | None = None):
        self.kinds, self.answer, self.titles = kinds or {}, answer, titles or {}
        self.requests: list[dict] = []
        self.raw: list[list] = []
        self.titled: list[str] = []

    async def __call__(self, system: str, messages: list) -> str:
        from mibo.desk import kind
        shown = json.loads(messages[-1]["content"])
        if system == kind.TITLE_SYSTEM:
            self.titled.append(shown["title"])
            return json.dumps({"shows": self.titles.get(shown["title"], "none")})
        assert system == kind.SYSTEM
        self.raw.append(messages)
        self.requests.append(shown)
        known = self.kinds.get(shown.get("start", "")) or self.kinds.get(shown["description"], "other")
        return self.answer if self.answer is not None else json.dumps({"kind": known})


def programs(folder: Path, monkeypatch, *descriptions: str) -> dict[str, str]:
    """A program file under `folder` for each description, {description: its path}; Windows' version resource of
    each reads as that description."""
    from mibo.system import win32
    made = {}
    for n, description in enumerate(descriptions):
        path = folder / f"app{n}" / f"app{n}.exe"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(description.encode("utf-8"))
        made[description] = str(path)
    facts = {path.lower(): {"FileDescription": d, "ProductName": d, "CompanyName": "Stand-in Ltd"}
             for d, path in made.items()}
    monkeypatch.setattr(win32, "file_facts", lambda exe: facts.get(str(exe).lower(), {}))
    return made
