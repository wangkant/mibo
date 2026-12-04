"""What past material a turn sees: examples and memories."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import tzinfo

from . import channels, embeddings, ranking, transport
from .endpoints import embedding_endpoint
from .textproc import _focus_tokens

logger = logging.getLogger("agent")

#: Lines of their past chats and kept items a message about the past brings, for a model that does not search them
#: itself; and the kept items it brings for one that asks what is remembered of them ([own choice]).
_LOG_LINES = 3
_LISTED = 20
# A message asking what someone said, or what is remembered of them.
_ASKS_SAID = re.compile(
    r"\b(?:said|say|says|told|tell|mention(?:ed)?|talk(?:ed)? about|(?:do|did) you (?:still )?remember)\b"
    r"|\u8bf4\u8fc7|\u8bf4\u4e86|\u8bf4\u7684|\u63d0\u5230|\u63d0\u8fc7|"
    r"\u8bb2\u8fc7|\u8bb2\u7684|\u804a\u8fc7|\u804a\u4e86|"
    r"\u8fd8\u8bb0\u5f97|\u9084\u8a18\u5f97|\u8bb0\u4e0d\u8bb0\u5f97|\u8a18\u4e0d\u8a18\u5f97",
    re.IGNORECASE)
# A message that leans on the turn before it: it points back, or names an item of the reply by its place.
_POINTS_BACK = re.compile(
    r"那个|这个|那篇|这篇|那条|那部|那家|那边|那里|它|上面|刚才|刚说|还有呢|然后呢|怎么办|为啥|为什么"
    r"|\b(?:that|this|it|those|them|what about|the other one)\b", re.IGNORECASE)
_PLACE = re.compile(r"第([一二两三四五六七八九十\d])(?:个|条|篇|部|家|种|样|项|点)"
                    r"|\bthe (first|second|third|fourth|fifth) one\b", re.IGNORECASE)
_PLACES = {**{c: n for n, c in enumerate("一二三四五六七八九十", 1)}, "两": 2,
           **{str(n): n for n in range(1, 10)},
           "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
# Where a reply's list breaks into items.
_ITEMS = re.compile(r"[\n。？！?!；;，,、]|或者|还有|\bor\b|\band\b")
# A message of this many terms or fewer says too little to rank on alone.
_FEW_TERMS = 3
# How much the turn before counts beside the message: when it leans back, and when it does not.
_LEANS, _FOLLOWS = 0.8, 0.25


def turn_before(turns: list, text: str, lang: str) -> tuple[str, float]:
    """What the last exchange before `text` adds to its ranking, and its weight:
    the item of the reply that "第二个" names; the exchange itself for a message
    that points back or says little; a little of it otherwise."""
    said = [(str(m.get("role") or ""), str(m.get("content") or "")) for m in turns[-2:]
            if isinstance(m, dict)]
    if not any(t.strip() for _, t in said):
        return "", 0.0
    place = _PLACE.search(text)
    reply = next((t for role, t in reversed(said) if role == "assistant"), "")
    if place and reply:
        items = [p.strip() for p in _ITEMS.split(reply) if p and p.strip()]
        n = _PLACES[(place.group(1) or place.group(2)).lower()]
        # The item the reply itself numbered ("第二个是…", "2. …") before counting: a lead-in line is no item.
        lead = re.compile(rf"(?:第[{'一二三四五六七八九十'[n - 1:n]}{n}]|{n}\s*[.、)）]|{_ORDINALS[n - 1]}\b)",
                          re.IGNORECASE) if n <= len(_ORDINALS) else None
        named = next((p for p in items if lead and lead.match(p)), "")
        if named:
            return named, 1.0
        if n <= len(items):
            return items[n - 1], 1.0
    leans = bool(_POINTS_BACK.search(text)) or len(ranking.plain_terms(_focus_tokens(text, lang))) <= _FEW_TERMS
    return "\n".join(t for _, t in said), _LEANS if leans else _FOLLOWS


class Retrieval:
    def _stored_vector(self, key: str):
        if not self.embedding_model:
            return None
        return self.embedding_cache.get(self.embedding_model, key)

    def _query_vector(self, focus_text: str):
        if not (self.embedding_model and focus_text.strip()):
            return None
        return self._stored_vector(embeddings.text_key(focus_text))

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

    async def _embed(self, texts: list[str], timeout_s: float) -> list:
        url, key = embedding_endpoint(
            base_url=self.base_url, api_key=self.api_key,
            embedding_base_url=self.embedding_base_url,
            embedding_api_key=self.embedding_api_key)
        return await asyncio.wait_for(
            embeddings.fetch(transport.client(url, key), self.embedding_model, texts), timeout_s)

    def _embedding_failed(self, exc: BaseException) -> None:
        self._embedding_retry_at = time.monotonic() + embeddings.RETRY_AFTER_S
        if not self._embedding_warned:
            self._embedding_warned = True
            logger.warning(
                "[Agent] embedding endpoint failed (model=%s, %s: %s); retrieval "
                "ranks without embeddings, next try in %ds",
                self.embedding_model, type(exc).__name__, exc,
                embeddings.RETRY_AFTER_S)

    def _embedding_answered(self) -> None:
        if self._embedding_warned:
            self._embedding_warned = False
            logger.info("[Agent] embedding endpoint answers again (model=%s)",
                        self.embedding_model)

    async def _prepare_retrieval(self, focus_text: str, memory_key: str = "") -> None:
        """Embed the query before the prompt is built; what the day's block
        ranks is backfilled in the background. Never raises."""
        if not self.embedding_model or time.monotonic() < self._embedding_retry_at:
            return
        model, cache = self.embedding_model, self.embedding_cache
        try:
            query = [text for text in dict.fromkeys((focus_text, self._recall_text(memory_key, focus_text)))
                     if text.strip() and not cache.has(model, embeddings.text_key(text))]
            if query:
                vectors = await self._embed(query, embeddings.QUERY_TIMEOUT_S)
                cache.put(model, {embeddings.text_key(t): v for t, v in zip(query, vectors)},
                          persist=False)
                self._embedding_answered()
            self._start_embedding_backfill()
        except Exception as exc:
            self._embedding_failed(exc)

    def _start_embedding_backfill(self) -> None:
        """Embed what the character read that has no vector yet, for the
        day's block (today.py), and the kept facts, for the person's block,
        in the background, one task at a time."""
        if self._embedding_backfill is not None and not self._embedding_backfill.done():
            return
        model, cache = self.embedding_model, self.embedding_cache
        wanted: dict[str, str] = {}
        from . import today
        from .library import Library
        for item in today._items(Library(today.runtime_of(self))):
            text = today.vector_text(item)
            wanted[embeddings.text_key(text)] = text
        # The kept facts too, while memory is in use; a forgotten one's vector goes with this prune.
        if self.person_store.on:
            for fact in self.person_store.held():
                wanted[embeddings.text_key(fact["text"])] = fact["text"]
        cache.prune(model, set(wanted))
        # An empty input fails the whole batch it is in.
        missing = [(key, text) for key, text in wanted.items()
                   if not cache.has(model, key) and embeddings.clip(text)]
        if missing:
            self._embedding_backfill = self._spawn(self._embedding_backfill_run(missing))

    async def _embedding_backfill_run(self, missing: list[tuple[str, str]]) -> None:
        model, cache = self.embedding_model, self.embedding_cache
        try:
            for i in range(0, len(missing), embeddings.BATCH_SIZE):
                batch = missing[i:i + embeddings.BATCH_SIZE]
                vectors = await self._embed([text for _, text in batch],
                                            embeddings.BATCH_TIMEOUT_S)
                cache.put(model, {key: vec for (key, _), vec in zip(batch, vectors)},
                          persist=True)
            self._embedding_answered()
        except Exception as exc:
            self._embedding_failed(exc)

    # ---- memory: what a reply recalls --------------------------------------

    @staticmethod
    def _prompt_tz() -> tzinfo:
        """The zone of the prompt's "Current local time", so a date and a
        time word mean the same day the model is told it is; with the zone's
        own rules for an instant in another season (textproc._env_tz)."""
        from .textproc import _env_tz
        return _env_tz()

    def _looked_up(self, ids: list[str]) -> list[dict]:
        """The kept items a turn's searches handed the model, as the row under the reply lists them ({id, text}, the
        ones still kept): what the turn looked up, as Claude Code says "Recalled 2 memories"
        (code.claude.com/docs/en/memory) and ChatGPT lists sources below a response (help.openai.com, Memory FAQ),
        never a guess from the reply's words."""
        from . import personview
        rows = [self.person_store.get(ident) for ident in dict.fromkeys(ids)]
        return [{"id": row["id"], "text": personview.shown(row)} for row in rows if row is not None]

    def _searches_itself(self) -> bool:
        """Whether the reply model is measured to call a tool by itself (abilities.py)."""
        from . import abilities, today
        model = self.llm_dm_model
        return (abilities.record(today.runtime_of(self), self._endpoint_for(model)[0], model) or {}).get("tools") == "yes"

    def _person_block(self, focus_text: str, budget: float, search: bool, read: bool = False) -> str:
        """What a page chat's prompt knows of its one person (person.py), within `budget` estimated tokens: the
        same block in every chat of theirs, the facts ranked by `focus_text`; `search`: the model searches the rest
        itself, and `read`: it is offered the memory tool for the facts left out (personview.recall_block)."""
        from . import personview, profile, today
        # With an embedding model, a kept fact is also found by its meaning ("我搬到上海了" and "住在杭州"), as mem0 fuses
        # semantic search with BM25 (github.com/mem0ai/mem0); without one, by its words alone.
        query = self._query_vector(focus_text)
        similar = None if query is None else (
            lambda text: ranking.cosine(query, self._stored_vector(embeddings.text_key(text))))
        return personview.recall_block(self.person_store, focus_text, time.time(), self._prompt_tz(), self.chat_lang,
                                       budget, manner=profile.manner_lines(today.runtime_of(self)), search=search,
                                       similar=similar, read=read)[0]

    def _past_block(self, conv: str, text: str) -> str:
        """Their earlier page chats and what is kept about them, for a reply model the app has not measured calling a
        tool by itself, which will not call search_past_chats: when the message asks about the past (time words that
        point back, what was said, what is remembered), what that search gives for its words in the time it names
        (pastchats.py), the kept items it names listed under the reply as the tool's are. "" for any other message
        or model, in a 无痕对话, and while 参考以前的聊天 is off."""
        from . import pastchats, timewords
        from .dm import chat_lookups
        if channels.private_chat(conv) or not self.person_store.chats or self._searches_itself():
            return ""
        now = time.time()
        span = timewords.resolve(text, now, self._prompt_tz(), [self.chat_lang])
        past = bool(span and span[1] <= now)
        if not (past or _ASKS_SAID.search(text)):
            return ""
        at = pastchats.scope(self, conv)
        for key in at["convs"]:
            self._log_chat(key)
        found, _, kept = pastchats.search(at, text, text if past else "", hits=_LOG_LINES, listed=_LISTED)
        # A prompt built outside a turn (tools/turn_context.py) has no row under a reply.
        lookups = chat_lookups.get()
        if lookups is not None:
            lookups.recalled += kept
        return f"<past_chats>\n{found}\n</past_chats>\n\n"
