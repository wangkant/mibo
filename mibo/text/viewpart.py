"""How much of a view of a page or a window one look carries, and a part of it: the lines of one id, of the controls, or
those holding some words. Pages and windows are printed in one grammar: `[id] role "name" = value states`."""
from __future__ import annotations

import re

from mibo.text.pagewords import clip, fold, well_formed

# What a state the model sees may hold, characters: for the least able model, and the most for one whose context
# window has room, as browser-use gives tens of thousands.
STATE_MAX = 6000
STATE_MOST = 20_000
# A line with an id on it, and how many lines a look's find returns (read_page's find: up to 20).
ID_LINE = re.compile(r"\*?\[\d+\]")
FIND_MAX = 20


def view_of(lines: list[str], spans: dict, *, ref: int | None = None, interactive: bool = False, find: str = "",
            start: int = 0, most: int = STATE_MAX) -> tuple[str, str]:
    """A part of a print's uncut lines, a page's or a window's (system/uia.py prints windows in the same grammar), as
    the snapshot tools give one: `ref` the lines of one id and under it (`spans`), `interactive` only the lines of
    ids, `find` the id lines holding these words (FIND_MAX, as read_page's find), `start` the lines from that one
    (1 for the first). (the lines, what was left out)."""
    numbered = list(enumerate(lines, 1))
    if ref is not None:
        if ref not in spans:
            return "", f"no ref {ref} in the last look; look again for the refs now"
        a, b = spans[ref]
        numbered = numbered[a:b]
    if interactive:
        numbered = [(n, x) for n, x in numbered if ID_LINE.match(x)]
    if find:
        want = [w for w in fold(find).split() if w]
        # Words are looked for in what a line says, not in its ref.
        hits = [(n, x) for n, x in numbered if want and all(w in fold(ID_LINE.sub("", x, 1)) for w in want)]
        ids = [(n, x) for n, x in hits if ID_LINE.match(x)]
        numbered = (ids or hits)[:FIND_MAX]
        more = len(ids or hits) - len(numbered)
        if not numbered:
            return "", f"no line holds “{clip(find, 60)}”"
    numbered = [(n, x) for n, x in numbered if n >= start]
    shown, size = [], 0
    for n, x in numbered:
        size += len(x) + 1
        if size > most:
            break
        shown.append((n, x))
    left = []
    if find and more > 0:
        left.append(f"{more} more lines hold these words (report_limit)")
    if len(shown) < len(numbered):
        left.append(f"lines {numbered[len(shown)][0]}-{numbered[-1][0]} are not shown (report_limit): look "
                    f"from {numbered[len(shown)][0]} goes on")
    return well_formed("\n".join(x for _, x in shown)), "; ".join(left)
