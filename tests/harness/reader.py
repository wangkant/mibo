"""A stand-in for the model's one call a round that reads finds against what is on record of the person
(foryou.look, profile.ask with kind "keep"). Every other call goes on to the model the test set up, so a page's
scripted model still answers the calls it scripts."""
from __future__ import annotations

import json
import re

from mibo.feed import profile

# A home whose model is set up, for a round run without the app.
MODEL = {"LLM_API_KEY": "key", "LLM_BASE_URL": "https://model.example/v1", "LLM_MODEL": "stand-in"}


class FindReader:
    """`FindReader(monkeypatch)`. `reads`: by a find's title, the words it is about, read as about the first entry on
    record that holds them, or (entry id, words) as given; every other find is about none. `asked`: the titles of
    each call's finds. `fails`: the call raises, as a timeout does."""

    def __init__(self, monkeypatch):
        self.reads, self.asked, self.fails = {}, [], False
        self._ask = profile.ask
        monkeypatch.setattr(profile, "ask", self.ask)

    async def ask(self, runtime, home, values, kind, system, user, **told):
        if kind != "keep":
            return await self._ask(runtime, home, values, kind, system, user, **told)
        if self.fails:
            raise TimeoutError
        entries = re.findall(r"^([LFC]\d+) \([^)]*\): \x1e(.*?)\x1f$", user, re.M)
        finds = re.findall(r"^(\d+)\. \[\w+\] (.*)$", user, re.M)
        self.asked.append([title for _, title in finds])
        rows = []
        for n, title in finds:
            read = self.reads.get(title)
            entry, words = read if isinstance(read, tuple) else (next(
                (ident for ident, text in entries if read and read.casefold() in text.casefold()), None), read)
            rows.append({"n": int(n), "entry": entry, "words": words})
        return json.dumps({"finds": rows})
