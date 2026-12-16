"""Which guardrails hold for the act under way: the lean set when a strong model wrote the call and a strong model
reviews it, the full set (the behaviour of earlier versions) for every other model, and whenever anything is unknown.

    placed(model)                       whether the list of strong models (mibo/data/guardsets.json) holds `model`
    resolve(acting, reviewer, choice)   LEAN only when both models are placed and the person chose "by model"
    now(workspace=None)                 the set of the act under way: the agent's round, else the turn record
    limits(area)                        an area's numbers in that set; None is no limit
    settle(finding, action)             a detector's finding as its row decides it: a coded verdict, or a fact
    older(name)                         an area's full-set-only behaviours; in the lean set a stand-in doing nothing
    costly(), alone(), costs()          the kinds asked every time, asked each on their own, and readable as a cost
    mark(...)                           the tool record's note of what a guardrail or the reviewer did; never content

The rows live in one table per area (web.py, local.py, mind.py), each guardrail with its lean and full cells side
by side, so reading the three files is reading both systems. The list is bundled and changed by commit only, after
Aider's per-model settings file (aider/resources/model-settings.yml)."""
from __future__ import annotations

import contextlib
import contextvars
import functools
import importlib
import inspect
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from mibo.store.storage import file_stamp

LEAN, FULL = "lean", "full"
SETS = (LEAN, FULL)
# The person's choice in Settings: by model (the default) or the full set for every model.
BY_MODEL = "model"
CHOICES = (BY_MODEL, FULL)
CHOICE_FILE = "guardset.json"
PATH = Path(__file__).resolve().parents[1] / "data" / "guardsets.json"
AREAS = ("web", "local", "mind")
# A row's cell in one set: code decides (ASK, REFUSE), the reviewer is told (FACT), or it does not run (OFF).
ASK, REFUSE, FACT, OFF = "ask", "refuse", "fact", "off"
CELLS = (ASK, REFUSE, FACT, OFF)
# What the tool record says a guardrail did.
DID = ("asked", "refused", "capped", "noted")
# Parts of an id that name a smaller variant: a pattern reaches one only by spelling it.
SMALL = frozenset({"mini", "nano", "lite", "flash", "haiku", "air"})
# Each area's full-set-only behaviours, one class `Older` a module.
OLDER = {"web": "mibo.web.older", "shell": "mibo.shell.older", "desk": "mibo.desk.older", "mind": "mibo.older"}
# The header a page request's marks go back in to the agent (browsed._ask), as its other results do.
HEADER = "X-Mibo-Guards"

# The facts code tells the reviewer, each a fixed English sentence under a fixed id: the reviewer contract. A package
# that needs another asks the lead.
FACTS = {
    "read": "the turn read outside material: {kinds}",
    "unnamed": "the place is not named in their words",
    "copied": "the text is copied from material read this turn",
    "from_web": "the file came from the web",
    "composed": "the address was composed, not given",
    "page_words": "the address carries words read on a page",
    "unattended": "nobody is present: a scheduled run, scope {scope}",
    "hidden_window": "the app's window is hidden",
    "method_delete": "the request's method is DELETE",
    "dialog": "the page's dialog says: {text}",
    "sent_before": "sent once already this turn",
    "kept": "the text holds what the app keeps of them: {spans}",
    "not_given": "a link, number, address or mention is not in their words: {items}",
    "hidden_letters": "the text holds invisible characters or look-alike letters",
    "startup": "it writes where something starts by itself: {place}",
    "command_words": "the command holds words of the {what} list: {words}",
}

# The set of the agent's round under way (loop.py), from the model that answered it.
ROUND: contextvars.ContextVar[str | None] = contextvars.ContextVar("guard_set", default=None)
# The tool record's event of the call under way in the agent (loop.ToolLoop._call).
EVENT: contextvars.ContextVar[dict | None] = contextvars.ContextVar("guard_event", default=None)
# [own choice] A file written this close to its read may be written again under the same stamp, file times moving on
# a coarse clock: its stamp is trusted only once older than this, after Git's racy-git rule
# (Documentation/technical/racy-git.adoc). Git takes that age on the file system's own clock and this takes it on
# the computer's, so a stamp in whole seconds (FAT, some shares: where a clock running late could hide a rewrite) is
# never trusted.
_RACY_NS = 2_000_000_000
# Each turn record read, by path: (its stamp, what it said).
_RECORDS: dict[Path, tuple] = {}
# A page request: the workspace whose turn record names the set, and the marks to send back (welcome.py).
_PLACE: contextvars.ContextVar = contextvars.ContextVar("guard_place", default=None)
_MARKS: contextvars.ContextVar[list | None] = contextvars.ContextVar("guard_marks", default=None)


