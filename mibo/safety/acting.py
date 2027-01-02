"""How much the character may do by itself: one mode for every place it acts, read again at every action. "off" does
not act; "read" only looks and reads; "auto" (the default) lets code pass plain reads and undoable acts, the reviewer
judge the rest, and the chat ask where it does not pass. No mode loosens a costly act (`HARD`): asked every time, no
always-allow, no earlier yes reaching it. The reviewer passes nothing while no request of the person's own is under
way. After Claude Code's auto mode and Codex's approvals reviewer."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path

from mibo import guards
from mibo.model import abilities, usage
from mibo.model.endpoints import chat_completions_url
from mibo.safety import crossing, reviewfloor, watched
from mibo.safety.cardwait import COSTLY
from mibo.safety.review import REVIEWABLE, endpoint, judged, room
from mibo.store import db, storage
from mibo.store.appfiles import json_known
from mibo.text import channels, i18n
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


def in_run(workspace) -> bool:
    board = getattr(workspace, "schedule", None)
    return board is not None and bool(board.running)


def did(workspace) -> None:
    """Called by a gate once a step that changes something is let through, before it is done: a scheduled run that has
    acted is not run again (panels/schedule.Board.did)."""
    if in_run(workspace):
        workspace.schedule.did()


def saw(workspace, deeds) -> None:
    """Called by a gate once `deeds` (safety/watched.py) are done: the acts of a run its person watches, of which the limit
    of the later ones is made."""
    if deeds and in_run(workspace):
        workspace.schedule.deeds += deeds


def stands(workspace, deeds) -> bool | None:
    """In a scheduled run held to what its person watched it do: whether each of `deeds` is one of those acts; one that is
    not is not to be done (review.beyond), and is kept for them as a proposal. None in any other turn."""
    limit = workspace.schedule.limit() if in_run(workspace) and deeds else None
    if limit is None:
        return None
    beyond = watched.beyond(limit, deeds, i18n.lang(workspace.config()))
    for line in beyond:
        workspace.schedule.hold(line)
    if beyond:
        guards.mark("mind.watched", "refused")
    return not beyond


class Modes:
    """The person's one mode, in the desktop folder's acting.json: {"mode": "off" | "read" | "auto"}."""

    def __init__(self, desktop: Path):
        self.desktop = Path(desktop)
        self.path = self.desktop / FILE
        self.lock = threading.Lock()

    def mode(self) -> str:
        """While another program holds the file, the mode as last read or set; PermissionError when it was never read
        here, so what they chose is never taken for the default. A damaged file is the mode it last held
        (appfiles.LASTING), and with none known reads only."""
        kept = json_known(self.path)
        if not kept and self.path.exists():
            try:
                json.loads(self.path.read_bytes().decode("utf-8-sig"))
            except ValueError:
                return "read"
        return kept["mode"] if kept.get("mode") in MODES else DEFAULT

    def set(self, mode: str) -> str:
        with self.lock:
            storage.atomic_write_text(self.path, json.dumps({"mode": mode}, ensure_ascii=False))
        return mode


def asked(workspace) -> list[dict]:
    """The person's own messages in the conversation whose turn is under way, from the app's chat record, never
    from the model: [{"text", "at", "chat": the conversation, "seq": its number in the chat}, with "answers" on one
    that answered a question, "replying_to" the character's line just before it, and the marks of what they pasted, what
    stood beside the chat and one sent into the turn (crossing.PASTED, BESIDE, MEANWHILE)], the latest last; none while
    no turn of theirs is under way."""
    if not workspace._chat_lock.locked():
        return []
    record = guards.doing(workspace)
    conversation, run = record.get("conversation"), record.get("run")
    if isinstance(run, dict) and (run.get("watched") or run.get("trial") or (
            run.get("scope") and not guards.older("mind").run_reads())):
        # A run they watch or watched, and a lean run that acts: the request is the task as its card showed it to them, never
        # an older message of the chat, which asked for something else (schedule_tool.standing reads the same words).
        return [{"text": str(run.get("words") or ""), "at": time.time(), "chat": conversation, "seq": 0}]
    room = next((chat for chat in [workspace._main, *workspace._chats.values()]
                 if chat.conversation == conversation), None)
    out, line = [], ""
    for message in room.history if room is not None else []:
        if message.get("role") == "assistant" and str(message.get("text") or "").strip():
            line = str(message["text"])
        if message.get("role") != "user" or not str(message.get("text") or "").strip():
            continue
        # The character's line just before it, for the reviewer to tell what a short reply refers to (review.REPLYING).
        replying, line = line, ""
        try:
            at = datetime.fromisoformat(str(message.get("at"))).timestamp()
        except ValueError:
            at = time.time()
        out.append({"text": str(message["text"]), "at": at, "chat": conversation, "seq": message["seq"],
                    **({"answers": True} if message.get("answers") else {}),
                    **({"replying_to": replying} if replying else {}),
                    **({crossing.PASTED: message[crossing.PASTED]} if message.get(crossing.PASTED) else {}),
                    **({crossing.MEANWHILE: True} if message.get(crossing.MEANWHILE) else {}),
                    # A scheduled run answers no message of theirs.
                    **({crossing.BESIDE: message[crossing.BESIDE]} if message.get(crossing.BESIDE) and not run else {})})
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
    elif not guards.placed(review) or guards.strict(review):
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
    ask = endpoint(base, values.get("LLM_API_KEY", ""), model, json_mode=json_mode,
                   usage_path=usage.usage_path(workspace.home, values))
    # How much of one act it is shown (review.messages).
    ask.room = room(workspace)
    return ask
