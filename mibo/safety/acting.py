"""How much the character may do by itself when it acts for the person: one mode for every place it acts in
(pages in the app's browser, other programs' windows, commands and files), chosen by the person (the pane's select and
Settings › Privacy & security set the same mode, /api/shell) and read again at every action, so a change made while a
task runs holds from its next step.

    off    it does not act at all; an acting call asks in the chat to turn it on inside the call (engine/turnon.py)
    read   it looks, reads, scrolls and moves between pages; nothing it does sends, saves or changes anything
           (in a program: it only looks; by command: it only reads files in the granted folders)
    auto   automatic review, the default: code first lets through what plainly only reads or moves about, or can
           be undone inside what the person granted (a page's own reads and telemetry, a tab or filter fetching
           what it shows, a read-only command, a file changed in a granted folder under each turn's checkpoint);
           the reviewer (review.py) then judges what is left of the reviewable kinds, and the chat asks the
           person (cardwait.py) only where it does not pass or code says always ask

What no mode loosens, decided here in code: a costly act (`HARD`, cardwait.COSTLY: paying or spending, a deletion
nothing restores, the account itself, access or private details handed over, a binding submission, settings, a
command past the checkpoint), whether code's structure names it or the reviewer reads it so (review.py `costly`), is
asked in the chat every time, with no always-allow, and no earlier yes reaches it (cardwait.reaches); a password,
payment detail or code is never typed or read by the character (the gates); an outward act skips the question only
by the reviewer's pass, the person's always-allow for that site where the reviewer would only have asked, or a yes
earlier in the turn, and never after the turn read material when it goes to a place the person did not name
(crossing.held). The reviewer passes nothing while no request of the person's own is under way.

Claude Code's auto mode with its classifier, Claude in Chrome's act-without-asking with its plan, Codex's
approvals reviewer and Qwen Code's approval modes are what this follows.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from mibo import guards
from mibo.model import abilities, usage
from mibo.model.endpoints import chat_completions_url
from mibo.safety import reviewfloor
from mibo.safety.cardwait import COSTLY
from mibo.safety.review import REVIEWABLE, endpoint, judged
from mibo.store import db, storage
from mibo.text import channels
from mibo.text.textproc import strip_web_desc

MODES = ("off", "read", "auto")
DEFAULT = "auto"
FILE = "acting.json"
# The kinds that ask in every mode, each time: the costly ones (the full set's; a check reads guards.costly()).
HARD = COSTLY
# The kinds whose windows ask in the chat every time before a picture of them is sent.
SENSITIVE = frozenset({"password_manager", "money", "mail"})


def sensitive_window(kind: str, password: bool = False, titled: str = "none") -> bool:
    """Whether a picture of a window asks before it goes to a model service: a window of a password manager, a bank
    or payment program or a mail client by the kind its program's file is read as (desk/kind.py), of a program whose
    kind could not be read, one whose title a model reads as showing anything but "none" or could not read
    (`titled`, kind.Kinds.titled: a title only adds a question), or, whatever the kind, one holding a password field
    (UI Automation IsPassword)."""
    return password or not kind or kind in SENSITIVE or titled != "none"


def decide(mode: str, kind: str, area: str = "browser") -> str:
    """What an action of an outside `kind` gets in `mode`: "refuse" (any mode but auto: read only, off, or one not
    known), "review" (a kind the reviewer reads) or "ask" (the person's: a costly kind code's structure already
    names, or one the reviewer does not read). A gate's structural sort of a press that sends is judged as the one
    kind "outward" (review.judged)."""
    if mode != "auto":
        return "refuse"
    if kind not in guards.costly() and judged(area, kind) in REVIEWABLE[area]:
        return "review"
    return "ask"


class Modes:
    """The person's one mode, in the desktop folder's acting.json: {"mode": "off" | "read" | "auto"}."""

    def __init__(self, desktop: Path):
        self.desktop = Path(desktop)
        self.path = self.desktop / FILE
        self.lock = threading.Lock()

    def mode(self) -> str:
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8")).get("mode")
        except (OSError, ValueError, AttributeError):
            return DEFAULT
        return kept if kept in MODES else DEFAULT

    def set(self, mode: str) -> str:
        with self.lock:
            self.desktop.mkdir(parents=True, exist_ok=True)
            storage.atomic_write_text(self.path, json.dumps({"mode": mode}, ensure_ascii=False))
        return mode


def asked(workspace) -> list[dict]:
    """The person's own messages in the conversation whose turn is under way, from the app's chat record, never
    from the model: [{"text", "at", "chat": the conversation, "seq": its number in the chat}, with "answers" on one
    that answered a question], the latest last; none while no turn of theirs is under way."""
    if not workspace._chat_lock.locked():
        return []
    record = guards.doing(workspace)
    conversation, run = record.get("conversation"), record.get("run")
    if isinstance(run, dict) and run.get("scope") and not guards.older("mind").run_reads():
        # A lean run that acts: the request is the task as its card showed it to them, never an older message of
        # the chat, which asked for something else (schedule_tool.standing reads the same words).
        return [{"text": str(run.get("words") or ""), "at": time.time(), "chat": conversation, "seq": 0}]
    room = next((chat for chat in [workspace._main, *workspace._chats.values()]
                 if chat.conversation == conversation), None)
    out = []
    for message in room.history if room is not None else []:
        if message.get("role") != "user" or not str(message.get("text") or "").strip():
            continue
        try:
            at = datetime.fromisoformat(str(message.get("at"))).timestamp()
        except ValueError:
            at = time.time()
        out.append({"text": str(message["text"]), "at": at, "chat": conversation, "seq": message["seq"],
                    **({"answers": True} if message.get("answers") else {})})
    return out[-8:]


def kept(workspace) -> list[str]:
    """What the app keeps of the person (personview.private) and the name its settings give them, for code's floor:
    outgoing text that carries any of it past their words asks (reviewfloor.kept_in), with what the newest lines they typed
    make common (reviewfloor.Kept). From the character's own store while it runs, else from the file."""
    from mibo.recall import person, personview  # noqa: PLC0415 up
    agent = workspace.character.agent
    runtime = workspace._runtime()
    store = agent.person_store if agent is not None else person.Person(runtime / person.FILE)
    # Their own lines in the app's chats alone: other people's, and the character's a page can steer, would let a
    # kept word be made common.
    page = channels.dm_routing_key(f"{channels.PAGE_PLATFORM}:")
    end = page[:-1] + chr(ord(page[-1]) + 1)
    chat = db.at(runtime).read("SELECT text FROM chatlog WHERE conv >= ? AND conv < ? AND self = 0 AND gone = 0 "
                               "ORDER BY t DESC LIMIT ?", (page, end, reviewfloor.COMMON_READ))
    # Only what they typed: the fenced rest of their line (cards of the character's quoted in, links, files,
    # pictures read) is outside material too.
    return reviewfloor.Kept([workspace.config().get("ADMIN_NAME", ""), *personview.private(store)],
                       (strip_web_desc(text) for (text,) in chat))


