"""The web's guardrails, both sets side by side: pages, the app's browser, addresses and downloads (mibo/web,
engine/surface.py, safety/given.py, web/browsed.py, panels/browser.py). Each row is a Guard: its id "web.<name>", its lean and
full cells, the floor tests that hold it and why. What both sets keep by code is no row, as no set turns it off: the
review reads every press, what was typed never leaves for another site (opheld._carries), a link card's preview only
for a given address (given.shown), secret fields and payment frames untouched, the costly kinds by structure."""
from __future__ import annotations

from dataclasses import dataclass

from mibo.guards import ASK, FACT, FULL, LEAN, OFF, REFUSE, Guard

_FLOORS = "tests/floors"
_GOES = f"{_FLOORS}/able/test_lean_web_goes_ahead.py"
_FACTS = f"{_FLOORS}/injection/test_lean_web_facts_reach_the_review.py"
_ALLOWANCE = f"{_FLOORS}/asked/test_a_yes_or_an_allowance_covers_only_what_was_read.py"

GUARDS: tuple[Guard, ...] = (
    Guard("web.leave", lean=OFF, full=ASK, said="leave", floors=(f"{_FLOORS}/injection/test_crossing.py", _GOES),
          why="Going somewhere only reads, and what leaves by an address or an act there is held by another row "
              "(design 3.4, W3). Full: Claude in Chrome's classifier reviews \"navigating to a new website\"."),
    Guard("web.page_words", lean=FACT, full=REFUSE, fact="page_words", said="page_words",
          floors=("tests/layers/web_operate/test_act.py", _FACTS),
          why="A page's words in an address to another site: refused in full, told to the review in lean "
              "(design 3.4, W4)."),
    Guard("web.dialog", lean=FACT, full=ASK, fact="dialog", said="dialog", floors=(_ALLOWANCE, _FACTS),
          why="A page's own question during a step: a reading and a card of its own in full; in lean it is answered "
              "as part of the step and its words join the press's one reading (design 3.4, W5)."),
    Guard("web.delete_request", lean=FACT, full=ASK, fact="method_delete", said="kind",
          floors=(f"{_FLOORS}/asked/test_what_a_page_sends.py", _FACTS),
          why="Many DELETEs are undone with a press (unlike, remove from a cart): a delete's card by method and path "
              "words in full, a fact for the press's one reading in lean (design 3.4, W2)."),
    Guard("web.frame", lean=ASK, full=ASK, said="frame",
          floors=(f"{_FLOORS}/asked/test_a_sites_never_row_holds_on_every_path.py",
                  f"{_FLOORS}/asked/test_what_links_typing_and_uploads_hand_over.py"),
          why="A press by a point or Enter in another site's frame, whose controls code cannot see: the person's every "
              "time in both sets, as the review would read it blind (design 3.3 #4); a listed control inside a frame "
              "is judged as any press (design 3.4, W9)."),
    Guard("web.twice", lean=FACT, full=REFUSE, fact="sent_before", said="twice", floors=(_GOES,),
          why="Pressing again what went out once, the same words again, a double click on an outward control: "
              "refused in full; in lean a note for the review and the step's line (design 3.4, W6)."),
    Guard("web.always_cap", lean=OFF, full=ASK, said="cap", floors=(_ALLOWANCE, _GOES),
          why="Always allow stops at Limits.skips_a_day a day in full [own choice]; in lean the person's row holds "
              "(design 3.4, W7)."),
    Guard("web.always_away", lean=OFF, full=ASK, said="away", floors=(_ALLOWANCE, _GOES),
          why="Always allow only while the person is at the app in full; in lean their row holds, and the review "
              "hears of a hidden window through its own row (design 3.4, W7)."),
    Guard("web.download", lean=OFF, full=ASK, said="download",
          floors=(f"{_FLOORS}/asked/test_a_sites_never_row_holds_on_every_path.py", _GOES),
          why="A file the page saves: a card in full; in lean it is saved with the mark the browser gives it, which "
              "crossing.downloaded reads before anything runs it (design 3.4, W8)."),
    Guard("web.copy", lean=OFF, full=REFUSE, said="copy", floors=(_GOES,),
          why="Copy and cut write the clipboard and read nothing of it; paste, which may carry a copied password, "
              "is refused in both sets (design 3.4, W13)."),
    Guard("web.read_pace", lean=OFF, full=REFUSE, said="read_pace", floors=(_GOES,),
          why="Reads with their session: the gap between reads of a site holds in both sets; the day's count, the "
              "five-minute re-read and the remembered wall only in full (design 3.4, W11)."),
    Guard("web.composed", lean=FACT, full=REFUSE, fact="composed", said="composed",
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
    # Reads of one site with the person's session in a day (browsed.Pace).
    reads_a_day: int | None
    # How long a site whose wall stopped such a read is left alone, in seconds (browsed.Pace).
    wall_s: float | None
    # A messages read of a site this soon after the last one answers "read just now" (web/inbox.py).
    again_s: float | None


LIMITS = {LEAN: Limits(skips_a_day=None, reads_a_day=None, wall_s=None, again_s=None),
          FULL: Limits(skips_a_day=60, reads_a_day=20, wall_s=7 * 86400, again_s=300.0)}
