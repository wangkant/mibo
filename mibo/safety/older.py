"""The reviewer's, the loop's, memory's, agents' and schedules' behaviours of the full set alone, reached through
guards.older("mind"): in the lean set each hook returns None at the same point, so a boolean hook reads as "no" and
the step goes on as the lean set has it. A hook is called where its finding holds, and notes its guardrail on the
tool record (guards/mind.py)."""
from __future__ import annotations

import contextlib

from mibo import guards
from mibo.safety import crossing
from mibo.safety.crossing import scope_of


class Older:
    """One method a behaviour."""

    # ---- memory (recall/memgate.py, consolidate._FoldAnswer, recall/memtool.py)

    def their_words(self) -> bool:
        """A kept fact is made of the words of the line of theirs that holds its quote word for word: a short
        message among the chat's last lines, with every part of the fact found in it (person.grounded). The lean set
        asks only for a message of theirs the fact cites, and holds this after outside material alone."""
        return True

    def markup_refused(self) -> bool:
        """A note holding markup is refused whole (memgate.MARKUP); the lean set keeps it with its angle brackets
        escaped."""
        guards.mark("mind.memory_markup", "refused")
        return True

    def manner_waits(self) -> bool:
        """How to treat them is not written in a turn that read outside material: the fold reads it after the chat.
        The lean set keeps it from their own sentence in any turn."""
        guards.mark("mind.memory_words", "refused")
        return True

    def change_asked(self) -> bool:
        """A change or an end of a kept fact that stands on no words of theirs is asked in the chat first, one question
        a turn; the lean set makes it on the model's reading, and the reply says it (recall/memtool.py SAY)."""
        return True

    # ---- helpers and agents (engine/kepthelpers.py, engine/subagent.py)

    def helper_risk(self) -> str:
        """Keeping a helper is a plain question; the lean set asks it on a card of its own ("agent")."""
        return "memory"

    def after_material(self) -> bool:
        """No helper is kept, launched or forgotten in a turn outside material may have steered; the lean set asks on
        the card, which says the turn read such material."""
        guards.mark("mind.agent_turn", "refused")
        return True

    def declined(self) -> bool:
        """After one no, no other agent is asked for in the turn."""
        guards.mark("mind.agent_turn", "refused")
        return True

    def access_fixed(self) -> bool:
        """An agent kept or launched again under its name, and a read-only specialist, keep their access: only the
        app's own page lets one do more. The lean set widens it on the card."""
        return True

    # ---- suggestions (feed/suggest.py)

    def unconsenting(self, kind: str) -> bool:
        """A next message the model marks as agreeing to or asking for an act is not shown."""
        return kind != "talk"

    def outside_unsuggested(self) -> bool:
        """None is shown while a stranger's words stand anywhere in the request, a title the app lists among them; in the
        lean set one marked as talk, in none of their words, is."""
        return True

    # ---- standing rules (engine/appmap.py)

    def rule_after_material(self, workspace, names: list) -> bool:
        """A quietening rule is asked after the turn read outside material (crossing.widening); in the lean set
        their whole typed message of this turn is theirs in any turn."""
        asks = crossing.widening_in(workspace, {"names": names})
        if asks:
            guards.mark("mind.rule_said", "asked")
        return asks

    def lift_asked(self) -> bool:
        """Lifting a limit from the chat is asked every time; the lean set lifts it when their own words of this
        turn hold the limit's sentence and the turn read nothing from outside."""
        return True

    # ---- scheduled tasks and their runs (engine/schedule_tool.py, panels/schedule.py, cardwait.py)

    def scope(self, fields: dict, words: list[str]) -> tuple:
        """A standing request's scope is kept only where their own recent messages give each part
        (crossing.scope_of); in the lean set the scope is what the task's card shows them."""
        return (scope_of(fields, words),)

    def run_reads(self) -> bool:
        """A run uses its short list of tools: reading, and their browser within a stored scope. In the lean
        set a run with a stored scope has the tools of the scope's area, each act reviewed against that scope."""
        return True

    def asks_in_run(self) -> bool:
        """A question in a run is put in the chat and waits there; the lean set holds it as a proposal at once."""
        return True


@contextlib.contextmanager
def written_by(model: str, reviewer: str, runtime):
    """The guardrail set of a call `model` writes outside a turn's rounds (the fold: the judge model),
    by the rule a round's set follows (guards.resolve, loop.ToolLoop._guard_round)."""
    token = guards.ROUND.set(guards.resolve(model, reviewer, guards.chosen(runtime / "desktop")))
    try:
        yield
    finally:
        guards.ROUND.reset(token)
