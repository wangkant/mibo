"""What the app page works on: the home's setup, the chats and what the character finds. The character lives in
this process; the page reaches it through engine/character.py."""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import math
import os
import secrets
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from mibo import __version__, updates
from mibo.app import chatrefer
from mibo.config import setup_wizard as sw
from mibo.config import setupform
from mibo.engine import agentchats, kepthelpers, spill
from mibo.engine.character import PERSON_ACTIONS, Character, NotReady
from mibo.engine.chatmedia import ChatMedia, read_attachments
from mibo.engine.dm import CHAT_DOING_FILE, OWN_FAULTS
from mibo.engine.pagechat import (
    DRAFTS,
    MAIN_CHAT,
    TALK,
    TITLE_MAX,
    TOKEN_STEPS,
    PageChat,
    memories,
    messages_with,
    now_iso,
    spans,
    stored_names,
    talk_of,
    talks,
    updated,
)
from mibo.feed import life, recommend, taste
from mibo.feed.chatfinds import ChatFinds
from mibo.model import abilities, chatgpt, speech, turns
from mibo.model.endpoints import PROBLEMS, chat_completions_url
from mibo.model.llm import ProviderError
from mibo.model.turns import TURN_CHOICES
from mibo.panels.appsettings import Changed
from mibo.recall import person, tooltrace
from mibo.safety import acting, cardwait, crossing, given
from mibo.shell import checkpoint, files, jobs, library, scratch, winfit
from mibo.skills import characters
from mibo.store import chatindex, db, settingsfile
from mibo.store.appfiles import read_json
from mibo.store.storage import disk_full, remove
from mibo.text import channels, i18n, langs
from mibo.text.textproc import clip, one_line

# Another assistant's memory list's items kept at most in one POST /api/person/import.
PERSON_IMPORT_MAX = 200
# The characters of a search of the chats (chatsearch.js's field holds as many).
SEARCH_WORDS = 120
# What the character shared since the person last spoke, quoted in their next message so it knows.
SHARE_QUOTED = 5
# Seconds past the turn's own budget (turns.budget_s) before the page process stops waiting for a reply stuck outside
# it [own choice]: the turn's own limits come first, so it answers from what was done.
REPLY_MARGIN_S = 15
# Seconds a stop waits for the reply it is for to begin: the page presses stop only while a message of its own is
# on the way, and on a slow computer the press can arrive before that message has been taken in. Shorter than the
# page waits for the stop's answer (chatsend.js), so the next message cannot be the one stopped.
STOP_AWAITS_S = 4
# Seconds a deleted conversation of the main chat can be brought back before all kept of it goes: the longest undo Gmail
# offers (support.google.com/mail/answer/2819488).
UNDO_S = 30
# [own choice] Seconds between two looks at the reply under way, for the page's stream of it as it is written.
WRITING_EVERY_S = 0.1
# [own choice] Seconds the answer to a message stays to be asked for once it is there: the page that waits for it asks
# within a look (chatpoll.js), and one that comes later reads the chat.
ANSWER_KEPT_S = 120
# The steps a reply in progress names above the chat (lookups.ChatLookups.doing), and those that may wait minutes on
# the person's press or on work of their own: a step in the browser, a command, a program or a helper.
DOING_TOOLS = ("recall", "search", "read", "pick", "write", "reconnect", "limited", "look", "pages", "operate", "shell",
               "desk", "mcp", "skill", "helper", "chats", "other", "turn_on", "settings")
DOING_LONG = ("operate", "shell", "desk", "mcp", "helper")
# [own choice] Seconds a step without a clock of its own has run before the page is told how long (`history`): a
# step shorter than this is over before a clock beside it would say anything.
DOING_CLOCK_S = 10


class AppFault(RuntimeError):
    """A turn that failed by a fault of the app's own (dm.OWN_FAULTS)."""


class Unanswered(RuntimeError):
    """The model gave no answer to a turn, by the code the chat names it with."""


class InLine:
    """A message of the person's waiting for the turn under way to end, or for its files to be read: its chat, the page's
    own mark of it, what a page opened meanwhile draws of it (`shown`), the wait that a stop cancels, and why it was
    stopped, "" while it waits; the row that keeps it for the next start (PageChat.keep_waiting), and its files, once
    they are read."""

    def __init__(self, room: PageChat, mark: str, shown: dict, turn: asyncio.Task, reading: bool = False) -> None:
        self.room, self.mark, self.shown, self.turn, self.why = room, mark, shown, turn, ""
        self.reading = reading
        self.row: int | None = None
        self.records: list[dict] | None = None

    def stop(self, why: str) -> None:
        self.why = why
        self.turn.cancel()

    def keep(self) -> None:
        marks = {key: self.shown[key] for key in (crossing.PASTED, "choices", "quote") if self.shown.get(key)}
        with contextlib.suppress(sqlite3.Error):
            self.row = self.room.keep_waiting(self.row, {
                "text": self.shown["text"], **marks, **({"attachments": self.records} if self.records else {})})

    def gone(self) -> None:
        """It has its turn, or goes: the next start tells nothing of it."""
        if self.row is not None:
            with contextlib.suppress(sqlite3.Error):
                self.row = self.room.keep_waiting(self.row, None)


# What kept a reply from coming (llm.Failure's kinds), as the chat names it; any other is "chat_failed".
PROBLEM_CODES = {"no_balance": "model_no_balance", "window_small": "model_window_small", "key": "key_rejected",
                 "not_found": "model_not_found", "limited": "model_limited", "context": "model_context",
                 "refused": "model_refused", "region": "model_region", "rejected": "model_rejected",
                 "inactive": "model_inactive", "privacy": "model_privacy",
                 "down": "model_down", "unreached": "model_unreached", "empty": "model_empty", "timeout": "timeout",
                 "plan_limit": "model_plan_limit", "plan_off": "model_plan_off", "signed_out": "model_signed_out",
                 "disk_full": "disk_full"}


def _why(failure: dict) -> dict:
    """The code of what ended a reply (llm.Failure), with the service's own sentence and when it takes requests again,
    where it gave them."""
    code = "app_failed" if failure.get("fault") else PROBLEM_CODES.get(failure["kind"], "chat_failed")
    return {"code": code, **{k: failure[k] for k in ("said", "until") if failure[k]}}


class Sent:
    """A message on its way to its answer: the task that has it, and whether it stands in line (`answer`)."""

    def __init__(self, job: asyncio.Task) -> None:
        self.job, self.in_line = job, asyncio.Event()


def chat_failure(error: BaseException) -> str:
    # The app is closing: said as at the next start (PageChat).
    if isinstance(error, asyncio.CancelledError):
        return "interrupted"
    if disk_full(error):
        return "disk_full"
    # The character itself could not be built: a different thing to fix than a reply that failed.
    if isinstance(error, NotReady):
        return "agent_failed"
    # The app's own fault: nothing in the model's setup or the network to look at.
    if isinstance(error, (AppFault, *OWN_FAULTS)):
        return "app_failed"
    # No answer in time: not the model's setup.
    if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
        return "timeout"
    if isinstance(error, Unanswered):
        return str(error)
    # The model's service or its answer. Anything else failed in the app.
    import openai  # noqa: PLC0415 heavy
    return "chat_failed" if isinstance(error, (openai.APIError, ProviderError, ConnectionError)) else "app_failed"


# The most a step's record keeps of each text the code view draws (shell/tool.py CMD_KEPT, LOG_KEPT; panel.VIEW_CHARS).
CODE_VIEW = {"cmd": 4000, "lang": 16, "cwd": 400, "ended": 16, "job": 16, "log": 6000, "err": 6000, "file": 400,
             "text": 8200, "diff": 8200}
# A reply keeps these texts whole for its last CODE_STEPS commands and file steps, to CODE_BUDGET characters in all;
# an earlier one keeps its command as the step log did before the code view, and the marks of its fold [own choice].
CODE_TEXTS = ("cmd", "log", "err", "text", "diff")
CODE_OUTPUT = frozenset(CODE_TEXTS) - {"cmd"}
CODE_STEPS, CODE_BUDGET = 8, 48_000


def _code_view(step: dict, whole: bool = True) -> dict:
    """What a command or a file step keeps for the code view: its texts (`whole`, else only the short ones), the
    seconds it took, an edit's lines added and removed, and what the Recycle Bin did not take."""
    kept = {k: str(step[k])[:most] for k, most in CODE_VIEW.items() if step.get(k) and (whole or k not in CODE_TEXTS)}
    for key in ("secs", "adds", "dels", "bin_gone", "bin_left"):
        if isinstance(step.get(key), (int, float)) and not isinstance(step[key], bool):
            kept[key] = round(float(step[key]), 1) if key == "secs" else int(step[key])
    return kept


def _whole(steps: list[dict]) -> set[int]:
    """The places of the commands and file steps that keep their code view's texts whole (CODE_STEPS, CODE_BUDGET)."""
    whole, room = set(), CODE_BUDGET
    for n in reversed(range(len(steps))):
        if steps[n].get("tool") != "shell":
            continue
        size = sum(len(str(steps[n].get(k) or "")[:CODE_VIEW[k]]) for k in CODE_TEXTS)
        if len(whole) >= CODE_STEPS or size > room:
            break
        whole.add(n)
        room -= size
    return whole


def _seconds(value) -> float:
    """A time of the status file as a number; 0.0 for anything else it may hold."""
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


# The steps of a long task a reply keeps [own choice], and those it keeps whatever their number: the changes and their
# undo, the files given, a run's proposals and the plan are each drawn from their step.
STEPS_KEPT = 32
DRAWN_FROM = frozenset({"changes", "presented", "propose", "plan", "character"})


