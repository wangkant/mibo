"""The web's behaviours of the full set alone, reached through guards.older("web"): in the lean set each hook returns
None at the same point, so a boolean hook reads as "no" and a step goes on as the lean set has it."""
from __future__ import annotations

from mibo.safety.crossing import EARLIER


class Older:
    """One method a behaviour."""

    def judge(self, ask):
        """The page judge's model call for a page whose structure cannot tell what it asks (pagejudge.judge); in the
        lean set the main model reads the page itself."""
        return ask

    def sticky(self, store, conversation: str, read: dict) -> bool:
        """Outside material read once marks the whole conversation for composed addresses (given.Given.steered, and
        crossing.EARLIER in the turn's record); in the lean set the turn's material of any kind counts
        (given.opens)."""
        return store.steered(conversation) or bool(read.get(EARLIER))