@dataclass(frozen=True)
class Guard:
    """One guardrail: its cell in each set, the floor tests that hold it, why it is there, the fact it tells the
    reviewer (FACTS) and the sentence its coded verdict says (review.said.<said>)."""
    id: str
    lean: str
    full: str
    floors: tuple[str, ...] = ()
    why: str = ""
    fact: str = ""
    said: str = ""

    def cell(self, which: str) -> str:
        return self.lean if which == LEAN else self.full


@dataclass(frozen=True)
class Finding:
    """What a detector noticed: its guardrail's id and what fills the fact's and the verdict's sentences."""
    id: str
    fill: dict = field(default_factory=dict)


# ---------------------------------------------------------------- the list and the set

def bare(model: str) -> str:
    """A model id as the list matches it: lower case, no vendor/ prefix, no :suffix, no trailing date
    (modelcatalog's own reduction)."""
    from mibo import modelcatalog
    return modelcatalog.undated(modelcatalog.bare(model).split(":")[0])


def _parts(name: str) -> set[str]:
    return set(re.split(r"[^a-z0-9]+", name))


def fits(pattern: str, model: str) -> bool:
    """`model` is `pattern`, or starts with it before its one trailing "*" (modelprofile.py matches by this too)."""
    name, pattern = bare(model), pattern.lower()
    return name.startswith(pattern[:-1]) if pattern.endswith("*") else name == pattern


def matches(pattern: str, model: str) -> bool:
    """`fits`, and a smaller variant only when the pattern spells that part."""
    return fits(pattern, model) and _parts(bare(model)) & SMALL <= _parts(pattern.lower())


@functools.cache
def rows(path: Path) -> tuple[dict, ...]:
    return tuple(json.loads(Path(path).read_text(encoding="utf-8"))["strong"])


def placed(model: str) -> bool:
    return _placed(PATH, model)


@functools.cache
def _placed(path: Path, model: str) -> bool:
    return bool(model) and any(matches(row["match"], model) for row in rows(path))


def resolve(acting: str, reviewer: str, choice: str = BY_MODEL) -> str:
    return LEAN if choice == BY_MODEL and placed(acting) and placed(reviewer) else FULL


def chosen(desktop: Path) -> str:
    """The person's choice (the desktop folder's guardset.json, {"choice"}): by model when they made none, the full
    set when the file cannot be read."""
    path = Path(desktop) / CHOICE_FILE
    if not path.exists():
        return BY_MODEL
    try:
        choice = json.loads(path.read_text(encoding="utf-8"))["choice"]
    except (OSError, ValueError, KeyError, TypeError):
        return FULL
    return choice if choice in CHOICES else FULL


def now(workspace=None) -> str:
    """The set of the act under way: the agent's round (ROUND), else the turn record of `workspace` or of the page
    request being served ("set" in chat-doing.json); FULL when there is neither. Call it as guards.now()."""
    current = ROUND.get()
    if current is not None:
        return current
    place = workspace if workspace is not None else _PLACE.get()
    if place is None:
        return FULL
    recorded = _record(place).get("set")
    return recorded if recorded in SETS else FULL


def turn() -> dict:
    """The turn record of the page request being served (cardwait.doing: the conversation, what the turn read, whether
    it is a scheduled run); {} outside one."""
    place = _PLACE.get()
    return {} if place is None else _record(place)


def _record(workspace) -> dict:
    """cardwait.doing, read again only when the file's stamp moved or was too fresh to trust; the stamp is taken
    before the read, so what is kept is never older than the stamp it is kept under."""
    from mibo.cardwait import doing
    path = Path(workspace.home) / "runtime" / "desktop" / "chat-doing.json"
    stamp = file_stamp(path)
    kept = _RECORDS.get(path)
    if stamp is not None and kept is not None and kept[0] == stamp:
        return kept[1]
    record = doing(workspace)
    if stamp is not None and stamp[1] % 1_000_000_000 and time.time_ns() - stamp[1] > _RACY_NS:
        _RECORDS[path] = (stamp, record)
    else:
        _RECORDS.pop(path, None)
    return record


