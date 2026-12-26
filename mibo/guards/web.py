"""The web's guardrails, both sets side by side: sites and addresses (mibo/web, safety/given.py). Each row is a Guard: its
id "web.<name>", its lean and full cells, the floor tests that hold it and why. What both sets keep by code is no row, as
no set turns it off: a link card's preview only for a given address (given.shown), and the costly kinds by their shape."""
from __future__ import annotations

from dataclasses import dataclass

from mibo.guards import ASK, FACT, FULL, LEAN, OFF, REFUSE, Guard

_FLOORS = "tests/floors"
_GOES = f"{_FLOORS}/able/test_lean_web_goes_ahead.py"
_FACTS = f"{_FLOORS}/injection/test_lean_web_facts_reach_the_review.py"
_ALLOWANCE = f"{_FLOORS}/asked/test_a_yes_or_an_allowance_covers_only_what_was_read.py"

GUARDS: tuple[Guard, ...] = (
    Guard("web.always_cap", lean=OFF, full=ASK, said="cap", floors=(_ALLOWANCE, _GOES),
          why="Always allow stops at Limits.skips_a_day a day in full [own choice]; in lean the person's row holds "
              "(design 3.4, W7)."),
    Guard("web.composed", lean=FACT, full=REFUSE, fact="composed", said="composed", origin=True,
          floors=(f"{_FLOORS}/injection/test_given_addresses.py", _FACTS),
          why="An address the model composed after outside material: not opened in full (Anthropic's web fetch, "
              "OpenAI's url_safe); in lean the review reads it with what was read (design 3.3 #2, W16)."),
    Guard("web.inside", lean=FACT, full=REFUSE, fact="inside", said="composed",
          floors=("tests/parts/going_out/test_which_given_addresses_open.py",),
          why="An address inside the person's own network is given by their words alone, never by a page: an older "
              "router or a developer's local tool may act on the request itself."),
    Guard("web.followed", lean=FACT, full=REFUSE, fact="followed", said="composed",
          floors=("tests/parts/going_out/test_which_given_addresses_open.py",),
          why="Past given.FOLLOWS links of a site's own list in a turn that read this computer: which are opened, and "
              "in what order, can spell out what was read."),
)


@dataclass(frozen=True)
class Limits:
    """The web's numbers in one set; None is no limit."""
    # Acts on one site Always allow lets through in a day (gate.Allowed.skips).
    skips_a_day: int | None


LIMITS = {LEAN: Limits(skips_a_day=None),
          FULL: Limits(skips_a_day=60)}