def _latest(steps: list[dict]) -> list[dict]:
    """The steps a reply keeps, in their order: those of DRAWN_FROM and the latest of the rest."""
    drawn = [n for n, step in enumerate(steps) if step.get("tool") in DRAWN_FROM]
    rest = [n for n, step in enumerate(steps) if step.get("tool") not in DRAWN_FROM]
    return [steps[n] for n in sorted([*drawn, *rest[-max(STEPS_KEPT - len(drawn), STEPS_KEPT // 2):]])]


def _trace(item: dict) -> list[dict]:
    """What the character looked up for a reply: each call's tool and what it was, with what the step log shows."""
    steps = _latest([t for t in item.get("trace") or [] if isinstance(t, dict)])
    whole = _whole(steps)
    return [{k: str(t.get(k) or "")[:200] for k in ("tool", "what")}
            # A command keeps what was run and how it ended, for the step log (shell/tool.py).
            | ({k: str(t.get(k, ""))[:600] for k in ("cmd", "out", "status", "code")}
               if t.get("tool") in ("shell", "desk", "mcp") else {})
            # A command or a file step keeps what the code view draws (shell/tool.py `_trace`, codeview.js).
            | (_code_view(t, n in whole) if t.get("tool") == "shell" else {})
            # Work in the page keeps its steps (engine/search.py); a plan of a computer task keeps its list of steps,
            # each marked ✓ done, → under way or · to do; a search of past chats keeps the chats it found
            # (recall/pastchats.py); a helper keeps how it ended (engine/subagent.py).
            | ({k: str(t.get(k, ""))[:600] for k in ("out", "status")}
               if t.get("tool") in ("operate", "plan", "chats", "helper") else {})
            # A character added keeps its folder's name, by which its row under the reply shows and takes it (packchat.js), and
            # whether it was there before.
            | ({"id": str(t.get("id") or "")[:64], **({"status": "there"} if t.get("status") == "there" else {})}
               if t.get("tool") == "character" else {})
            # A program step keeps its programs and task for the page to word (desk/tool.py, activity.js).
            | ({"program": [str(p)[:200] for p in t["program"]][:8], "task": str(t.get("task") or "")[:80]}
               if t.get("tool") == "desk" and isinstance(t.get("program"), list) else {})
            for n, t in enumerate(steps)]


def _quote(message: dict) -> dict:
    """One message that brought something, as a quote the character reads."""
    card = message["card"]
    # A thing it had no sentence for is said by its title: not twice.
    title = card.get("title") if card.get("title") != message.get("text") else ""
    facts = " · ".join(v for v in (card.get("kind"), title, card.get("site")) if v)
    return {"type": "quote", "of": message["seq"],
            "text": " ".join(v for v in (message.get("text"), f"[{facts}]", card.get("excerpt")) if v)}


def _aside(message: dict) -> dict:
    """A find brought unasked by a version that still did so (its message is marked `unasked`), as the character
    reads it in the person's next message: an aside at its time (HH:MM), apart from what they were talking about."""
    return {**_quote(message), "type": "aside", "at": message["at"][11:16]}


def _quotes(room: PageChat) -> list[dict]:
    """What the character shared in this chat since the person last spoke, as
    the quoted messages of theirs that it reads: its sentence, then the card."""
    shared = []
    for message in reversed(room.history):
        if message.get("role") == "user" and not message.get("failed"):
            break
        if (message.get("card") or {}).get("id"):
            shared.append(_aside(message) if message.get("unasked") else _quote(message))
        elif (message.get("task") or {}).get("quote"):
            # A reminder or a failure line the page said for a scheduled task (panels/schedule.py).
            shared.append({"type": "quote", "of": message["seq"], "task": True,
                           "text": f"[{message['task']['title']}] {message.get('text', '')}"})
    return shared[:SHARE_QUOTED][::-1]


def _step_scrubbed(step, hit, mark: str):
    """A step of a reply with each of its texts the chats' search reads (chatindex.step_keys) that holds forgotten words put
    as `person.scrub` puts a message's."""
    if not isinstance(step, dict):
        return step
    return {**step, **{key: person.scrub(step[key], hit, mark) for key in chatindex.step_keys(step)
                       if isinstance(step.get(key), str) and hit(step[key])}}


class Workspace(ChatFinds):
    """One home as the page works on it: its setup, its chats with the character, and (ChatFinds) what the
    character found."""

    def __init__(self, home: Path):
        self.home = home.resolve()
        # The character this page talks to, started and stopped with the page (create_app's lifespan).
        self.character = Character(self.home, runtime=self.runtime, said=self.take_said,
                                   chats=lambda: [c.conversation for c in self._all_chats() if not c.private])
        self.character.launch_agent = self.launch_agent
        self.character.agent_pending = self.agent_pending
        self.character.page_look = lambda: self.chat_changed()
        self.character.keep_work, self.character.built = self.keep_work, self.tell_cut_off
        self.character.steered = self.take_steers
        self.character.before_turn, self.character.holding = self.flush_talks, lambda: bool(self._main.held)
        # The turns that were cut off in the middle of an act: what it changed is looked for (panels/shell.py tidy).
        self.cut_turns: set[str] = set()
        self.agent_runs: dict[str, str] = {}
        self._assignments: dict[str, tuple[str, asyncio.Task]] = {}
        self.setup_lock = threading.RLock()
        self._chat_lock = asyncio.Lock()
        # (chat, message, ended) while a reply to it is on its way: what the stop button stops.
        self._replying: tuple | None = None
        # The messages typed into that reply (`steer`) that it has not read yet; None while no reply takes them.
        self._steers: list[dict] | None = None
        # The person's messages waiting for the lock, the first sent first. Nothing of them is in a chat yet: a message
        # there reads as what the person asked of the turn under way (acting.asked).
        self._waiting: list[InLine] = []
        # The page's own mark of the message whose turn it is, "" for any other turn: what a stop of that message names.
        self._mark = ""
        # The messages on their way and those just answered, by their mark (`send`, `answer`).
        self._sent: dict[str, Sent] = {}
        # When the reply under way began, or the last one ended (time.time(), as the status file's own times
        # are): a step written since the reply under way began is that reply's, however long it has run
        # (`history`).
        self._replying_at = 0.0
        # The questions said in a chat and not yet decided, by id: (chat, the question's message) (safety/cardwait.py).
        self._asked: dict[str, tuple] = {}
        # The scheduled tasks, set when their panel is mounted (panels/schedule.py).
        self.schedule = None
        # Words stand in the message box of the app's window, not sent (`keep_draft`).
        self.drafting = False
        # What the replies changed of the app's settings and of their agents, with their Undo.
        self.changed = self.character.changed = Changed(self)
        self._forgetting = False
        self.closed = False
        self.desktop = self.home / "runtime" / "desktop"
        # The message box's microphone (panels/speech.py), its local model kept with the other downloads.
        self.recognizer = speech.Recognizer(lambda: self.home / "runtime" / "cache" / "speech")
        self.media = ChatMedia(self.desktop, self._messages)
        # The chats, from the runtime database: the main chat, where what the character finds arrives too,
        # and the plain chats.
        self.db = db.at(self.runtime())
        messages: dict[str, list] = {}
        for chat, seq, body in self.db.read(
                "SELECT chat, seq, body FROM page_messages WHERE kind = 'message' ORDER BY chat, seq"):
            messages.setdefault(chat, []).append((seq, body))
        rows = {r[0]: r[1:] for r in self.db.read("SELECT id, conversation, title, at, seq FROM page_chats")}
        self._main = PageChat(self.db, MAIN_CHAT, rows.pop(MAIN_CHAT, None), messages.get(MAIN_CHAT, ()))
        # The conversations deleted as the app last ended are out of the chat at once and go at the start (`flush_talks`).
        for one in self._main.deleting():
            self._main.hold(one["first"], one["end"], one["since"], one["until"])
        # The end of each deleted conversation's undo, by its token, and the purges under way (`delete_talk`).
        self._talk_timers: dict[str, asyncio.TimerHandle] = {}
        self._purges: set[asyncio.Task] = set()
        self._chats: dict[str, PageChat] = {ident: PageChat(self.db, ident, row, messages.get(ident, ()))
                                            for ident, row in sorted(rows.items())}
        # What was under way, or waited for its turn, as the app ended (`tell_cut_off`, PageChat.tell_waiting).
        left: dict[tuple, list] = {}
        for ident, kind, body in self.db.read("SELECT chat, kind, body FROM page_messages WHERE kind IN ('work', 'waiting') "
                                              "ORDER BY seq DESC"):
            left.setdefault((ident, kind), []).append(json.loads(body))
        for chat in self._all_chats():
            if work := left.get((chat.id, "work")):
                (chat.work,) = work
            if waited := left.get((chat.id, "waiting")):
                chat.tell_waiting(waited)
        for chat in self._chats.values():
            if ident := channels.agent_of(chat.conversation):
                chat.tell_launch()
                if chat.cut_off():
                    self.agent_runs[ident] = "failed"
        self.media.prune()
        # No turn is under way as the app starts: what the last one left there tells nothing (guards.doing).
        remove([self.desktop / CHAT_DOING_FILE])
        # The one thing brought when the person asks for a find (the pet's card, the + menu).
        self.chooser = recommend.Chooser(self)
        self.teller = recommend.Teller(self)

    def _all_chats(self) -> list[PageChat]:
        return [self._main, *self._chats.values()]

    def _messages(self):
        yield from (m for chat in self._all_chats() for m in chat.history)
        # A deleted conversation shows its pictures again on an undo.
        yield from (m for one in self._main.held.values() for m in one["messages"])
        # The files of a message that waits are read, and kept, before it is in its chat.
        yield from ({"attachments": one.records} for one in self._waiting if one.records)

    def room(self, ident) -> PageChat:
        """The chat an id names: "main" or nothing for the main chat."""
        ident = str(ident or MAIN_CHAT)
        if ident == MAIN_CHAT:
            return self._main
        if ident not in self._chats:
            raise ValueError("invalid_chat")
        return self._chats[ident]

    def room_of(self, conversation: str) -> PageChat | None:
        """The chat whose conversation is `conversation`, None for one the page does not hold."""
        return next((chat for chat in self._all_chats() if chat.conversation == conversation), None)

    # Read-only views: floors read and stand in for the private fields, and patch _chat_lock on the instance.
    @property
    def main_chat(self) -> PageChat:
        return self._main

    @property
    def chat_lock(self) -> asyncio.Lock:
        """Held while a turn or a line of the app's own goes into a chat."""
        return self._chat_lock

    def page_text(self, conversation: str, text: str) -> str:
        """`text` of a turn under way as its chat's page may show it: masked as the chat's kept steps are."""
        return (self.room_of(conversation) or self._main).masked(text)

    def config(self) -> dict:
        return settingsfile.values(self.home)

    def runtime(self) -> Path:
        # Where the character keeps its state: the home's settings over this
        # process's environment, else <home>/runtime.
        configured = settingsfile.values(self.home, keys=False).get("AGENT_RUNTIME_DIR")
        if configured is None:
            configured = os.environ.get("AGENT_RUNTIME_DIR", "")
        runtime = Path(configured.strip() or "runtime").expanduser()
        return runtime if runtime.is_absolute() else self.home / runtime

    # Floors call it, and their stand-ins give acting and schedule only this name.
    _runtime = runtime

    # -- the home's setup

    def _origin(self) -> tuple[str, str, str] | None:
        """The shipped character persona.txt is, None for one written by hand or none."""
        card = self.home / "persona.txt"
        return sw.shipped_persona(card.read_text(encoding="utf-8")) if card.is_file() else None

    def summary(self) -> dict:
        with self.setup_lock:
            values = self.config()
            known = sw.provider_for_base(values.get("LLM_BASE_URL", ""))
            origin = self._origin()
            updates.refresh_soon(self.home)
            avatar = values.get("PERSONA_AVATAR", "").strip()
            own_picture = sw.own_avatar(self.home)
            pack = characters.get(self.home, avatar) if avatar else None
            if not (own_picture if avatar == sw.OWN_AVATAR else pack):
                avatar = ""
            lang = langs.normalize(values.get("AGENT_LANG"))
            return {"version": __version__, "update": updates.sign(self.home, lang),
                    # The update the run before began, as this start found it: the chat says it in one line.
                    "updated": updates.outcome(self.home),
                    "configured": settingsfile.connected(values),
                    # Where the message box's microphone sends a recording, "" for nowhere (voice.js).
                    "speech": self.recognizer.state(values),
                    # Where settings.json does not read: the chat says it over its box.
                    "broken": settingsfile.broken(self.home),
                    # "" while nothing is chosen (no address): no service is named for it.
                    "provider": known.key if known else ("other" if values.get("LLM_BASE_URL") else ""),
                    "model": values.get("LLM_MODEL", ""), "baseUrl": values.get("LLM_BASE_URL", ""),
                    "name": self._name(values), "lang": lang,
                    # The language of the screens now, for a page that opened in another (app.js).
                    "ui": i18n.lang(values),
                    # What the page calls the person at it, where a name is set.
                    "adminName": values.get("ADMIN_NAME", "").strip()[:64],
                    # Mibo, else a text the model's form leaves as it is: a pack's or the person's own.
                    "character": origin[0] if origin else "custom" if (self.home / "persona.txt").is_file() else sw.MIBO,
                    "avatar": avatar,
                    # Changes with the file, so the page fetches a replaced picture again.
                    "ownAvatar": self._own_avatar_version(own_picture)}

    def _name(self, values: dict) -> str:
        """The character's name as set; in a home not set up yet the first character's own, which it is until then."""
        name = values.get("PERSONA_NAME", "").strip()
        if name or (self.home / "persona.txt").is_file():
            return name
        return sw.MIBO_NAME

    @staticmethod
    def _own_avatar_version(path: Path | None) -> str:
        try:
            return str(path.stat().st_mtime_ns) if path else ""
        except OSError:
            return ""

    def own_avatar_version(self) -> str:
        """Changes with the character's own picture file, so the page fetches a replaced one again."""
        return self._own_avatar_version(sw.own_avatar(self.home))

    def save(self, payload: dict) -> dict:
        """The setup form's choice written, once its key answered (setupform.chosen); the summary after it."""
        with self.setup_lock:
            old = self.config()
            values, character = setupform.chosen(self.home, old, payload)
            settingsfile.write(self.home, values)
            if character != "custom":
                # A persona.txt someone wrote is copied aside before a shipped one replaces it.
                characters.back_up_persona(self.home)
                sw.write_persona(self.home, character, name=values["PERSONA_NAME"], lang=values["AGENT_LANG"],
                                 admin_name=old.get("ADMIN_NAME", ""),
                                 admin_relationship=old.get("ADMIN_RELATIONSHIP", ""))
            self.character.reload()
            self.model_answered()
            self.figure_changed()
            return self.summary()

    def leave_plan(self) -> bool:
        """Signed out of ChatGPT: no request of the character or of its helpers goes there any more, then the session is
        ended (chatgpt.sign_out). False where OpenAI did not confirm its end."""
        with self.setup_lock:
            values = self.config()
            if chatgpt.serves(values.get("LLM_BASE_URL", "")):
                settingsfile.write(self.home, dict.fromkeys(("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL",
                                                             *setupform.left(values)), ""))
                self.character.reload()
        return chatgpt.sign_out(self.home)

    def model_answered(self) -> None:
        """A probe of the saved model was answered: what its failed calls left is over."""
        abilities.answered(self.runtime(), *self._model_in_use())
        self.character.model_answered()

    def model_problem(self) -> str:
        """What the saved model's last failed call was answered with, "" once it has answered since."""
        return abilities.problem_now(self.runtime(), *self._model_in_use())

    def _model_in_use(self) -> tuple[str, str]:
        values = self.config()
        base = values.get("LLM_BASE_URL", "").strip()
        return chat_completions_url(base) if base else "", values.get("LLM_MODEL", "").strip()

    def persona(self) -> dict:
        """The persona the agent runs on: persona.txt, else the first shipped
        character, Mibo, as the agent takes it."""
        with self.setup_lock:
            path = self.home / "persona.txt"
            if path.is_file():
                return {"text": path.read_text(encoding="utf-8").strip()}
            values = self.config()
            lang = langs.normalize(values.get("AGENT_LANG")) or "en"
            text = sw.persona_text(sw.MIBO, name=values.get("PERSONA_NAME") or sw.DEFAULT_NAMES[lang],
                                   lang=lang, admin_name=values.get("ADMIN_NAME", ""),
                                   admin_relationship=values.get("ADMIN_RELATIONSHIP", ""))
            return {"text": text.strip()}

    # -- the chats

    def history(self, after: int | None = None, chat: str = MAIN_CHAT, mark: str = "", before: int | None = None,
                most: int | None = None, reach: int | None = None, read: int | None = None) -> dict:
        """The chat as the page shows it (PageChat.view), with the step of a reply on its way; `mark`: the page's own of
        the message it waits on, told to wait for its turn while it does. The end of the chat comes with the messages on
        their way to an answer (`_on_way`) and reaches back to those the chat holds, to a question that waits, and to the
        first the character said since their own last one and since `read`, the newest they have read."""
        room = self.room(chat)
        sent = self._on_way(room) if after is None and before is None else []
        needed = [reach, *(one.get(name) for one in sent for name in ("seq", "retry")),
                  *(m["seq"] for m in room.history if (m.get("ask") or {}).get("state") == "waiting")]
        if read is not None:
            needed.append(1 + max([read, *(m["seq"] for m in room.history if m.get("role") == "user")]))
        view = room.view(after, before, most, min((seq for seq in needed if seq is not None), default=None))
        if sent:
            view["sent"] = sent
        # Found once the page was open: it reads the state again and says so (chatpoll.js).
        if self.character.model_unreachable():
            view["unreachable"] = True
        # While a reply is on its way: the step it is on (lookups.ChatLookups.doing).
        if self._chat_lock.locked():
            doing = read_json(self.runtime() / "desktop" / "chat-doing.json")
            tool = doing.get("tool")
            now, at = time.time(), _seconds(doing.get("at"))
            # A step written since this chat's reply began stays for as long as the reply does: a round in which
            # the model writes a long file outlives any fixed age. Any other record (a scheduled run's, one a turn
            # before left behind) is dropped once it is old.
            own = self._replying is not None and self._replying[0] is room and at >= self._replying_at
            if (doing.get("conversation") == room.conversation and tool in DOING_TOOLS
                    and (own or now - at < (300 if tool in DOING_LONG else 120))):
                view["doing"] = {"tool": tool, "what": str(doing.get("what") or "")[:120],
                                 **({"after": True} if doing.get("after") else {})}
                if doing.get("helper"):
                    # Whose step it is, when a helper takes it (engine/subagent.py): a name the model chose.
                    view["doing"]["helper"] = room.masked(str(doing["helper"]))[:80]
                # The turn, by which the code view follows its running command (/api/shell/running), and its last
                # commands and file steps as a reply keeps them (`_trace`), masked as a reply's are.
                steps = room.masked_steps(_trace({"trace": doing.get("steps")}))
                if tool == "shell" or steps:
                    view["doing"].update(turn=str(doing.get("turn") or "")[:32], steps=steps)
                if "seconds" in doing:
                    # As long as it had run when that was written, and the time since.
                    view["doing"].update(seconds=round(doing["seconds"] + time.time() - doing["at"]),
                                         last=room.masked(str(doing.get("last") or "")))
                else:
                    # A step that keeps no time of its own is timed from when it began (lookups.ChatLookups.doing
                    # `since`), once it has run long enough to say; one begun before this reply is not.
                    since = _seconds(doing.get("since"))
                    if since and since >= self._replying_at and now - since >= DOING_CLOCK_S:
                        view["doing"]["seconds"] = round(now - since)
        if mark and (theirs := next((one for one in self._waiting if one.mark == mark), None)):
            view["waiting"] = {"reading": True} if theirs.reading else self._holder()
        if self.schedule is not None and self.schedule.running and self.schedule.trial and self.schedule.room is room:
            # A scheduled task's run they watch, shown as a reply on its way is (chatpoll.js).
            view["trying"] = self._holder()
        return view

    def draft(self, chat: str, box: str) -> dict:
        """{"said": what is typed and not sent in a chat's `box`, and the messages that wait there behind a reply, each
        `queued`}, as the page puts them back (static/welcome/chatdraft.js)."""
        room = self.room(chat)
        # Words the reply under way has read (`take_steers`) stand in the chat, no longer in the box.
        read = {m["steer"] for m in room.history if m.get("steer")}
        return {"said": [{**m, "quote": self._quoted(self._shared(room, m["reply_to"]))} for m in room.draft(box)
                         if m.get("steer") not in read]}

    def keep_draft(self, chat: str, box: str, said: list) -> None:
        if box == "window":
            self.drafting = any(str(m.get("text") or "").strip() and not m.get("queued") for m in said)
        self.room(chat).keep_draft(box, [{
            "role": "user", "text": str(m.get("text") or ""), **crossing.marked(str(m.get("text") or ""), m.get("pasted")),
            "reply_to": str(m.get("reply_to") or ""), "choices": [c for c in TURN_CHOICES if c in (m.get("choices") or [])],
            "files": [str(name)[:200] for name in m.get("files") or []], "queued": bool(m.get("queued")),
            # Given to the reply under way (`steer`): taken from the box once it has read them.
            **({"steer": str(m["steer"])[:64]} if m.get("steer") else {}),
            # Of the pasted stretches those that count only once more is typed beside them (static/welcome/pasted.js).
            "loose": [n for n in m.get("loose") or [] if isinstance(n, int)]} for m in said])

    def _on_way(self, room: PageChat) -> list[dict]:
        """The messages in `room` on their way to an answer, for a page opened meanwhile, each with its `mark`: the one
        being answered by its number in the chat (`seq`), then those in line as their page sent them (InLine.shown)."""
        own = self._mark and self._replying is not None and self._replying[0] is room
        return [*([{"mark": self._mark, "seq": self._replying[1]["seq"]}] if own else []),
                *({"mark": one.mark, **one.shown} for one in self._waiting if one.room is room)]

    def now(self) -> dict:
        """What the character is doing now, with the chat it answers in: "" for none, or a scheduled run in the main one."""
        replying, own = self._replying, self.character.now()
        room = replying[0] if replying else self.schedule.room if self.schedule and self.schedule.running else self._main
        return {**own, "now": {**own["now"], "chat": room.id if replying or room is not self._main else ""}}

    def _holder(self) -> dict:
        """The turn a waiting message waits for: {"chat": its chat, "name": the agent's or the chat's, "turn": what a
        stop of that turn alone names (stop_chat)}; a scheduled run has no chat of its own and is named by its task.
        {} while no turn holds the chats (one being compacted or cleared)."""
        if self._replying is not None:
            room, said, _ = self._replying
            agent = agentchats.of(self.helpers_folder(), room.conversation)
            return {"chat": room.id, "name": agent["name"] if agent else room.title, "turn": str(said["seq"])}
        if self.schedule is not None and self.schedule.running:
            return {"chat": "", "name": self.schedule.title, "turn": self.schedule.running}
        return {}

    @contextlib.asynccontextmanager
    async def _turn(self, room: PageChat, theirs: bool, mark: str, answering: int | None, shown: dict):
        """The chats' lock, held for one message in `room`. One of the person's (`theirs`) waits where a stop finds it,
        and goes ahead of an agent's assignment still queued. ValueError with why once it is stopped: nothing is held,
        and nothing kept of it but that on a "no" the chat already holds (`answering`)."""
        line = None
        if theirs:
            line = await self._in_line(room, mark, shown)
            if line.why and answering is not None:
                self._unanswered(self._take_answer(room, answering), line.why, room)
            if line.why:
                raise ValueError(line.why)
        else:
            await self._chat_lock.acquire()
            while self._waiting:
                self._chat_lock.release()
                await asyncio.sleep(0)
                await self._chat_lock.acquire()
        self._mark = mark
        try:
            yield line
        except Exception:
            if line is not None:
                line.gone()
            raise
        finally:
            self._mark = ""
            self._chat_lock.release()

    async def _in_line(self, room: PageChat, mark: str, shown: dict) -> InLine:
        """Waits for the chats' lock, held once this returns unless the message was stopped (`why`)."""
        waiting = InLine(room, mark, shown, asyncio.ensure_future(self._chat_lock.acquire()))
        self._waiting.append(waiting)
        sent, keeping = self._sent.get(mark), None
        try:
            # A free lock is had at once.
            await asyncio.sleep(0)
            if not waiting.turn.done():
                if sent is not None:
                    sent.in_line.set()
                if shown.get("text") is not None and shown["retry"] is None and "edit" not in shown:
                    keeping = asyncio.ensure_future(self._keep_waiting(waiting))
            await asyncio.wait({waiting.turn})
        except asyncio.CancelledError:
            # The app closes: the next start shows it as not answered, to send again.
            waiting.stop("stopped")
            if keeping is not None:
                await asyncio.wait({keeping})
            raise
        finally:
            self._waiting.remove(waiting)
            if sent is not None:
                sent.in_line.clear()
            if keeping is not None:
                keeping.cancel()
            # Stopped as the lock was already its own.
            if waiting.why and waiting.turn.done() and not waiting.turn.cancelled():
                self._chat_lock.release()
        if waiting.why:
            waiting.gone()
            if waiting.records:
                self.media.prune(stored_names({"attachments": waiting.records}))
        return waiting

    async def _keep_waiting(self, waiting: InLine) -> None:
        """A message that has to wait kept for the next start, should the app end first: its words at once, its files as soon
        as they are read. What is wrong with one is told when its turn comes."""
        waiting.keep()
        if attached := waiting.shown["attachments"]:
            with contextlib.suppress(ValueError):
                waiting.records = self.media.keep(await asyncio.to_thread(self._read, waiting.room, attached))
                waiting.keep()

    def suggest(self, chat: str) -> dict:
        """{"text": the message the person would likely send next in chat `chat`} (feed/suggest.py), asked by the page once
        a reply has come, which brought it; "" while a reply is on its way there or a question there waits on the
        person."""
        room = self.room(chat)
        text = self.character.next_message(room.conversation)
        held = ((self._replying is not None and self._replying[0] is room)
                or any(asked is room for asked, _ in self._asked.values()))
        return {"text": "" if held else text}

    def reset_chat(self) -> None:
        given.kept(self.desktop).forget(self._main.conversation)
        self._main.reset()
        self._save_chat()
        self.db.scrubbed()

    def _append(self, entries: list[dict], chat: PageChat | None = None) -> list[dict]:
        return (chat or self._main).append(entries)

    def helpers_folder(self) -> Path:
        """Where the kept helpers are, the agents of the sidebar (engine/kepthelpers.py): beside the character's memory file,
        in the runtime folder before the character is running."""
        agent = self.character.agent
        return agent.memory_file.parent if agent is not None else self.runtime()

    def chats(self) -> dict:
        """The main chat with the conversations held in it, the plain chats, the latest first, the agents with their own chats
        (engine/agentchats.py) and the scheduled tasks (panels/schedule.py)."""
        main = self._main
        agents = self.list_agents()
        own = {agent["chat"] for agent in agents}
        asking = self._asking_chats()
        listed = sorted((c for c in self._chats.values() if c.id not in own),
                        key=lambda c: datetime.fromisoformat(c.at), reverse=True)
        return {"main": {"id": MAIN_CHAT, "name": self._name(self.config()),
                         "last": main.history[-1]["seq"] if main.history else 0,
                         **({"asking": True} if MAIN_CHAT in asking else {})},
                "chats": [{**chat.listed(), **({"asking": True} if chat.id in asking else {})} for chat in listed],
                "talks": talks(main.history),
                "agents": agents,
                "tasks": self.schedule.listed(life.clock()) if self.schedule else [],
                "settings": self.changed.count}

    def settings_undone(self, ident: str) -> None:
        """The row `ident` under a reply (Changed.attach) says from now on that its change was undone."""
        for chat in self._all_chats():
            for message in chat.history:
                for row in message.get("settings") or ():
                    if row["id"] == ident:
                        row["undone"] = True
                        self._save_chat(chat)
        self.changed.seen_again()

    def _asking_chats(self) -> set[str]:
        """The chats where a question waits for the person's answer."""
        return {room.id for room, entry in self._asked.values() if entry["ask"]["state"] == "waiting"}

    def list_agents(self) -> list[dict]:
        agents = agentchats.listed(self.helpers_folder(), self._chats.values())
        asking = self._asking_chats()
        for agent in agents:
            if agent["chat"] in asking:
                agent["asking"] = True
            if state := self.agent_runs.get(agent["id"]):
                agent["runState"] = state
                if self.agent_pending(agent["id"]) and (job := self._assignments.get(agent["id"])):
                    agent["runId"] = job[0]
        return agents

    def agent_pending(self, ident: str) -> bool:
        return self.agent_runs.get(ident) in ("queued", "running")

    def launch_agent(self, record: dict, assignment: str) -> str:
        """Queue a separate turn without taking the caller's chat lock or inheriting its context variables."""
        ident = record["id"]
        if self.agent_pending(ident):
            return kepthelpers.PENDING
        room = self._agent_room(ident)
        room.launch(assignment)

        async def work():
            state = "failed"
            try:
                # The page has a single reply/approval slot, waited for in `chat` without blocking the calling turn.
                result = await self.send(token, self.chat(assignment, chat=room.id, approved_agent=record, mark=token))
                if result.get("stopped"):
                    state = "stopped"
                elif result.get("reply"):
                    state = "finished"
            except Exception:
                # The exception text may contain the assignment.
                room.launch("")
                return
            finally:
                # A stopped queue entry may already have been replaced by another assignment.
                if self._assignments.get(ident) == (token, asyncio.current_task()):
                    self._assignments.pop(ident)
                    if ident in self.agent_runs:
                        self.agent_runs[ident] = state
                    if not self.closed:
                        self.chat_changed()

        token = secrets.token_hex(8)
        job = contextvars.Context().run(asyncio.create_task, work())
        self._assignments[ident] = (token, job)
        self.agent_runs[ident] = "queued"
        self.character.agent_jobs.add(job)
        job.add_done_callback(self.character.agent_jobs.discard)
        self.chat_changed()
        return "Queued in its own sidebar chat after this turn. Its result will appear there."

    async def stop_assignment(self, ident: str, token: str) -> bool:
        """A press on a particular assignment never stops a later job or a person's own turn."""
        assignment = self._assignments.get(ident)
        if not assignment or assignment[0] != token:
            return False
        if self.agent_runs.get(ident) == "queued":
            self._assignments.pop(ident)
            if (room := self.room_of(channels.AGENT_CHAT + ident)) is not None:
                room.launch("")
            self.agent_runs[ident] = "stopped"
            assignment[1].cancel()
            self.chat_changed()
            return True
        # An active turn goes through the normal stop path, including its unanswered message.
        if self._replying and channels.agent_of(self._replying[0].conversation) == ident:
            return (await self.stop_chat(self._replying[0].id))["stopped"]
        return False

    async def new_chat(self, private: bool = False) -> dict:
        """A new plain chat, or with `private` a “Temporary chat”; one of that kind not written in yet is given again.
        Nothing is awaited here, so it needs no turn of its own while a reply is under way; nor do the two below."""
        blank = next((c for c in self._chats.values() if not c.history and c.private == private
                      and not channels.agent_of(c.conversation)
                      and not any(one.room is c for one in self._waiting)), None)
        if blank is not None:
            return blank.listed()
        ident = secrets.token_hex(8)
        chat = PageChat(self.db, ident)
        if private:
            chat.conversation = channels.PRIVATE_CHAT + secrets.token_hex(12)
        chat.at = now_iso()
        self._chats[ident] = chat
        self._save_chat(chat)
        return chat.listed()

    async def agent_chat(self, ident: str) -> dict:
        """The own chat of the agent `ident` (engine/agentchats.py), made the first time it is opened."""
        return self._agent_room(ident).listed()

    async def new_agent(self) -> dict:
        """The chat a new agent is begun in. The agent itself is there with its first message (`_begun`), so nothing of a
        chat left without one is shown, and that one is given again."""
        kept = {helper["id"] for helper in kepthelpers.load(self.helpers_folder())["kept"]}
        if len(kept) >= kepthelpers.MOST:
            raise ValueError("agent_too_many")
        blank = next((c for c in self._chats.values() if (ident := channels.agent_of(c.conversation)) and ident not in kept
                      and not c.history and not any(one.room is c for one in self._waiting)), None)
        return (blank or self._agent_chat_made(secrets.token_hex(8))).listed()

    def _agent_room(self, ident: str) -> PageChat:
        if not kepthelpers.by_id(self.helpers_folder(), ident):
            raise ValueError("agent_gone")
        return next((c for c in self._chats.values() if channels.agent_of(c.conversation) == ident),
                    None) or self._agent_chat_made(ident)

    def _agent_chat_made(self, ident: str) -> PageChat:
        chat = PageChat(self.db, secrets.token_hex(8))
        chat.conversation = channels.AGENT_CHAT + ident
        chat.at = now_iso()
        self._chats[chat.id] = chat
        self._save_chat(chat)
        return chat

    def _begun(self, room: PageChat, said: dict) -> dict | None:
        """The agent whose chat `room` is as the reply to `said` finds it: begun now by what they typed, where the message is
        its chat's first or it has no instructions yet; None in any other chat, and in that of an agent since deleted."""
        folder, ident = self.helpers_folder(), channels.agent_of(room.conversation)
        agent = kepthelpers.by_id(folder, ident) if ident else None
        if (agent or {}).get("task") or not ident or (agent is None and len(room.history) > 1):
            return agent
        agent = kepthelpers.begin(folder, ident, crossing.by_hand(said), i18n.t("agents.new", i18n.lang(self.config())), time.time())
        self.chat_changed()
        return agent

    def _agent_told(self, room: PageChat, agent: dict, said: dict, items: list) -> bool:
        """What the reply to `said` made of the agent of `room`, `agent` as the reply found it; whether its instructions
        are others now. The model's words for them stand only where nothing but what they typed can have written them
        (agentchats.heard); else what they typed is added as it is."""
        told, name, task, kind = next((item["agent"] for item in items if item.get("agent")), None), "", "", ""
        if told and told["theirs"] and not said.get(crossing.PASTED):
            name, task, kind = told["name"], told["task"], told["kind"]
        elif told and not agent.get("new") and (typed := crossing.by_hand(said).strip()):
            task = f"{agent['task']}\n{typed}"
        return kepthelpers.told(self.helpers_folder(), agent, name, task, str(said["seq"]), kind)

    def undo_told(self, chat: str, seq: int) -> None:
        """The instructions of the agent of `chat` as they were before the reply `seq` changed them."""
        room = self.room(chat)
        reply = next((m for m in room.history if m["seq"] == seq and m.get("retold")), None)
        if reply is None:
            raise ValueError("agent_changed")
        kepthelpers.undo(self.helpers_folder(), channels.agent_of(room.conversation), reply["retold"])
        reply["retold"] = ""
        self._save_chat(room)

    async def rename_chat(self, payload: dict) -> dict:
        title = " ".join(str(payload.get("title") or "").split())
        if not title or len(title) > TITLE_MAX:
            raise ValueError("invalid_title")
        chat = self.room(payload.get("id"))
        if chat is self._main:
            raise ValueError("invalid_chat")
        chat.title = title
        self._save_chat(chat)
        return {"ok": True}

    async def search_chats(self, words: str) -> dict:
        """The messages, the steps of replies and the chats' names that hold every one of `words`, the newest first
        (pagechat.messages_with); no “Temporary chat” is searched."""
        rooms = {chat.id: (chat.title, chat.at, chat.history) for chat in self._all_chats() if not chat.private}
        return await asyncio.to_thread(messages_with, self.db, rooms, words[:SEARCH_WORDS])

    async def delete_chat(self, payload: dict) -> dict:
        """The chat and all that was kept of it; a message or an agent's assignment there still waiting for its turn goes
        with it, not carried out."""
        chat = self.room(payload.get("id"))
        if chat is self._main:
            raise ValueError("invalid_chat")
        for one in self._waiting:
            if one.room is chat:
                one.stop("stopped")
        if self.agent_runs.get(ident := channels.agent_of(chat.conversation)) == "queued":
            await self.stop_assignment(ident, self._assignments[ident][0])
        async with self._chat_lock:
            # Another page may have deleted it meanwhile.
            chat = self.room(chat.id)
            del self._chats[chat.id]
            self.media.prune(chat.delete())
            given.kept(self.desktop).forget(chat.conversation)
            # Its chat record goes with it (what was kept about them stays), so no search of past chats finds it.
            with contextlib.suppress(NotReady):
                await self.character.forget_chat(chat.conversation, [c.conversation for c in self._all_chats()])
            # And the developers' record of its turns' tool calls.
            await asyncio.to_thread(tooltrace.forget, self.runtime(), [chat.conversation])
            await asyncio.to_thread(winfit.forget, chat.conversation)
            # Its commands in the background end first, untold (shell/jobs.py), so none writes to what goes below.
            await asyncio.to_thread(jobs.forget, lambda job: job.conversation == chat.conversation)
            if chat.private:
                await asyncio.to_thread(self.forget_private)
                return {"ok": True}
            # Its scratch folder (shell/scratch.py), the files it gave the person (shell/library.py) and its checkpoints,
            # the copies of their files that its turns' undo keeps (shell/checkpoint.py).
            await asyncio.to_thread(scratch.forget, self.home, chat.conversation)
            for kept in (library, checkpoint):
                await asyncio.to_thread(kept.forget, self.home, lambda conversation: conversation == chat.conversation)
        return {"ok": True}

    # -- the conversations of the main chat (pagechat.talks): one chat that goes on, whose parts are named and deleted as
    # the chats of ChatGPT and Claude are, a deletion asked once and taken back for a moment as Gmail does

    async def new_talk(self) -> dict:
        """“New topic”: the model goes on without what was said before, as after “Clear context”, the main chat keeps all of
        it, and the mark it leaves there begins the next conversation of the sidebar. One not written in yet is not begun
        again."""
        async with self._chat_lock:
            newest = (spans(self._main.history) or [[{"role": TALK}]])[-1]
            if [m["role"] for m in newest] == [TALK]:
                return {"ok": True}
            try:
                await self.character.clear_context(self._main.conversation)
            except NotReady:
                raise ValueError("activity_unavailable") from None
            # When it began, to the moment: the clear's mark and the turns after it are told apart from those before by it.
            self._append([{"role": TALK, "t": time.time()}])
            self._save_chat()
        return {"ok": True}

    def _talk(self, ident) -> tuple[list[dict], dict | None]:
        """The conversation of the main chat whose first message is numbered `ident`, and the first of the one after it."""
        found = spans(self._main.history)
        at = next((n for n, span in enumerate(found) if span[0]["seq"] == ident), None)
        if at is None:
            raise ValueError("invalid_chat")
        return found[at], found[at + 1][0] if at + 1 < len(found) else None

    async def rename_talk(self, payload: dict) -> dict:
        """A name they give a conversation, which stays whatever the model would call it."""
        title = " ".join(str(payload.get("title") or "").split())
        if not title or len(title) > TITLE_MAX:
            raise ValueError("invalid_title")
        head = self._talk(payload.get("id"))[0][0]
        head[TALK] = {"title": self._main.masked(title), "own": True}
        self._save_chat()
        return {"ok": True}

    async def delete_talk(self, payload: dict) -> dict:
        """A conversation of the main chat out of it at once, and all kept of it gone once UNDO_S have passed
        (`_purge_talk`); what was saved to memory stays. In the newest, the reply under way, a message waiting for its turn
        and a scheduled run stop first, and a question there goes unanswered. {"ok", "token"}: what takes it back."""
        main = self._main
        ident = payload.get("id")
        if self._talk(ident)[1] is None and (any(one.room is main for one in self._waiting) or self.replying(main.conversation)
                                             or (self.schedule is not None and self.schedule.running
                                                 and self.schedule.room is main)):
            for one in self._waiting:
                if one.room is main:
                    one.stop("stopped")
            await self.stop_turn(main.conversation)
            async with self._chat_lock:
                token = self._hold_talk(ident)
        else:
            token = self._hold_talk(ident)
        self._save_chat()
        self._talk_timers[token] = asyncio.get_running_loop().call_later(UNDO_S, self._purge_later, token)
        return {"ok": True, "token": token}

    def _purge_later(self, token: str) -> None:
        purge = asyncio.ensure_future(self._purge_talk(token))
        self._purges.add(purge)
        purge.add_done_callback(self._purges.discard)

    def _hold_talk(self, ident) -> str:
        span, after = self._talk(ident)
        main = self._main

        def began(head: dict) -> float:
            return head["t"] if head["role"] == TALK else datetime.fromisoformat(head["at"]).timestamp()
        if after is None:
            token = main.hold(ident, main.seq + 1, began(span[0]), time.time())
        else:
            token = main.hold(ident, after["seq"], began(span[0]), began(after))
        held = main.held[token]["messages"]
        for asked, (room, entry) in list(self._asked.items()):
            if room is main and any(entry is m for m in held):
                del self._asked[asked]
        self.character.held_back(main.conversation)
        return token

    async def undo_talk(self, payload: dict) -> dict:
        """A deleted conversation back where it was, while its undo lasts."""
        # Its timer is there while it lasts: one whose purge waits for the character is no longer taken back.
        if (timer := self._talk_timers.pop(str(payload.get("token") or ""), None)) is None:
            raise ValueError("invalid_chat")
        timer.cancel()
        self._main.unhold(str(payload["token"]))
        self._save_chat()
        return {"ok": True}

    async def flush_talks(self) -> None:
        """Every deleted conversation still held goes now: before a turn of the main chat, whose model must not read it,
        and as the app starts and ends."""
        for token in list(self._main.held):
            await self._purge_talk(token)
        await asyncio.gather(*self._purges)

    async def _purge_talk(self, token: str) -> None:
        """All that was kept of a deleted conversation goes: its commands in the background, its messages with their
        pictures and files, its files in the chat's scratch folder, what its turns gave the person and the copies their
        undo keeps, the developers' record of its tool calls, and what the character keeps of it
        (memory.Memory.forget_span); no older copy stays in the database. Nothing for one taken back or gone already."""
        if (timer := self._talk_timers.pop(token, None)) is not None:
            timer.cancel()
        main = self._main
        held = main.held.get(token)
        if held is None:
            return
        messages, since, until = held["messages"], held["since"], held["until"]
        try:
            await self.character.forget_span(main.conversation, since, until, held["newest"])
        except NotReady:
            # Its memory held by another program for now: all of it stays out of sight, and goes at the next flush.
            return
        if main.release(token) is None:
            return
        self._save_chat()
        # Its commands still in the background end, untold in the conversations after it (shell/jobs.py).
        await asyncio.to_thread(jobs.forget, lambda job: job.conversation == main.conversation and since <= job.began <= until)
        folder = scratch.folder(self.home, main.conversation)
        remove([folder / Path(a["at"]).name for m in messages for a in m.get("attachments") or () if a.get("at")])
        made = frozenset(step["what"] for m in messages for step in m.get("trace") or () if step.get("tool") in TOKEN_STEPS)
        await asyncio.to_thread(tooltrace.forget_span, self.runtime(), main.conversation, since, until)
        if made:
            for kept in (library, checkpoint):
                await asyncio.to_thread(kept.forget, self.home, lambda conversation: False, made)
        self.db.scrubbed()

    def private_media(self) -> set[str]:
        """The stored pictures and attached files that temporary chats alone show."""
        shown: dict[bool, set[str]] = {True: set(), False: set()}
        for chat in self._all_chats():
            shown[chat.private].update(*map(stored_names, chat.history))
        return shown[True] - shown[False]

    def forget_private(self) -> None:
        """What the temporary chats no longer open left on the disk: their scratch folders, the files they gave the
        person, their turns' undo copies and the tool results kept for the model. What a program still holds goes the
        next time (panels/shell.tidy)."""
        def gone(conversation: str) -> bool:
            return channels.private_chat(conversation) and self.room_of(conversation) is None
        for kept in (library, checkpoint):
            kept.forget(self.home, gone)
        left = [*scratch.private(self.home), *spill.private(self.runtime().parent)]
        # Named after the files, so a chat opened meanwhile keeps its own.
        held = [channels.file_name(chat.conversation) for chat in self._all_chats() if chat.private]
        files.destroy([path for path in left if not any(name in os.path.basename(path) for name in held)])

    def cut_short(self, conversation: str, turn: str) -> None:
        """The files the reply changed which the app stopped in the middle of, in its chat with their undo."""
        room = self.room_of(conversation)
        if room is not None and not any(step.get("tool") == "changes" and step.get("what") == turn
                                        for message in room.history for step in message.get("trace") or ()):
            self._append([{"role": "assistant", "text": "", "stopped": True, "trace": [{"tool": "changes", "what": turn}]}], room)
            self._save_chat(room)

    def keep_work(self, conversation: str, work: dict) -> None:
        """What the turn under way in `conversation` did so far (dm._work_so_far), kept with its chat until its reply is
        there: the message it answers, and what the page shows of it, without the texts only the code view draws."""
        room = self.room_of(conversation)
        if room is None or (work["told"] and self._replying is None):
            # Deleted meanwhile, or over already.
            return
        item = {**work["item"], "trace": [{key: value for key, value in step.items() if key not in CODE_OUTPUT}
                                          for step in work["item"]["trace"]]}
        with contextlib.suppress(sqlite3.Error):
            room.keep_work({"turn": work["turn"], "step": work["step"], "told": work["told"], "entry": self._text_entry(item),
                            "said": self._replying[1]["seq"] if work["told"] else None})

    def _tell_work(self, room: PageChat, said: dict | None, code: str, asking: bool = False) -> bool:
        """What a turn in `room` did that came to no reply, told where the reply to `said` would stand, with why (`code`): the
        person sees it and can undo it, and the character is told, so it is not done again. `asking`: the act under way
        waited for their answer. Of a scheduled run only what it changed is told here, as its Board says the rest.
        Whether anything was."""
        work = room.work
        if work is None or work["said"] != (said and said["seq"]):
            return False
        entry, step, told = work["entry"], work["step"], work["told"]
        done = bool(entry.get("trace") or entry.get("activity")) or (step is not None and not asking)
        if step:
            # A change it was in the middle of telling (panels/shell.py tidy).
            self.cut_turns.add(work["turn"])
        if done and told:
            self.character.cut_off(room.conversation, told, timed_out=code == "timeout", unanswered=asking)
            if step and step["tool"] in DOING_LONG:
                entry.setdefault("trace", []).append({**step, "status": "unanswered" if asking else "no_answer"})
            # What it changed, with its Undo: under a later reply it would be taken for that one's.
            self.changed.attach([entry])
            if self.schedule is not None:
                self.schedule.attach([entry])
            room.append([{**entry, "why": {"code": code, **said.pop("why", {})}}])
            said.pop("failed", None)
        with self.db.write():
            if told is None and any(one["tool"] == "changes" for one in entry.get("trace") or ()):
                self.cut_short(room.conversation, work["turn"])
            room.keep_work(None)
            self._save_chat(room)
        return done

    def tell_cut_off(self) -> None:
        """The turns the app closed on that had done something, told once the character is there (Character.built)."""
        for room in self._all_chats():
            if room.work is None:
                continue
            said = next((m for m in room.history if m["seq"] == room.work["said"] and m.get("failed") == "interrupted"), None)
            with contextlib.suppress(sqlite3.Error):
                if said is None and room.work["told"]:
                    # Its reply was kept after all.
                    room.keep_work(None)
                else:
                    self._tell_work(room, said, "interrupted", room.asking)

    def settle_run(self, room: PageChat, task: str, due: float) -> None:
        """The run in `room` of the scheduled task `task` that was due at `due` is over: what it changed can be undone under
        what it said, though it did not finish or its task is gone."""
        if room.work is None:
            return
        said = [m for m in room.history if (m.get("task") or {}).get("id") == task and m["task"]["due"] == int(due)]
        changed = [step for step in room.work["entry"].get("trace") or () if step["tool"] == "changes"]
        if changed and said and not any(step in changed for m in said for step in m.get("trace") or ()):
            said[-1].setdefault("trace", []).extend(changed)
        with contextlib.suppress(sqlite3.Error):
            self._tell_work(room, None, "")

    def _entry(self, item: dict) -> dict | None:
        """A reply item as a chat message: text, or a picture stored for the page
        to show; None for what the page cannot show."""
        kind = item.get("type")
        if kind == "text" and str(item.get("text") or "").strip():
            return self._text_entry(item)
        if kind == "memory" and updated(item.get("saved")):
            # What a fold changed from this chat: one quiet “Memory updated” line, a row for each change with “Undo” (engine/character.py).
            return {"role": "memory", "update": str(item.get("update") or "")[:64], "saved": updated(item["saved"])}
        if kind == "image":
            name = self.media.keep_picture(item.get("b64"))
            if name:
                return {"role": "assistant", "picture": name}
        return None

    def _text_entry(self, item: dict) -> dict:
        card = life.clean_card(item.get("card"))
        # A find of the library's, brought by the reply: its card as the share step makes it.
        found = self.library().get(str(item["card"].get("id") or "")) if card else None
        if found is not None:
            card = life.said(found).get("card") or card
        # What the character looked up for this reply: its sources, links the page shows, and the calls.
        sources = [{k: str(s.get(k) or "")[:300] for k in ("title", "url", "site")}
                   for s in item.get("sources") or [] if isinstance(s, dict)
                   and str(s.get("url") or "").startswith(("https://", "http://"))][:4]
        trace = _trace(item)
        # The reply's reasoning where the model returned it: seconds and text (abilities.note_reasoning).
        thought = item.get("thinking") if isinstance(item.get("thinking"), dict) else {}
        thinking = {"s": int(thought["s"]) if isinstance(thought.get("s"), (int, float)) else 0,
                    "text": str(thought.get("text") or "")[:8000]} if thought.get("text") else None
        # The memories the reply drew on (engine/dm.py), listed under it.
        used = memories((item.get("memory") or {}).get("used"))
        # One entry for each call the turn made (lookups.ChatLookups.note).
        activity = [{k: str(a.get(k) or "")[:200] for k in ("place", "mark", "line", "status", "thumb")}
                    for a in item.get("activity") or [] if isinstance(a, dict)][:50]
        return {"role": "assistant", "text": str(item["text"]), **({"card": card} if card else {}),
                **({"sources": sources} if sources else {}), **({"trace": trace} if trace else {}),
                **({"activity": activity} if activity else {}),
                **({"thinking": thinking} if thinking else {}), **({"memory": {"used": used}} if used else {}),
                # Stopped part way through its words, cut off at its length limit, or not finished, with why
                # (engine/dm.py).
                **({"stopped": True} if item.get("stopped") else {}), **({"short": True} if item.get("short") else {}),
                **({"why": _why(item["failure"])} if item.get("failure") else {})}

    def chat_entries(self, items: list) -> list[dict]:
        return [entry for entry in map(self._entry, items) if entry]

    def _save_chat(self, chat: PageChat | None = None) -> None:
        left = (chat or self._main).save()
        if left:
            self.media.prune(left)
        self.chat_changed()

    # The window app replaces these to tell its pages at once (window.py); elsewhere nothing is told.
    def chat_changed(self) -> None:
        """A chat was saved: a reply, a remark, something shared or said unasked."""

    def figure_changed(self) -> None:
        """The character's figure may be another now."""

    def busy(self, doing: str) -> None:
        """The window app replaces this: a reply is on its way ("thinking"), or "" when it is in (window.py pet_busy)."""

    def page_drawn(self) -> None:
        """The window app replaces this: a page has drawn the chat it opens on (window.py page_drawn)."""

    def take_said(self, conversation: str, items: list) -> None:
        """What the character said on its own (the follow-up of a plan) joins the chat it is for."""
        chat = self.room_of(conversation)
        # A chat replaced or deleted since, or one being forgotten: nothing is shown for it.
        if chat is None or self._forgetting:
            return
        entries = self.chat_entries(items)
        if entries:
            chat.append(entries)
            self._save_chat(chat)

    async def stop_chat(self, chat: str = MAIN_CHAT, why: str = "stopped", mark: str = "", turn: str = "") -> dict:
        """The stop button, or the page done waiting (`why` "timeout"): the reply
        under way in `chat` is cancelled, and the message it was answering is
        kept, marked, to send again. Answers once the reply has ended, so the
        page then reads the message as kept. The message the page marked `mark`, still waiting for its turn, never gets
        one, and the chat keeps nothing of it. A press that arrives before its message is held for it (STOP_AWAITS_S).
        `turn` (`_holder`): that turn alone, from the waiting row of another message."""
        why = why if why in ("stopped", "timeout") else "stopped"
        if turn:
            holder = self._holder()
            if (holder.get("chat"), holder.get("turn")) != (chat, turn):
                return {"stopped": False}
            return await (self._stop_reply(why) if chat else self._stop_run(turn))
        room = self.room(chat)
        waited = time.monotonic() + STOP_AWAITS_S
        while True:
            # Another page's reply in the same chat is not this message's.
            replying = self._replying is not None and self._replying[0] is room and (not mark or mark == self._mark)
            waiting = [one for one in self._waiting if one.room is room
                       and (one.mark == mark if mark else not replying)]
            if waiting or replying or time.monotonic() > waited:
                break
            await asyncio.sleep(0.05)
        for one in waiting:
            one.stop(why)
        if waiting or not replying:
            return {"stopped": bool(waiting)}
        return await self._stop_reply(why)

    async def stop_turn(self, conversation: str) -> None:
        """The turn under way in `conversation`, a reply or a scheduled run, stopped as by its chat's Stop."""
        turn = self._holder()
        held = self._replying[0] if self._replying is not None else self.schedule.room if self.schedule is not None else None
        if turn and held is not None and held.conversation == conversation:
            await self.stop_chat(turn["chat"], turn=turn["turn"])

    async def _stop_run(self, ident: str) -> dict:
        """The scheduled run `ident` under way is stopped as a reply is, once it has reached its model call."""
        while self.schedule.running == ident:
            if self.character.stop(self.schedule.room.conversation):
                self.schedule.stopped = True
                return {"stopped": True}
            await asyncio.sleep(0.05)
        return {"stopped": False}

    async def _stop_reply(self, why: str) -> dict:
        """The reply under way cancelled, and its end awaited."""
        room, said, ended = self._replying
        said["stopping"] = why

        def stop() -> bool:
            if said["stopping"] == "timeout":
                # The page gave up waiting: the reply says so, never that they stopped it.
                self.character.ran_out(room.conversation)
            return self.character.stop(room.conversation)
        stopped = stop()
        # Pressed before the reply has reached its model call, there is nothing to cancel yet: it is asked again
        # until there is, or until the reply has ended. A slow start is waited out, so no stop is lost.
        while not stopped and not ended.is_set():
            await asyncio.sleep(0.05)
            if ended.is_set():
                break
            stopped = stop()
        if stopped:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(ended.wait(), 10)
        return {"stopped": stopped}

    def writing(self, chat: str = MAIN_CHAT):
        """The reply under way in `chat` as it is written, as server-sent events for as long as it is on its way. Each
        holds its reasoning, "text" (all of it) or "textAdd" (what followed), "s" (the seconds spent on it) and "going"
        (the model is at it), and its words, "words" or "wordsAdd", both as the chat's page may show them now. The way
        chat services send a reply, as deltas of one stream (DeepSeek `reasoning_content` and `content` deltas, Anthropic
        `thinking_delta` and `text_delta`). A chat that is not there is refused before anything is streamed; a request
        that arrives before its message's reply has begun waits for it, as a stop does."""
        room = self.room(chat)

        def piece(name: str, before: str, now: str) -> dict:
            return {f"{name}Add": now[len(before):]} if now.startswith(before) else {name: now}

        async def events():
            waited = time.monotonic() + STOP_AWAITS_S
            read = sent = {"text": "", "words": "", "s": 0, "going": False}
            seen = False
            while True:
                began = time.monotonic()
                if self._replying is not None and self._replying[0] is room:
                    seen = True
                    now = self.character.writing(room.conversation)
                    if now is not None and now != read:
                        read = now
                        shown = {**now, **{name: room.masked_so_far(now[name]) for name in ("text", "words")}}
                        if shown != sent:
                            event = {**piece("text", sent["text"], shown["text"]), "s": shown["s"],
                                     **piece("words", sent["words"], shown["words"]), "going": shown["going"]}
                            sent = shown
                            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                elif seen or self._replying is not None or (time.monotonic() > waited and not self._chat_lock.locked()):
                    # Another chat's reply is under way: the page asks again once this one's turn has come, as a
                    # stream held open meanwhile takes one of the few connections a browser gives the app.
                    return
                # A long reply takes longer to look over: the looks then come further apart, not one after another.
                await asyncio.sleep(max(WRITING_EVERY_S, 4 * (time.monotonic() - began)))
        return events()

    async def forget_chat(self) -> dict:
        """Forget everything the main chat remembers, the chats it left behind
        included, then start it anew. The plain chats the page still lists keep
        theirs."""
        async with self._chat_lock:
            self._forgetting = True
            try:
                forgotten = await self.character.forget_chat(
                    self._main.conversation, [chat.conversation for chat in self._chats.values()])
            except NotReady:
                raise ValueError("activity_unavailable") from None
            finally:
                self._forgetting = False
            self.reset_chat()
            return {"ok": True, "forgotten": forgotten}

    # -- what the model reads of a chat (context design, stage S5): the gauge, “Summarize now” and “Clear context”

    def chat_context(self, chat: str = MAIN_CHAT) -> dict:
        return self.character.context(self.room(chat).conversation)

    async def compact_chat(self, chat: str = MAIN_CHAT) -> dict:
        """The chat's older turns condensed now, between replies: {"compacted", "failed"}."""
        async with self._chat_lock:
            try:
                return await self.character.compact(self.room(chat).conversation)
            except NotReady:
                raise ValueError("activity_unavailable") from None

    async def clear_context(self, chat: str = MAIN_CHAT) -> dict:
        """The model no longer reads the chat's turns before now; the page keeps every message."""
        async with self._chat_lock:
            room = self.room(chat)
            try:
                mark = await self.character.clear_context(room.conversation)
            except NotReady:
                raise ValueError("activity_unavailable") from None
            if room.private:
                room.mark = mark
            return {"ok": True, "summary": room.summary()}

    # -- a message and its reply

    def send(self, mark: str, work) -> asyncio.Task:
        """`work`, the `chat` call of the message `mark`, in a task of its own, so its answer is there for whoever asks
        for it (`answer`): the request that brought it, or a page opened since."""
        job = asyncio.create_task(work)
        self._sent[mark] = Sent(job)
        self.character.agent_jobs.add(job)

        def ended(_) -> None:
            self.character.agent_jobs.discard(job)
            if not job.cancelled():
                # Read here, so a failure nobody asks for is not reported as one never looked at.
                job.exception()
            job.get_loop().call_later(ANSWER_KEPT_S, self._sent.pop, mark, None)
        job.add_done_callback(ended)
        return job

    async def answer(self, mark: str) -> dict:
        """What `chat` gives for the message `mark`, once it is there. While that message stands in line, at once
        {"waiting": the turn it waits for}: a browser gives the app six connections, and every waiting message would
        hold one. ValueError "generic" for a message not on its way, nor answered just now."""
        if (sent := self._sent.get(mark)) is None:
            raise ValueError("generic")
        in_line = asyncio.ensure_future(sent.in_line.wait())
        await asyncio.wait({sent.job, in_line}, return_when=asyncio.FIRST_COMPLETED)
        in_line.cancel()
        return sent.job.result() if sent.job.done() else {"waiting": self._holder()}

    async def chat(self, text: str, after: int | None = None, retry: int | None = None,
                   chat: str = MAIN_CHAT, reply_to: str = "", attachments: list | None = None,
                   choices: list | None = None, answering: int | None = None,
                   approved_agent: dict | None = None, mark: str = "", pasted: list | None = None,
                   own: bool = False, edit: int | None = None, refs: list | None = None) -> dict:
        """Send `text` in one chat; returns the reply and every message since `after`. `pasted`: the stretches of it
        the page saw pasted (crossing.PASTED).
        `own`: sent from the app's own page, where alone an agent is begun or told how to work (`_begun`) and a message
        edited.
        `retry` resends an unanswered message; `edit` sends their latest message again as edited (`_take_edited`); `refs`:
        what it points at (chatrefer.py); with `answering`, that "no"
        message's own words are answered and `text` is unread. ValueError "key_required" with no model, "generic" when
        empty, "invalid_message" past 8000 characters, "stopped" when it was stopped before its turn came (`mark`,
        stop_chat)."""
        picked = [c for c in TURN_CHOICES if c in (choices if isinstance(choices, list) else [])]
        if not settingsfile.connected(self.config()):
            raise ValueError("key_required")
        if not text.strip() and not attachments and not refs and retry is None and edit is None and answering is None:
            raise ValueError("generic")
        refs = chatrefer.taken(refs)
        # An edit puts files back, which only a press on the app's own page does (panels/shell.py shell_undo).
        if edit is not None and not own:
            raise ValueError("local_only")
        if len(text) > 8000:
            raise ValueError("invalid_message")
        room = self.room(chat)
        shown = {"seq": answering} if answering is not None else {
            "text": text, **crossing.marked(text, pasted), "attachments": attachments or [], "choices": picked,
            "retry": retry, **({"edit": edit} if edit is not None else {}),
            "quote": self._quoted(self._shared(room, reply_to))}
        async with self._turn(room, approved_agent is None, mark, answering, shown) as line:
            began = time.monotonic()
            room = self.room(chat)
            read = line.records if line is not None else None
            taken = await self._attached(room, mark, shown, attachments) if attachments and read is None else []
            if approved_agent is not None:
                ident = channels.agent_of(room.conversation)
                # Its name, instructions and access as approved; a use of it by name since changes none of them.
                if not ident or not kepthelpers.same(kepthelpers.by_id(self.helpers_folder(), ident), approved_agent):
                    raise ValueError("agent_gone")
                self.agent_runs[ident] = "running"
                self.chat_changed()
            elif not self.agent_pending(ident := channels.agent_of(room.conversation)):
                # The chat goes on from what became of its last assignment.
                self.agent_runs.pop(ident, None)
            if edit is not None:
                again, picked, marks, gone = await self._take_edited(room, edit, picked)
            else:
                (again, picked, marks), gone = self._take_retried(room, retry, picked), []
            shown_refs, referred = await self._referred(room, refs)
            if shown_refs:
                marks["refs"] = shown_refs
            if approved_agent is not None:
                marks["assigned"] = True
            answer = None if answering is None else self._take_answer(room, answering)
            if answer is not None:
                text = answer["text"]
            # Stored and recorded with no wait between, so no save in between finds them unshown.
            records = [*(again if edit is not None else []), *self.media.keep(taken)] if taken else read or again
            if not text.strip() and not records and not refs:
                raise ValueError("generic")
            room.titled(text, records)
            if answer is None:
                said, quotes = self._record_asked(room, text, records, picked, reply_to,
                                                  {**marks, **crossing.marked(text, pasted)}, line)
            else:
                said, quotes = answer, _quotes(room)
            if approved_agent is not None:
                room.launch("")
            agent = self._begun(room, said) if own and not marks.get("assigned") else None
            # A conversation of the main chat with no name yet: the reply gives it one (`_reply`).
            untitled = room is self._main and TALK not in talk_of(room.history, said["seq"])[0]
            items = await self._reply(room, said, quotes, text, records, picked, again=retry is not None,
                                      assigned=bool(marks.get("assigned")), untitled=untitled, referred=referred)
            if title := next((item.pop("title") for item in items if item.get("title")), ""):
                head = talk_of(room.history, said["seq"])[0]
                head.setdefault(TALK, {"title": room.masked(clip(one_line(title), TITLE_MAX))})
            said.pop("pending", None)
            if any(item.get("type") == "cut" for item in items):
                # Longer than the model reads at once: the character took its head and tail (dm._cut_message).
                said["cut"] = True
            stopped = said.pop("stopping", "")
            # The cut's mark is no reply: a cut message that got no words waits to be sent again.
            shown = [item for item in items if item.get("type") != "cut"]
            if stopped and not shown:
                # Stopped from the page: nothing came, and the message waits to be sent again.
                self._unanswered(said, stopped, room)
                return {"reply": "", "stopped": True, **room.view(said["seq"] - 1 if after is None else after)}
            self._refuse_unanswered(room, said, items, shown)
            entries = self._reply_entries(items, began)
            if agent and self._agent_told(room, agent, said, items):
                next(e for e in reversed(entries) if e["role"] == "assistant")["retold"] = str(said["seq"])
            room.append(entries)
            scrub = next((i["scrub"] for i in items if isinstance(i.get("scrub"), dict)), None)
            # A forget's message, the question it asked and the reply stay as they are; a turn not to keep goes whole.
            turn = room.history[next(i for i, m in enumerate(room.history) if m is said):]
            dropped = 0
            with self.db.write():
                # The reply takes the place of what was kept of it meanwhile, before anything is forgotten.
                self._save_chat(room)
                room.keep_work(None)
            if scrub:
                dropped = self._scrub_chats(scrub, room, set() if scrub.get("unsaid") else set(map(id, turn)))
                self._save_chat(room)
            if not room.private:
                # A “Temporary chat” tells the recommender nothing.
                await self._chat_finds(items, entries, said.get("quote"))
            reply = "\n".join(str(i.get("text", "")) for i in items if i.get("type") == "text")
            done = {"reply": reply, **({"stopped": True} if stopped else {})}
            if dropped or gone:
                # Earlier messages went, or the turn edited: the page draws the chat afresh.
                return {**done, "forgotLines": dropped + len(gone), **room.view()}
            return {**done, **room.view(said["seq"] - 1 if after is None else after)}

    def _read(self, room: PageChat, raw: list) -> list:
        """What came with a message checked and read, its files laid in the chat's scratch folder."""
        files = any(isinstance(item, dict) and item.get("kind") == "file" for item in raw)
        folder = scratch.made(self.home, room.conversation) if files else ""
        if files and not folder:
            raise ValueError("generic")
        return read_attachments(raw, Path(folder) if folder else None)

    async def _attached(self, room: PageChat, mark: str, shown: dict, raw: list) -> list:
        """`_read` off the page's thread, as a long document takes its time, where a stop still finds the message
        (`stop_chat`)."""
        reading = InLine(room, mark, shown, asyncio.ensure_future(asyncio.to_thread(self._read, room, raw)), reading=True)
        self._waiting.append(reading)
        try:
            await asyncio.wait({reading.turn})
        finally:
            self._waiting.remove(reading)
        if reading.why:
            raise ValueError(reading.why)
        return reading.turn.result()

    @staticmethod
    def _take_retried(room: PageChat, retry: int | None, picked: list) -> tuple[list, list, dict]:
        """The unanswered message `retry` names leaves the chat: its attachments, its choices unless the message sent
        again chose its own, and its marks: what was pasted into it, and that the model wrote it, an agent's assignment."""
        if retry is None:
            return [], picked, {}
        failed = next((m for m in room.history if m.get("seq") == retry and m.get("failed")), {})
        # The name of the conversation it began stays with that conversation: on the message after it, else on this one.
        span = talk_of(room.history, retry) if TALK in failed else []
        room.history = [m for m in room.history if m is not failed]
        named = {}
        if span and span[0] is failed:
            if span[1:]:
                span[1].setdefault(TALK, failed[TALK])
            else:
                named[TALK] = failed[TALK]
        return (failed.get("attachments") or [], picked or failed.get("choices") or [],
                {**crossing.marked(str(failed.get("text") or ""), failed.get(crossing.PASTED)),
                 **({"assigned": True} if failed.get("assigned") else {}), **named})

    async def _take_edited(self, room: PageChat, seq: int, picked: list) -> tuple[list, list, dict, list]:
        """Their latest message `seq` taken back to be sent again as edited, as Claude Code's /rewind restores code and
        conversation (code.claude.com/docs/en/checkpointing) and Codex's backtrack reverts before the turn
        (codex-rs/tui/src/app_backtrack.rs): the model no longer reads the turn, the files its reply changed are put back
        (`undo_turn`), and the turn leaves the chat. What `_take_retried` gives of the message, and the messages after it
        that went. ValueError "generic" for a message that is not their latest of this conversation, "edit_held" while a
        file its reply changed cannot be put back yet."""
        at = next((n for n, m in enumerate(room.history) if m.get("seq") == seq), None)
        said = room.history[at] if at is not None else {}
        later = room.history[at + 1:] if at is not None else []
        if said.get("role") != "user" or said.get("answers") or said.get("assigned") or said.get("pending") or any(
                m.get("role") in ("user", TALK) or m.get("task") for m in later):
            raise ValueError("generic")
        since = datetime.fromisoformat(said["at"]).timestamp()
        steps = [step for m in later for step in m.get("trace") or ()]
        # Files first: one still held keeps the turn, whose undo copies would go with it, and its Undo stays to press again.
        held = [await self.undo_turn(turn) for turn in dict.fromkeys(
            step["what"] for step in steps if step.get("tool") == "changes")]
        if any(done.get("held") for done in held):
            raise ValueError("edit_held")
        # A job the reply left running, one that only reads too, ends with the turn, and the model is not told of it.
        await self.end_jobs(room.conversation,
                            [step["job"] for step in steps if step.get("tool") == "shell" and step.get("job")])
        try:
            await self.character.forget_span(room.conversation, since, math.inf, True)
        except NotReady:
            raise ValueError("activity_unavailable") from None
        # A question of the turn left for a later message goes with it, as with a deleted conversation (`_hold_talk`).
        for ident, (where, entry) in list(self._asked.items()):
            if where is room and any(entry is m for m in later):
                del self._asked[ident]
        room.history = room.history[:at + 1]
        said["failed"] = "edited"
        # The name the reply gave the conversation goes with it; one they gave stays.
        if not (said.get(TALK) or {}).get("own"):
            said.pop(TALK, None)
        await asyncio.to_thread(tooltrace.forget_span, self.runtime(), room.conversation, since, math.inf)
        if made := frozenset(step["what"] for step in steps if step.get("tool") in TOKEN_STEPS):
            for kept in (library, checkpoint):
                await asyncio.to_thread(kept.forget, self.home, lambda conversation: False, made)
        return (*self._take_retried(room, seq, picked), later)

    async def undo_turn(self, turn: str) -> dict:
        """The files a turn changed put back, as its Undo does; the shell's routes replace this (panels/shell.py)."""
        return {}

    async def end_jobs(self, conversation: str, ids: list[str]) -> None:
        """The background jobs `ids` of an edited turn ended and left untold; the shell's routes replace this (panels/shell.py)."""

    async def _referred(self, room: PageChat, refs: list[dict]) -> tuple[list[dict], list[dict]]:
        """What a message points at (chatrefer.taken) as it shows and as the model reads it. A temporary chat reads no
        other conversation, and none reads a temporary one or itself."""
        shown, parts = [], []
        for ref in refs:
            if ref["kind"] == "path":
                one = await asyncio.to_thread(chatrefer.pointed, ref)
            elif room.private:
                raise ValueError("generic")
            elif ref["kind"] == "talk":
                title = next((talk["title"] for talk in talks(self._main.history) if talk["id"] == ref["id"]), "")
                one = chatrefer.snapshot(ref, title, self._talk(ref["id"])[0], self._main.conversation)
            else:
                other = self.room(ref["id"])
                if other is room or other.private or other is self._main:
                    raise ValueError("generic")
                one = chatrefer.snapshot(ref, self._chat_title(other), other.history, other.conversation)
            shown.append(one[0])
            parts.append(one[1])
        return shown, parts

    def refer(self, words: str, chat: str, roots: list[str]) -> dict:
        """The rows of the @ picker in `chat` for `words` (chatrefer.py): files and folders under the granted `roots`, and
        the conversations and chats it may point at."""
        room = self.room(chat)
        rows = chatrefer.paths(words, roots)
        if not room.private:
            others = [{"id": c.id, "title": self._chat_title(c), "agent": bool(channels.agent_of(c.conversation))}
                      for c in self._chats.values() if c is not room and not c.private]
            rows += chatrefer.chats(words, talks(self._main.history), others)
        return {"rows": rows}

    def _chat_title(self, room: PageChat) -> str:
        """A chat's name as the sidebar shows it: an agent's chat by the agent's name."""
        ident = channels.agent_of(room.conversation)
        return next((h["name"] for h in kepthelpers.load(self.helpers_folder())["kept"] if h["id"] == ident), "") \
            if ident else room.title

    @staticmethod
    def _take_answer(room: PageChat, seq: int) -> dict:
        """The person's no to a question (answer_said), not yet answered as a message: kept where they typed it and
        marked pending again. Taken once: a message answered already is refused."""
        said = next((m for m in room.history if m.get("seq") == seq and m.get("role") == "user" and m.get("answers")
                     and (m.get("pending") or m.get("failed"))), None)
        if said is None:
            raise ValueError("generic")
        said.pop("failed", None)
        said.pop("why", None)
        said["pending"] = True
        return said

    # -- a question of the reply under way, and its answer (safety/cardwait.py)

    def question_said(self, conversation: str, entry: dict) -> None:
        """A question a step of the reply under way waits on joins that reply's chat as the character's message,
        after the request and before the reply; a picture the fold shows is stored as the chat's pictures are. Only
        into the chat of the reply under way, and only when its conversation is the asking step's; a scheduled run's
        question joins the chat it runs in."""
        if self._replying is not None and self._replying[0].conversation == conversation:
            room = self._replying[0]
        elif self.schedule is not None and self.schedule.running and conversation == self.schedule.room.conversation:
            # A scheduled run is no reply to a message (panels/schedule.py `_turn`), and what it asks is asked in
            # the chat it runs in: unseen there, the step would wait on a question nobody can answer.
            room = self.schedule.room
        else:
            return
        detail = entry["ask"]["detail"]
        if detail.get("picture"):
            detail["picture"] = self.media.keep_picture(detail["picture"])
            if not detail["picture"]:
                del detail["picture"]
        room.append([entry])
        self._asked[entry["ask"]["id"]] = (room, entry)
        with contextlib.suppress(sqlite3.Error):
            self._save_chat(room)

    def replying(self, conversation: str) -> bool:
        """Whether the reply in `conversation` is still on its way: its turn may be over a moment before it is kept."""
        return self._replying is not None and self._replying[0].conversation == conversation

    def in_line(self) -> bool:
        """Whether a message of the person's waits for the turn under way to end."""
        return bool(self._waiting)

    def said_meanwhile(self, conversation: str, entry: dict) -> int | None:
        """A message that joins the chat of the reply under way before that reply is there: what the person typed on the pill
        while the character works in a program, and its line back (desk/panel.py). Its number, None where no reply is on its
        way in `conversation`."""
        if self._replying is None or self._replying[0].conversation != conversation:
            return None
        room = self._replying[0]
        (said,) = room.append([{**entry, crossing.MEANWHILE: True}])
        with contextlib.suppress(sqlite3.Error):
            self._save_chat(room)
        return said["seq"]

    def steer(self, chat: str, mark: str, text: str, ident: str, pasted: list | None = None, withdraw: bool = False) -> dict:
        """A message typed while the reply in `chat` to the page's message `mark` is under way, which that reply reads once its
        current calls end (`take_steers`), as Claude Code passes a message queued while it runs tool calls and Codex a pending
        steer: {"ok": False} when that reply takes no more, and the page queues it behind the reply. `withdraw`: the one
        named `ident`, not read yet, goes back to the page's queue ({"ok": True} when it was still there)."""
        room = self.room(chat)
        steers = self._steers if self.replying(room.conversation) and mark == self._mark else None
        if withdraw:
            held = next((one for one in steers or () if one["steer"] == ident), None)
            if held is not None:
                steers.remove(held)
            return {"ok": held is not None}
        if steers is None or not ident or not text.strip() or len(text) > 8000:
            return {"ok": False}
        steers.append({"role": "user", "text": text, "steer": ident, **crossing.marked(text, pasted)})
        return {"ok": True}

    def take_steers(self, conversation: str, last: bool) -> list[str]:
        """The messages typed into the reply under way in `conversation` since it last looked (surface.heard), now in its
        chat after what it did. `last`: its answer is written, and what was typed from then on waits for the next turn, as
        Claude Code sends a message queued during an answer after it."""
        if self._steers is None or not self.replying(conversation):
            return []
        if last:
            self._steers = None
            return []
        taken, self._steers = self._steers, []
        for entry in taken:
            self.said_meanwhile(conversation, entry)
        return [entry["text"] for entry in taken]

    def answer_said(self, ident: str, state: str, line: str = "", pending: bool = False,
                    pasted: list | None = None) -> int | None:
        """How question `ident` was decided ("yes", "no", "unanswered", or "left": a browser act the next message
        beside the page may still answer), kept on it with the time; the person's words, when there are any, after
        it as their message, marked `pending` (a typed no) until they are answered as a message (chat
        `answering`), with what they `pasted` of them. The number of that message, or None. A question decided already is not decided again."""
        held = self._asked.get(ident)
        if held is None or held[1]["ask"]["state"] not in ("waiting", "left"):
            return None
        room, question = held
        question["ask"].update(state=state, at=now_iso())
        if state != "left":
            del self._asked[ident]
        seq = None
        if line.strip():
            (said,) = room.append([{"role": "user", "text": line, "answers": ident, **crossing.marked(line, pasted),
                                    **({"pending": True} if pending else {})}])
            seq = said["seq"]
        with contextlib.suppress(sqlite3.Error):
            self._save_chat(room)
        return seq

    def _record_asked(self, room: PageChat, text: str, records: list[dict], picked: list,
                      reply_to: str, marks: dict, line: InLine | None = None) -> tuple[dict, list[dict]]:
        """The person's message recorded in `room` with its `marks` (crossing.PASTED) and kept marked as
        pending, so a page process that ends
        mid-reply leaves it to send again; the quotes it carries to the character."""
        # The character's own record of the chat holds only what was said in turns: what it
        # shared since the person last spoke reaches it as quotes in this message.
        quotes = _quotes(room)
        asked = {"role": "user", "text": text, **marks, **({"attachments": records} if records else {}),
                 **({"choices": picked} if picked else {})}
        # The thing answered is quoted last, nearest the words about it, and shown in the message: what they reply
        # to, an aside no longer.
        answered = self._shared(room, reply_to)
        if answered:
            quotes = [q for q in quotes if q["of"] != answered["seq"]]
            quotes.append(_quote(answered))
            asked["quote"] = self._quoted(answered)
        # Recorded first, so what the character says on its own during the reply comes after it.
        (said,) = room.append([asked])
        said["pending"] = True
        with contextlib.suppress(sqlite3.Error), self.db.write():
            room.save()
            if line is not None:
                line.gone()
        return said, quotes

    @staticmethod
    def _shared(room: PageChat, ident: str) -> dict | None:
        """The newest message in `room` that brought the find `ident`."""
        return next((m for m in reversed(room.history) if ident and (m.get("card") or {}).get("id") == ident), None)

    @staticmethod
    def _quoted(message: dict | None) -> dict | None:
        """The find `message` brought, as the head of the person's bubble shows it."""
        return message and {k: message["card"].get(k) or "" for k in ("id", "title", "kind", "site", "picture")}

    def turn_s(self) -> float:
        """The seconds the page process waits for a reply, the time it waits on the person aside: the turn's own
        budget and a margin. The page's own timer starts from it (chatsend.js)."""
        from mibo.config.settings import AgentSettings  # noqa: PLC0415 start
        agent = self.character.agent
        # The running character's own; before one is built (or with a home it cannot be built for), the settings'.
        timeout = agent.llm_timeout_s if agent is not None else AgentSettings.from_env().llm_timeout_s
        # By the set the person's models give (acting.guardrails): the lean set puts no seconds on a turn.
        return turns.budget_s(timeout, acting.guardrails(self)["set"]) + REPLY_MARGIN_S

    async def _reply(self, room: PageChat, said: dict, quotes: list[dict], text: str, records: list[dict],
                     picked: list, again: bool = False, assigned: bool = False, untitled: bool = False,
                     referred: tuple = ()) -> list:
        """The character's reply to `said`, which the stop button may cancel; a failure leaves it unanswered.
        `again`: the words are an unanswered message sent again, which the character holds once (dm._answer);
        `assigned`: an agent's assignment, which the model wrote; `untitled`: the reply names the conversation too;
        `referred`: the parts of what the message points at (`_referred`)."""
        self._replying = (room, said, asyncio.Event())
        self._replying_at = time.time()
        self._steers = []
        named = turns.untitled.set(untitled)
        try:
            # Its own line, apart from what follows it.
            words = ([{"type": "text", "text": f"{text}\n" if records else text, **({"again": True} if again else {}),
                       **({"assigned": True} if assigned else {})}] if text.strip() else [])
            # Within the turn's limit and a margin, the time it waits on the person aside, as the turn counts it.
            return await turns.within(self.character.reply(
                room.conversation, [*quotes, *words, *referred, *self.media.parts(
                    records, scratch.folder(self.home, room.conversation))], choices=picked),
                lambda: self.turn_s() + self.character.away(room.conversation))
        except BaseException as error:
            self._unanswered(said, chat_failure(error), room)
            raise
        finally:
            turns.untitled.reset(named)
            self._replying[2].set()
            self._replying, self._steers = None, None
            # What this reply left in the status file is no step of whatever holds the chat next (a scheduled
            # run, before its own first step is written): it is given no clock there.
            self._replying_at = time.time()

    def _refuse_unanswered(self, room: PageChat, said: dict, items: list, shown: list) -> None:
        """A reply the model failed, or one with no words, leaves the message unanswered to send again, and is
        reported: here the admin checks the setup, so it is not chatted about."""
        failure = next((item["failure"] for item in items if item.get("reason") == "excuse"), None)
        if failure is None and shown:
            return
        # With no failure the character had no words for it.
        failure = failure or {"kind": "empty", "said": "", "until": 0}
        why = _why(failure)
        code = why.pop("code")
        if why:
            said["why"] = why
        self._unanswered(said, code, room)
        if code == "app_failed":
            raise AppFault("the turn failed in the app")
        if failure["kind"] in PROBLEMS or failure["kind"] == "window_small":
            # Something of the set-up or the message to change, where any other failure is the service's.
            raise ValueError(code)
        raise Unanswered(code)

    def _reply_entries(self, items: list, began: float) -> list[dict]:
        """The reply as chat messages."""
        entries = self.chat_entries(items)
        self.changed.attach(entries)
        if self.schedule is not None:
            # What the reply did to scheduled tasks, under it (panels/schedule.py).
            self.schedule.attach(entries)
        for entry in entries:
            # How long the turn took, shown with its steps (activity.js).
            if entry.get("trace"):
                entry["took"] = round(time.monotonic() - began)
        return entries

    def _scrub_chats(self, scrub: dict, room: PageChat, keep: frozenset | set = frozenset()) -> int:
        """Take what was forgotten (a sentence becomes `mark`) or not to be kept out of every chat's copy, in one
        transaction leaving no older copy; messages in `keep` stay. Returns how many messages changed."""
        lines = {" ".join(part.split()) for x in scrub.get("lines") or [] for part in [str(x), *str(x).split("\n")]}
        lines.discard("")
        said = person.forget_hit(scrub.get("words") or [], scrub.get("texts") or [], scrub.get("beside") or [])
        mark = scrub.get("mark")
        # The kept items that went (`ids`, their words as kept and shown in `items`), or all of them (`all`): every row
        # that lists one goes, whether or not the chats' lines went too.
        ids, items, everything = set(scrub.get("ids") or []), set(scrub.get("items") or []), bool(scrub.get("all"))
        changed, touched = 0, []
        for chat in self._all_chats():

            def hit(text: str, chat=chat) -> bool:
                return said(text) or (chat is room and " ".join(text.split()) in lines)

            def went(row: dict, hit=hit) -> bool:
                words = [str(row.get("text") or ""), *(row.get("was") or [])]
                return (everything or row.get("id") in ids or any(w in items for w in words)
                        or (bool(mark) and any(map(hit, words))))
            rows = []
            for m in chat.history:
                text = str(m.get("text") or "")
                stays = id(m) in keep
                told = ((m.get("ask") or {}).get("detail") or {}).get("lines") or []
                if mark and any(hit(line) for line in told):
                    # What a question named loses the words too, even where its sentence stays.
                    changed += 1
                    m = {**m, "ask": {**m["ask"], "detail": {**m["ask"]["detail"], "lines": [
                        person.scrub(line, hit, mark) if hit(line) else line for line in told]}}}
                # A kept item listed under a reply (what it looked up) or in a “Memory updated” line, as it is now or as it
                # was before a change, goes from the list too; a “Memory updated” line left with none goes.
                used = (m.get("memory") or {}).get("used") or []
                if any(map(went, used)):
                    changed += 1
                    left = [row for row in used if not went(row)]
                    m = {**{k: v for k, v in m.items() if k != "memory"}, **({"memory": {"used": left}} if left else {})}
                changed_there = m.get("settings") or []
                if any(hit(row["about"]) for row in changed_there):
                    changed += 1
                    left = [row for row in changed_there if not hit(row["about"])]
                    m = {**{k: v for k, v in m.items() if k != "settings"}, **({"settings": left} if left else {})}
                trace = m.get("trace") or []
                if mark and not stays and (lost := [_step_scrubbed(step, hit, mark) for step in trace]) != trace:
                    # What the chats' search finds a step by loses the words too, or the model's search would bring them back.
                    changed += 1
                    m = {**m, "trace": lost}
                saved = m.get("saved") or []
                if any(map(went, saved)):
                    changed += 1
                    left = [row for row in saved if not went(row)]
                    if not left:
                        continue
                    m = {**m, "saved": left}
                if stays or not hit(text):
                    rows.append(m)
                    continue
                changed += 1
                if mark:
                    text = person.scrub(text, hit, mark)
                    # Where the pasted stretches now end is not told: the whole of it counts as pasted.
                    rows.append({**m, "text": text, **({crossing.PASTED: [[0, len(text)]]} if m.get(crossing.PASTED) else {})})
            if len(rows) != len(chat.history) or any(a is not b for a, b in zip(rows, chat.history)):
                chat.history = rows
                touched.append(chat)
        # What is typed and not sent yet goes whole where it holds the words.
        drafts = [(chat, box, left) for chat in self._all_chats() for box in DRAFTS if (kept := chat.draft(box))
                  and (left := [m for m in kept if not said(m["text"])]) != kept]
        if touched or drafts:
            with self.db.write():
                for chat in touched:
                    self._save_chat(chat)
                for chat, box, left in drafts:
                    chat.keep_draft(box, left)
            self.db.scrubbed()
        if mark:
            # The reasoning in the developers' record loses the words too, and what the scheduled tasks keep of them.
            tooltrace.scrub(self.runtime(), said, mark)
            if self.schedule is not None:
                self.schedule.forget(lambda text: person.scrub(text, said, mark))
        return changed

    def _unanswered(self, said: dict, code: str, room: PageChat) -> None:
        """Kept, marked, so the person can see which message went unanswered and send it again; not one that something was
        done for, which would be done twice (`_tell_work`)."""
        said.pop("pending", None)
        with contextlib.suppress(sqlite3.Error):
            if self._tell_work(room, said, code):
                return
            said["failed"] = code
            self._save_chat(room)

    # -- what the character knows of the one person (person.json)

    async def person_write(self, action: str, payload: dict) -> dict:
        """forget one item, forget all, add one, the switches, the items of a pasted list kept, or “Undo” on a row of a
        “Memory updated” line (`id` the line's update, `row` its number); the view after it."""
        item, text, lines = str(payload.get("id") or ""), str(payload.get("text") or ""), payload.get("lines")
        row = payload.get("row")
        switches = {k: payload[k] for k in ("on", "chats", "health") if isinstance(payload.get(k), bool)}
        if (action not in PERSON_ACTIONS or len(item) > 64 or len(text) > 400
                or (action in ("forget", "forget_chats", "undo") and not item)
                or (action == "add" and not text.strip())
                or (action == "settings" and not switches)
                or (action == "undo" and not (type(row) is int and row >= 0))
                or (action == "import" and not (isinstance(lines, list) and 0 < len(lines) <= PERSON_IMPORT_MAX
                                                and all(isinstance(x, str) and 0 < len(x) <= 400 for x in lines)))):
            raise ValueError("invalid_chat")
        try:
            raw = await self.character.person_write(action, self._main.conversation, item, text,
                                                    {**switches, "lines": lines, "row": row})
        except NotReady:
            raise ValueError("activity_unavailable") from None
        scrub = raw.pop("scrub", None)
        if scrub:
            # The page's own copies of the chats lose the words too.
            async with self._chat_lock:
                self._scrub_chats(scrub, self._main)
                self._save_chat()
        if action == "undo":
            # The line keeps the row as undone, so it shows so when the chat is opened again.
            async with self._chat_lock:
                for chat in self._all_chats():
                    for m in chat.history:
                        if m.get("role") == "memory" and m.get("update") == item:
                            for told in m.get("saved") or []:
                                if told.get("n") == row:
                                    told["undone"] = True
                                    self._save_chat(chat)
        return raw

    async def remark(self, text: str) -> bool:
        """A line of its own about what its person is doing, into the main chat; False while a chat is busy."""
        if self._chat_lock.locked():
            return False
        async with self._chat_lock:
            # The page draws a remark as a quiet aside, not a reply.
            self._append([{"role": "assistant", "text": text, "remark": True}])
            self._save_chat()
        return True

    def closing(self) -> None:
        """The app begins to close, and its page takes no new request: a reply under way takes no further step, and a question
        that waits goes unanswered."""
        self.character.closing()
        cardwait.asking(self).closing = self

    def close(self) -> None:
        with self.setup_lock:
            self.closed = True
        private = [ident for ident, chat in self._chats.items() if chat.private]
        if private:
            for ident in private:
                self.media.prune(self._chats.pop(ident).delete())
            self.forget_private()
        taste.settle(self.runtime())
