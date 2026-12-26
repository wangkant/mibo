"""What an act in another program's window costs, as the reviewer reads it, put onto the act's card: shared by the
desk's gate (desk/gate.py) and acting by picture (see/act.py)."""
from __future__ import annotations

from mibo.safety.cardwait import costly_read


def reviewed_as(kind: str) -> str:
    """The kind an act goes to the reviewer as. A press nothing here reads may send something out of the window:
    it is judged as an outward act, and so held as one once the turn read material and the person's words do not
    name the window (crossing.held)."""
    return "outward" if kind == "press" else kind


def read_onto(card: dict, verdict) -> str:
    """The reviewer's reading of an act put onto its card (cardwait.costly_read): what the
    act does; a cost it read makes the card that cost's, asked every time and reached by no earlier yes
    (cardwait.reaches); a reviewer that gave no full reading, or was not reached for one, leaves the card unread.
    `verdict` is None when nobody reviewed it. The card's kind then."""
    if verdict is not None:
        costly_read(card, {"does": verdict.does, "costly": verdict.costly, "unread": verdict.unread})
    return card["kind"]
