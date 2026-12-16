"""What an act in another program's window costs, as the reviewer reads it, put onto the act's card: shared by the
desk's gate (desk/gate.py) and acting by picture (see/act.py)."""
from __future__ import annotations

from mibo.safety.cardwait import UNREAD, reviewed_risk
from mibo.web.opoutside import costly_read

# The key of a cost-only reading (`cost_action`); review.messages shows the reviewer named fields alone, never it.
COST_ONLY = "cost_only"


def reviewed_as(kind: str) -> str:
    """The kind an act goes to the reviewer as. A press nothing here reads may send something out of the window:
    it is judged as an outward act, and so held as one once the turn read material and the person's words do not
    name the window (crossing.held)."""
    return "outward" if kind == "press" else kind


def cost_unread(verdict) -> bool:
    """Code's floor asked about the act before the reviewer was reached (the turn read material and the window is
    not named, a link the person did not give): nobody has read what it costs yet. The gate then asks the reviewer
    for that reading alone, as a plain press with no text (`cost_action`), for the card: without it a payment
    would be asked as an ordinary step, which an earlier yes of the turn reaches."""
    return verdict is not None and verdict.by == "code" and verdict.decision == "ask" and verdict.key != "cap"


def cost_action(action: dict) -> dict:
    """`action` as the reviewer is shown it for its cost alone: a press, which code's floor on an outward act and
    on outgoing text does not stop. COST_ONLY marks it for a tally of its own (desk/panel.Desk.review): nothing is
    passed by it, so it spends none of the day's passes and counts in no row of refusals."""
    return {**action, "kind": "press", "text": "", COST_ONLY: True}


def risk_read(kind: str, read) -> str:
    """The risk a press is asked as by the reviewer's reading of it (cardwait.reviewed_risk): the cost it read, on
    its own when it gave no full reading or code's floor stopped that reading too, else as its kind."""
    return UNREAD if cost_unread(read) else reviewed_risk(kind, read)


def read_onto(card: dict, verdict) -> str:
    """The reviewer's reading of an act put onto its card as a page's card takes it (web/opoutside.costly_read):
    what the act does; a cost it read makes the card that cost's, asked every time and reached by no earlier yes
    (cardwait.reaches); a reviewer that gave no full reading, or was not reached for one, leaves the card unread.
    `verdict` is None when nobody reviewed it. The card's kind then."""
    if verdict is not None:
        costly_read(card, {"does": verdict.does, "costly": verdict.costly,
                           "unread": verdict.unread or cost_unread(verdict)})
    return card["kind"]
