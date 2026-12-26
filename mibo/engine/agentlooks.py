"""How the agents of theirs look: each is a thing of its work with Mibo's eyes (static/welcome/agentlooks.js draws it), as
{"kind", "colour", "finish"}, kept with the agent, whatever becomes of its name and instructions. No two look alike: the
first of a kind is painted, the second has a white shell, the third is deep, and the next colour begins the same way."""
from __future__ import annotations

import functools
import hashlib
import re

from mibo.text import chatlangs, i18n
from mibo.text.textproc import CJK_LETTERS

OTHER = "other"
# Each beside those nearest to it in its work, as the menu offers them (`near`), with the colour it starts from.
_FIRST_COLOUR = {
    "papers": "coral", "study": "purple", "research": "pink", "data": "teal", "reports": "teal", "writing": "gold",
    "translation": "green", "languages": "teal", "travel": "blue", "calendar": "coral", "mail": "blue", "files": "orange",
    "code": "purple", "film": "blue", "pictures": "pink", "news": "blue", "shopping": "pink", "price": "green",
    "money": "gold", "law": "purple", "health": "coral", "cooking": "green", "home": "orange", "children": "orange"}
KINDS = (*_FIRST_COLOUR, OTHER)
COLOURS = ("coral", "orange", "gold", "green", "teal", "blue", "purple", "pink")
FINISHES = ("painted", "white", "deep")
# The next colour is this many further on, so two of a kind in colours side by side come late.
_COLOUR_STEP = 3


def choose(kind: str, taken: list[dict], ident: str = "", colour: str = "", finish: str = FINISHES[0]) -> dict:
    """The first look of `kind` not among `taken`, from `colour` and `finish` on; without a colour from the kind's own, and
    for a kind of its own from one that the agent's id gives."""
    seed = COLOURS[hashlib.sha256(ident.encode()).digest()[0] % len(COLOURS)]
    first = COLOURS.index(colour or _FIRST_COLOUR.get(kind, seed))
    looks = [{"kind": kind, "colour": COLOURS[(first + _COLOUR_STEP * step) % len(COLOURS)],
              "finish": FINISHES[(FINISHES.index(finish) + turn) % len(FINISHES)]}
             for step in range(len(COLOURS)) for turn in range(len(FINISHES))]
    return next(look for look in looks if look not in taken)


def near(own: dict, taken: list[dict]) -> list[dict]:
    """The five looks the menu shows first for an agent that looks like `own`: two more of its kind, then three kinds near it."""
    same = choose(own["kind"], [*taken, own], colour=own["colour"])
    place, ring = KINDS.index(own["kind"]), KINDS[:-1]
    return [same, choose(own["kind"], [*taken, own, same], colour=own["colour"]),
            *(choose(ring[(place + step) % len(ring)], taken) for step in (1, -1, 2))]


@functools.cache
def _kind_names() -> tuple[dict[str, str], re.Pattern]:
    """Every kind by its name in each language of the interface, and what finds one: whole between letters, anywhere
    in a script written without spaces."""
    kinds = {name.casefold(): kind for code in chatlangs.CODES
             for kind, name in i18n.catalog(code)["agents"]["looks"]["kinds"].items() if kind != OTHER}
    letter = rf"[^\W\d_{CJK_LETTERS}]"
    longest = sorted(kinds, key=len, reverse=True)
    return kinds, re.compile("|".join(re.escape(name) if re.match(f"[{CJK_LETTERS}]", name)
                                      else rf"(?<!{letter}){re.escape(name)}(?!{letter})" for name in longest))


@functools.lru_cache(maxsize=64)
def kind_of(said: str, name: str, task: str) -> str:
    """The kind the model `said`, else the first whose own name stands in the agent's name or, after it, its instructions."""
    if said in KINDS:
        return said
    kinds, names = _kind_names()
    found = names.search(name.casefold()) or names.search(task.casefold())
    return kinds[found[0]] if found else OTHER
