"""The Agent: the character, wired from one settings record. Its behaviour lives
in one mixin per concern; this module builds its state. The app reaches it
through character.py."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import defaultdict
from pathlib import Path

from . import channels, langs, mcp_offer, places, turnctx
from . import embeddings as embeddings_mod
from . import recent as recent_mod
from .consolidate import Consolidation
from .decision import ReplyDecision
from .dm import _THEM, DirectMessages
from .followup import FollowUp
from .ingestion import ContentIngestion
from .llm import ModelCalls, ModelClient, UsageTally
from .loop import ToolLoop
from .memory import Memory
from .messages import MessageParsing
from .paths import (
    ROOT,
    resolve_runtime_state_file,
    resolve_seed_lang_file,
)
from .prompt import PromptBuilder
from .prompts import parse_persona_style, render_persona_template
from .retrieval import Retrieval
from .search import WebSearch
from .settings import AgentSettings
from .skills import tool as skill_tool
from .textproc import ReplyStyle
from .turns import Turns
from .usage import USAGE_FILE
from .views import DataViews
from .web import inbox

logger = logging.getLogger("agent")

# What a turn's context adds after the prompt's own, in this order (turnctx.py).
TURN_LINES = (mcp_offer.turn_lines, places.turn_lines, skill_tool.turn_lines, inbox.turn_lines)


def add_turn_lines() -> None:
    """TURN_LINES registered, once, whichever of their modules was imported first."""
    for provider in TURN_LINES:
        turnctx.register(provider)


def _load_persona_card() -> dict | None:
    """The optional persona card (PERSONA_CARD_FILE) with the `reply_style`
    policy."""
    card_path = ROOT / os.getenv("PERSONA_CARD_FILE", "persona.card.json")
    if not card_path.is_file():
        return None
    return json.loads(card_path.read_text(encoding="utf-8"))


_persona_sources_logged: set[str] = set()


def _note_persona_source(source: str) -> None:
    """Say once per process which persona document the agent runs on."""
    if source not in _persona_sources_logged:
        _persona_sources_logged.add(source)
        logger.info("[Agent] persona: %s", source)


def _load_persona() -> str:
    """The text of PERSONA_FILE (default persona.txt); "" when there is none."""
    persona_path = ROOT / os.getenv("PERSONA_FILE", "persona.txt")
    if not persona_path.is_file():
        return ""
    _note_persona_source(str(persona_path))
    return persona_path.read_text(encoding="utf-8").strip()


def _first_character(s: AgentSettings, lang: str) -> str:
    """The shipped character a home with no persona of its own runs on, as
    the setup writes it: the first of the list, Mibo."""
    from . import setup_wizard as sw
    first = sw.CHARACTERS[0]
    _note_persona_source(f"the shipped character {first.key} (no persona text of its own)")
    return sw.persona_text(first.key, name=s.persona_name or first.stem, lang=lang,
                           admin_name=s.admin_name,
                           admin_relationship=s.admin_relationship).strip()


# A few seconds: a kill loses at most the last turn, and one file write a turn is cheap.
_RECENT_FLUSH_S = 5.0


def _loop_time() -> float:
    """The running loop's clock, which is the monotonic clock outside tests;
    one clock for the write interval and its timer keeps a replay exact."""
    try:
        return asyncio.get_running_loop().time()
    except RuntimeError:
        return time.monotonic()


class Agent(Turns, DirectMessages, MessageParsing, ReplyDecision, PromptBuilder,
            Retrieval, ModelCalls, ToolLoop, WebSearch, FollowUp, Consolidation, Memory,
            DataViews, ContentIngestion):
    def __init__(self, settings: AgentSettings | None = None, **overrides):
        """Wire one agent from one settings record: ``Agent(settings)``, or
        the settings fields as keywords (``Agent(api_key=..., ...)``)."""
        if settings is None:
            settings = AgentSettings(**overrides)
        #: As configured; the attributes below are the live values.
        self.settings = settings
        add_turn_lines()
        self._apply_settings(settings)
        self._init_runtime_state()
        self._init_stores()

        self.enabled = bool(self.api_key)
        if not self.enabled:
            logger.warning("[Agent] LLM_API_KEY is not set, so the agent answers "
                           "nothing; the app's model settings set it")

    def _apply_settings(self, s: AgentSettings) -> None:
        """Copy the configuration onto the agent, one field per attribute, and build
        its model client from the model service's part of it."""
        # The validator, data files, ledgers and lexicons read `agent_lang`, en or
        # zh; what the agent says itself reads `chat_lang`, the configured language.
        self.agent_lang = langs.content(s.agent_lang)
        self.chat_lang = s.agent_lang
        self.llm_judge_model = s.llm_judge_model
        self.llm_dm_model = s.llm_dm_model

        self.persona_name = s.persona_name
        self.admin_name = s.admin_name
        self.admin_relationship = s.admin_relationship

        if s.persona is not None:
            raw_persona = s.persona
        else:
            # A copied template still carries placeholders and a note to the reader.
            loaded = _load_persona()
            raw_persona = render_persona_template(
                loaded, bot_name=s.persona_name, admin_name=s.admin_name,
                admin_relationship=s.admin_relationship, lang=self.chat_lang)
            if not raw_persona:
                raw_persona = _first_character(s, self.chat_lang)
            elif raw_persona != loaded:
                _note_persona_source(
                    "filled in the template's {placeholders} and dropped its "
                    "note to the reader")
        # A trailing [style] block is stripped from the prose and kept as knobs.
        self.persona_style, self.persona = parse_persona_style(raw_persona)
        card = _load_persona_card()
        self.reply_style = ReplyStyle.from_card(card)

        self.memory_file = resolve_runtime_state_file(s.memory_file)
        self.usage_tally = UsageTally(self.memory_file.with_name(USAGE_FILE))
        self.models = ModelClient(
            s.base_url, s.api_key, s.model, fallback_model=s.llm_fallback_model,
            fallback_base_url=s.llm_fallback_base_url, fallback_api_key=s.llm_fallback_api_key,
            fallback_thinking=s.llm_fallback_thinking, timeout_s=s.llm_timeout_s, max_retries=s.api_max_retries,
            rate_limit_cooldown_s=s.llm_rate_limit_cooldown_s, fallback_duration_s=s.llm_fallback_duration_s,
            context_window=s.context_window, runtime=self.memory_file.parent,
            count=self.usage_tally)

        self.vision_model = s.vision_model
        self.vision_api_key = s.vision_api_key
        self.vision_base_url = s.vision_base_url
        self.embedding_model = s.embedding_model
        self.embedding_base_url = s.embedding_base_url
        self.embedding_api_key = s.embedding_api_key

    @property
    def model(self) -> str:
        return self.models.model

    @property
    def base_url(self) -> str:
        return self.models.base_url

    @property
    def api_key(self) -> str:
        return self.models.api_key

    @property
    def llm_timeout_s(self) -> float:
        return self.models.timeout_s

    def shows_pictures(self) -> bool:
        """Whether a turn's pictures go to the reply model itself: not while a
        vision model captions them (VISION_*), nor to one that refused them."""
        if self._vision_configured():
            return False
        url, _ = self.models.endpoint_for(self.llm_dm_model)
        return ("images", url, self.llm_dm_model) not in self.models.quirks

    def _init_runtime_state(self) -> None:
        """The empty per-process state: locks, the chats' recent turns, caches."""
        # Strong refs: asyncio only weak-refs running tasks.
        self._bg_tasks: set[asyncio.Task] = set()

        # The recent turns of every chat on disk (recent.py), so a restart
        # keeps the conversation; turns carry `t` and `seq`.
        self._recent = recent_mod.RecentStore(self.memory_file.with_name("recent.json"))
        self._recent_dirty: set[str] = set()
        self._recent_flushed_at: float | None = None
        self.window_seq: dict[str, int] = {}
        # A chat's state is read and written under its lock.
        self.locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        # One turn of a chat at a time: an answer, or the follow-up of a plan (dm.py, followup.py).
        self.turn_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

        self.image_caption_cache: dict[str, str] = {}
        self.bili_info_cache: dict[str, dict] = {}
        # url -> rendered descriptor, a bounded FIFO.
        self.url_info_cache: dict[str, str] = {}
        self._wbi_keys: tuple[str, str] = ("", "")
        self._wbi_keys_ts: float = 0.0
        self.dm_history: dict[str, list[dict]] = {}
        # The person's messages taken in and not answered yet, merged into
        # their next turn (_dm_turn).
        self._dm_unanswered: dict[str, list[str]] = {}
        # When they last wrote in each chat: a follow-up never cuts in (followup.py).
        self.last_dm_activity_at: dict[str, float] = defaultdict(float)
        self._restore_recent()
        # person.json is read now, so a damaged one stops the start (character.py); one of an earlier format is
        # changed once.
        self._migrate_person()

    # ---- the recent turns on disk -----------------------------------------

    def _restore_recent(self) -> None:
        """Load recent.json (or, with MEMORY_KEEP_RECENT off, delete it)."""
        store = self._recent
        if not self.chat_log.on:
            # Off: no line of any chat stays on disk in a log either.
            self.chat_log.clear()
        else:
            # Once: the page's copy of what the record pruned by age before it was kept with its chat.
            self.chat_log.backfill(self.persona_name, _THEM)
        if not getattr(self.settings, "memory_keep_recent", True):
            store.delete()
            return
        store.load()
        store.trim()
        for conv, entry in store.convs.items():
            self._load_recent_entry(conv, entry)
        if store.convs:
            logger.info("[Agent] recent messages restored for %d chat(s)",
                        len(store.convs))

    def _load_recent_entry(self, conv: str, entry: dict) -> None:
        """A chat's saved entry into the running state; what is held wins."""
        self.window_seq[conv] = max(int(entry.get("seq") or 0),
                                    self.window_seq.get(conv, 0))
        uid = channels.dm_user(conv)
        if entry.get("dm"):
            self.dm_history.setdefault(uid, list(entry["dm"]))
        waiting, turns = list(entry.get("unanswered") or []), list(entry.get("dm") or [])
        theirs = [row for row in turns if row.get("role") == "user"]
        # Versions up to 0.4.2 could save words after they were answered: the last turn is the character's and their
        # last turn is those words.
        if waiting and turns and turns[-1].get("role") == "assistant" and theirs and \
                theirs[-1].get("content") == "\n".join(waiting):
            waiting = []
        if waiting:
            self._dm_unanswered.setdefault(uid, waiting)
        if not self.last_dm_activity_at.get(uid):
            self.last_dm_activity_at[uid] = entry.get("last_at") or 0.0

    def _wake(self, conv: str) -> None:
        """A chat in use: what an eviction let go of comes back from disk."""
        if conv in self.window_seq:
            return
        snap = self._recent.snapshot(conv)
        if snap:
            self._load_recent_entry(conv, snap)
        # Numbers stay ahead of the log's, should recent.json have been lost.
        logged = self.chat_log.last_seq(conv) if self.chat_log.on else 0
        self.window_seq[conv] = max(self.window_seq.get(conv, 0), logged)

    def _recent_entry(self, conv: str) -> dict | None:
        """A chat's entry for recent.json from what is held now; None when
        nothing of it is left."""
        snap = self._recent.snapshot(conv) or {}
        if conv not in self.window_seq:
            # Not held (evicted, or never woken): the copy on disk stands.
            return dict(snap) if snap else None
        uid = channels.dm_user(conv)
        turns = (self.dm_history[uid] if uid in self.dm_history
                 else snap.get("dm") or [])
        entry = {"dm": list(turns),
                 "unanswered": list(self._dm_unanswered.get(uid) or [])[
                     -recent_mod.UNANSWERED_MAX:]}
        if not any(entry.values()):
            return None
        newest = max((float(r.get("t1") or r.get("t") or 0.0) for r in entry["dm"]), default=0.0)
        entry.update(seq=int(self.window_seq.get(conv, snap.get("seq", 0)) or 0),
                     last_at=max(float(self.last_dm_activity_at.get(uid, 0.0) or 0.0), newest,
                                 float(snap.get("last_at") or 0.0)))
        return entry

    def _maybe_flush_recent(self, force: bool = False, only: str = "") -> None:
        """Write the changed chats to recent.json: at most every few seconds, or
        now with `force` (shutdown) or `only` (a chat about to be evicted)."""
        dirty = self._recent_dirty
        if not getattr(self.settings, "memory_keep_recent", True):
            dirty.clear()
            return
        mono = _loop_time()
        if not (force or only) and (not dirty or (
                self._recent_flushed_at is not None
                and mono - self._recent_flushed_at < _RECENT_FLUSH_S)):
            if dirty:
                self._flush_recent_later()
            return
        store = self._recent
        convs = [only] if only else list(dirty)
        for conv in convs:
            self._log_chat(conv)
            # A “Temporary chat” lives in memory only.
            entry = None if channels.private_chat(conv) else self._recent_entry(conv)
            if entry is None:
                store.drop(conv)
            else:
                store.put(conv, entry)
            dirty.discard(conv)
        trimmed = store.trim()
        if not convs and not trimmed:
            return
        try:
            store.write()
        except OSError as e:
            logger.warning("[Agent] recent messages save failed: %s", e)
        if not only:
            self._recent_flushed_at = mono

    def _flush_recent_later(self) -> None:
        """The last line of a turn has no later line to carry its write: a
        timer does, so a stop a few seconds on loses nothing."""
        if self.__dict__.get("_recent_timer") is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        def fire() -> None:
            self._recent_timer = None
            self._maybe_flush_recent(force=True)

        self._recent_timer = loop.call_later(_RECENT_FLUSH_S, fire)

    def _init_stores(self) -> None:
        """Open memory and the filters; after _apply_settings, since all of it
        hangs off the settings."""
        # The person fold, while it runs (consolidate.py).
        self._folding: set[str] = set()
        # The embedding backfill in flight, retry time and warned flag (retrieval.py).
        self._embedding_backfill: asyncio.Task | None = None
        self._embedding_retry_at = 0.0
        self._embedding_warned = False

        # Pre-send regex filter.
        self.output_filter_file = resolve_seed_lang_file(
            "output_filter", "json", self.agent_lang)
        self._filters_cache: list = []
        self._filters_stamp: tuple = ()

    def _sidecar(self, attr: str, cls, path: Path):
        """A lazy sidecar object, rebuilt whenever its path moves (harnesses
        repoint the pools after __init__)."""
        obj = getattr(self, attr, None)
        if obj is None or obj.path != path:
            obj = cls(path)
            setattr(self, attr, obj)
        return obj

    @property
    def embedding_cache(self) -> embeddings_mod.EmbeddingCache:
        """Retrieval's vectors, in the database beside memory.json."""
        return self._sidecar("_embedding_cache", embeddings_mod.EmbeddingCache, self.memory_file.parent)

    def _spawn(self, coro) -> asyncio.Task:
        """Launch a background task, held until it finishes; a crash is logged."""
        t = asyncio.create_task(coro, name=getattr(coro, "__qualname__", None))
        self._bg_tasks.add(t)
        t.add_done_callback(self._on_bg_task_done)
        return t

    def _on_bg_task_done(self, task: asyncio.Task) -> None:
        self._bg_tasks.discard(task)
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error("[Agent] background task %s crashed: %s: %s",
                         task.get_name(), type(exc).__name__, exc, exc_info=exc)

    def flush_state(self) -> None:
        """Force out the throttled writes before shutdown."""
        self._maybe_flush_recent(force=True)
        if self.memory_state._dirty:
            self._save_memory_state(force=True)
        self.usage_tally.flush()

    async def aclose(self) -> None:
        """Stop owned work, then persist final state."""
        timer = self.__dict__.pop("_recent_timer", None)
        if timer is not None:
            timer.cancel()
        tasks = [task for task in self._bg_tasks
                 if task is not asyncio.current_task()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        self.flush_state()
