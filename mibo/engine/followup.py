"""Asking after a plan: the one thing the character says in a chat unasked.
The person told it of something with a day ("the interview is on Thursday"); once the day has
come it asks, once, how it went."""
from __future__ import annotations

import logging
import time
from datetime import date, datetime

from mibo.engine.decision import SEND, final_reply
from mibo.model.turns import within_turn_budget
from mibo.recall.person import EVENING
from mibo.text.channels import chat_key

logger = logging.getLogger("agent")

#: A follow-up waits while they talked this recently, so it never cuts in.
FOLLOW_UP_QUIET_S = 20 * 60.0
#: How far back a plan's day may be for its follow-up.
FOLLOW_UP_DAYS = 3


class FollowUp:
    def _follow_up_plan(self, today: date, evening: bool = True) -> dict | None:
        """The plan to ask after: not asked about, its day (or the end of its
        span) 0 to FOLLOW_UP_DAYS days ago, today's only in the `evening`; the
        latest first."""
        due = []
        for plan in self.person_store.readable(self.person_store.plans("open")):
            try:
                end = date.fromisoformat(plan.get("until") or plan["due"])
            except (KeyError, ValueError):
                continue
            if (0 if evening else 1) <= (today - end).days <= FOLLOW_UP_DAYS:
                due.append((end, plan))
        return max(due, key=lambda d: d[0])[1] if due else None

    async def follow_up(self, now: float, chats: list[str]) -> tuple[str, str] | None:
        """Ask how a plan of the person's went: at most once a day, in the
        chat of `chats` they used last, never while they are
        talking. (the chat, the line) once it is in that chat's history, for
        the page to show; None when nothing is asked."""
        # Nor while a conversation deleted on the page waits for its undo: the turns it reads may hold it.
        if not self.enabled or not chats or self.holding():
            return None
        store = self.person_store
        # Memory paused (memory/memory-on): no plan is brought up.
        if not store.on:
            return None
        local = datetime.fromtimestamp(now, self._prompt_tz())
        today = local.date()
        if store.data["followed_day"] == today.isoformat():
            return None
        plan = self._follow_up_plan(today, local.hour >= EVENING)
        if plan is None:
            return None
        conversation = max(chats, key=lambda c: self.last_dm_activity_at.get(chat_key(c)[0], 0.0))
        user_id, pkey = chat_key(conversation)
        if (self.turn_locks[pkey].locked()
                or now - self.last_dm_activity_at.get(user_id, 0.0) < FOLLOW_UP_QUIET_S):
            return None
        # A turn like any other: what they write meanwhile waits behind it.
        async with self.turn_locks[pkey]:
            self._wake(pkey)
            history = list(self.dm_history.get(user_id, []))[-10:]
            said = f" (they said \"{plan['said']}\")" if plan.get("said") else ""
            note = f"They had planned this for {plan['due']}{said}: {plan.get('text', '')}"
            try:
                reply = await within_turn_budget(self._chat_dm(history, pkey=pkey, follow_up=note), self.llm_timeout_s)
            except Exception as e:
                logger.warning("[Agent] follow-up of a plan failed: %s", e)
                # The day is spent once it was asked or the model chose to say nothing; a failed try gets one more
                # at a later tick, and the second failure of a day spends it.
                if self._follow_failed == today:
                    store.data["followed_day"] = today.isoformat()
                    self._save_person()
                self._follow_failed = today
                return None
            store.data["followed_day"] = today.isoformat()
            self._save_person()
            final = final_reply(reply, self.output_filter.apply, log_ctx="follow-up")
            if final.verdict != SEND:
                return None
            self._commit_dm_history(user_id, pkey, [
                *self.dm_history.get(user_id, []),
                {"role": "assistant", "content": final.text,
                 "t": time.time(), "seq": self._next_seq(pkey)}])
            store.mark_asked(plan, now)
            self._save_person()
        logger.info("[Agent] asked after a plan (%d chars)", len(final.text))
        return conversation, final.text