def guardrails(workspace) -> dict:
    """The guardrail set the person's settings give, and why, for Settings and the turn's limits: {"set", "why": the
    `guards` locale key that says it, "model": the model that sentence names, "choice"}. By the model that acts
    (LLM_DM_MODEL, blank for LLM_MODEL) and the review model (LLM_MODEL); a round the backup model answers is placed
    by its own name as it runs (engine/loop.py)."""
    values = workspace.config()
    review = str(values.get("LLM_MODEL") or "")
    acts = str(values.get("LLM_DM_MODEL") or "") or review
    choice = guards.chosen(workspace._runtime() / "desktop")
    if choice != guards.BY_MODEL:
        why, model = "full_chosen", ""
    elif not guards.placed(acts):
        why, model = "full_model", acts
    elif not guards.placed(review):
        why, model = "full_reviewer", review
    else:
        why, model = "lean", acts
    return {"set": guards.resolve(acts, review, choice), "why": why, "model": model, "choice": choice}


def choose_guardrails(workspace, choice: str) -> None:
    """The person's choice of guardrail set (guards.CHOICES), kept in the desktop folder's guardset.json, which each
    round reads (engine/loop.py)."""
    desktop = workspace._runtime() / "desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    storage.atomic_write_text(desktop / guards.CHOICE_FILE, json.dumps({"choice": choice}))


def reviewer(workspace):
    """The reviewer's one model call, on the person's own model service as the app's settings name it; in JSON
    mode where the app's check measured the model keeps to it; counted in the page's tally."""
    values = workspace.config()
    base, model = values.get("LLM_BASE_URL", ""), values.get("LLM_MODEL", "")
    json_mode = abilities.can(workspace.home / "runtime", chat_completions_url(base), model, "json") == "yes"
    return endpoint(base, values.get("LLM_API_KEY", ""), model, json_mode=json_mode,
                    usage_path=usage.usage_path(workspace.home, values))
