"""What past material a turn sees: examples and memories."""
from __future__ import annotations

import time
from datetime import tzinfo

from mibo.model import embeddings
from mibo.text import channels, ranking
from mibo.text.clock import env_tz
from mibo.text.textproc import focus_tokens

#: Lines of their past chats a message brings, for a model that does not search them itself ([own choice]).
_LOG_LINES = 3
# A message of this many terms or fewer says too little to rank on alone.
_FEW_TERMS = 3
# How much the turn before counts beside the message: when it says little, and when it says more.
_LEANS, _FOLLOWS = 0.8, 0.25


def turn_before(turns: list, text: str, lang: str) -> tuple[str, float]:
    """What the last exchange before `text` adds to its ranking, and its weight: much for a message that says little
    by itself ("what about the second one", "why"), a little otherwise, as a retriever condenses a follow-up with the turn before it
    (LangChain's history-aware retriever) [own choice: by how much the message says, not by which words]."""
    said = [(str(m.get("role") or ""), str(m.get("content") or "")) for m in turns[-2:]
            if isinstance(m, dict)]
    if not any(t.strip() for _, t in said):
        return "", 0.0
    leans = len(ranking.plain_terms(focus_tokens(text, lang))) <= _FEW_TERMS
    return "\n".join(t for _, t in said), _LEANS if leans else _FOLLOWS


class Retrieval:
    def _turn_before(self, conv: str, text: str) -> tuple[str, float]:
        """`turn_before` of a one-on-one chat's last exchange; a room has none."""
        user = channels.dm_user(conv)
        if not user or not text.strip():
            return "", 0.0
        return turn_before(self.dm_history.get(user) or [], text, self.agent_lang)

    def _recall_text(self, conv: str, text: str) -> str:
        """What a message is embedded as for recall: with the turn before when it leans on it."""
        before, weight = self._turn_before(conv, text)
        return f"{before}\n{text}" if weight >= _LEANS else text

    async def _prepare_retrieval(self, focus_text: str, memory_key: str = "") -> None:
        """Embed the query before the prompt is built; what the day's block
        ranks is backfilled in the background. Never raises."""
        if self.vectors.due:
            await self.vectors.prepare(lambda: (focus_text, self._recall_text(memory_key, focus_text)))

    def _vector_texts(self) -> dict[str, str]:
        """What the vectors backfill (embeddings.Vectors), by text key: what the character read, for the day's
        block (today.py), and the kept facts, for the person's block."""
        wanted: dict[str, str] = {}
        from mibo import today
        from mibo.store.library import Library
        for item in today._items(Library(today.runtime_of(self))):
            text = today.vector_text(item)
            wanted[embeddings.text_key(text)] = text
        # The kept facts too, while memory is in use; a forgotten one's vector goes with the prune.
        if self.person_store.on:
            for fact in self.person_store.held():
                wanted[embeddings.text_key(fact["text"])] = fact["text"]
        return wanted

    # ---- memory: what a reply recalls --------------------------------------

    @staticmethod
    def _prompt_tz() -> tzinfo:
        """The zone of the prompt's "Current local time", so a date and a
        time word mean the same day the model is told it is; with the zone's
        own rules for an instant in another season (clock.env_tz)."""
        return env_tz()

    def _looked_up(self, ids: list[str]) -> list[dict]:
        """The kept items a turn's searches handed the model, as the row under the reply lists them ({id, text}, the
        ones still kept): what the turn looked up, as Claude Code says "Recalled 2 memories"
        (code.claude.com/docs/en/memory) and ChatGPT lists sources below a response (help.openai.com, Memory FAQ),
        never a guess from the reply's words."""
        from mibo.recall import personview
        rows = [self.person_store.get(ident) for ident in dict.fromkeys(ids)]
        return [{"id": row["id"], "text": personview.shown(row)} for row in rows if row is not None]

    def _searches_itself(self) -> bool:
        """Whether the reply model is measured to call a tool by itself (model/abilities.py)."""
        from mibo import today
        from mibo.model import abilities
        model = self.llm_dm_model
        return (abilities.record(today.runtime_of(self), self.models.endpoint_for(model)[0], model) or {}).get("tools") == "yes"

    def _person_block(self, focus_text: str, budget: float, search: bool, read: bool = False) -> str:
        """What a page chat's prompt knows of its one person (recall/person.py), within `budget` estimated tokens: the
        same block in every chat of theirs, the facts ranked by `focus_text`; `search`: the model searches the rest
        itself, and `read`: it is offered the memory tool for the facts left out (personview.recall_block)."""
        from mibo import profile, today
        from mibo.recall import personview
        # With an embedding model, a kept fact is also found by its meaning ("I moved to Shanghai" and "lives in Hangzhou"), as mem0 fuses
        # semantic search with BM25 (github.com/mem0ai/mem0); without one, by its words alone.
        query = self.vectors.query(focus_text)
        similar = None if query is None else (
            lambda text: ranking.cosine(query, self.vectors.stored(embeddings.text_key(text))))
        return personview.recall_block(self.person_store, focus_text, time.time(), self._prompt_tz(), self.chat_lang,
                                       budget, manner=profile.manner_lines(today.runtime_of(self)), search=search,
                                       similar=similar, read=read)[0]

    def _past_block(self, conv: str, text: str) -> str:
        """Their earlier page chats and what is kept about them, for a reply model the app has not measured calling a
        tool by itself, which will not call search_past_chats: what that search finds for the message's words
        (recall/pastchats.py), as ChatGPT's reference chat history brings what is relevant to every message, the kept items
        it names listed under the reply as the tool's are. "" when it finds nothing, for any other model, in a “Temporary chat”,
        and while “Reference chat history” is off."""
        from mibo.model.turns import chat_lookups
        from mibo.recall import pastchats
        if channels.private_chat(conv) or not self.person_store.chats or self._searches_itself():
            return ""
        at = pastchats.scope(self, conv)
        for key in at["convs"]:
            self._log_chat(key)
        found, linked, kept = pastchats.search(at, text, hits=_LOG_LINES)
        if not (linked or kept):
            return ""
        # A prompt built outside a turn (tools/turn_context.py) has no row under a reply.
        lookups = chat_lookups.get()
        if lookups is not None:
            lookups.recalled += kept
        return f"<past_chats>\n{found}\n</past_chats>\n\n"