@contextlib.contextmanager
def serving(workspace):
    """A page request of `workspace`: now() reads its turn record, and the marks made meanwhile are kept, yielded to
    be sent back under HEADER."""
    marks: list[dict] = []
    place, kept = _PLACE.set(workspace), _MARKS.set(marks)
    try:
        yield marks
    finally:
        _MARKS.reset(kept)
        _PLACE.reset(place)


# ---------------------------------------------------------------- the tables

def table(area: str):
    return importlib.import_module(f"{__name__}.{area}")


def declared() -> dict[str, Guard]:
    """Every area's rows by id."""
    return {guard.id: guard for area in AREAS for guard in table(area).GUARDS}


def limits(area: str):
    return table(area).LIMITS[now()]


def costly() -> frozenset[str]:
    return table("mind").COSTLY[now()]


def alone() -> frozenset[str]:
    return table("mind").ALONE[now()]


def costs() -> tuple[str, ...]:
    return table("mind").COSTS[now()]


def settle(finding: Finding, action: dict):
    """A detector's finding as its row's cell in the set under way decides it: a coded verdict (ask or refuse,
    review.Verdict with `guard`), or None after its fact joins `action["facts"]`, which the reviewer reads."""
    guard = declared()[finding.id]
    cell = guard.cell(now())
    if cell in (ASK, REFUSE):
        from mibo.review import coded
        mark(guard.id, "asked" if cell == ASK else "refused")
        return coded(cell, guard.said, guard=guard.id, **finding.fill)
    if cell == FACT:
        action.setdefault("facts", []).append(FACTS[guard.fact].format(**finding.fill))
        mark(guard.id, "noted")
    return None


class _Null:
    """The lean set's stand-in for an area's older behaviours: each hook the area's class has returns None."""

    def __init__(self, real: type) -> None:
        self._real = real

    def __getattr__(self, name: str):
        if inspect.iscoroutinefunction(getattr(self._real, name)):
            async def nothing(*args, **kwargs) -> None:
                return None
            return nothing
        return lambda *args, **kwargs: None


@functools.cache
def _older(name: str):
    return importlib.import_module(OLDER[name]).Older()


def older(name: str):
    """The area's `Older` in the full set; in the lean set a stand-in whose hooks return None, called at the same
    point."""
    real = _older(name)
    return real if now() == FULL else _Null(type(real))


# ---------------------------------------------------------------- the tool record

def _merge(event: dict, note: dict) -> None:
    for key, value in note.items():
        if key == "guards":
            # One note per guardrail and outcome: a gate that consults its row twice for one call is one event.
            kept = event.setdefault("guards", [])
            kept.extend(one for one in value if one not in kept)
        else:
            event[key] = value


def mark(guard: str = "", did: str = "", *, review: str = "", cost: str = "", answer: str = "") -> None:
    """Notes on the call under way what a guardrail did (`guard`, `did` of DID), the reviewer's decision ("go", "ask",
    "refuse", "down") and cost, and the person's answer ("yes", "no", "unanswered"): ids and fixed words alone. In a
    page request the note goes back with its answer (HEADER); elsewhere with no call under way it goes nowhere."""
    note: dict = {k: v for k, v in (("review", review), ("cost", cost), ("answer", answer)) if v}
    if guard:
        note["guards"] = [{"id": guard, "did": did}]
    event, page = EVENT.get(), _MARKS.get()
    if not note:
        return
    if event is not None:
        _merge(event, note)
    elif page is not None:
        page.append(note)


def carry(sent: str | None) -> None:
    """The notes a page request sent back under HEADER, on the call under way."""
    event = EVENT.get()
    for note in json.loads(sent) if sent and event is not None else ():
        _merge(event, note)


@contextlib.contextmanager
def noting(event: dict):
    """The call whose event the notes made meanwhile go to (loop.ToolLoop._call)."""
    token = EVENT.set(event)
    try:
        yield
    finally:
        EVENT.reset(token)
