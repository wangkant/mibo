"""What the character keeps for its person to look at when they choose (the app's “For you” list, the mark beside
the pet). Nothing here is brought to them.

A round (`look`, then `keep`) goes through the ranking's best unseen finds (recommend.pool) and keeps those that
one fact about this person bears out, KEEP_MAX waiting at most, no two from one source or on one topic. The facts,
in the order they are looked for, the newest of a kind first:

    wonder     they typed the words a walk went looking for, and the walk kept this find
    mentioned  a line of theirs in a chat of the last MENTION_DAYS is about it
    like       a like they said is about it
    memory     something remembered of them is about it
    took       an earlier find on its main subject they liked, played through or came back to, TOOK_DAYS back
    read       a page on its main subject they read in the app's browser, TOOK_DAYS back, while that is shared

Whether a line, a like or a memory is about a find is the model's judgement: one call a round reads the finds it
has not read before against what is on record (`ask`) and names, for each, the entry it is about and the words of
that entry it rests on, which must be the entry's own. Subjects are the model's labels (labels.py). A topic ticked
at the first run is a box ticked once, and the character's own sentence on a find is the character's: neither
keeps one.

`<runtime>/foryou.json` holds references and times, none of the person's words: {"looked", "items": [{"id",
"kept_at", "fact": {"k", "ref", "at", "span"}}], "dropped": {id: at}, "read": {id: at}}; `span` is where in the
entry the words a fact rests on are, [start, length]. Every read looks each fact up again where it lives
(`Record.anchor`): a like taken back, a line or a memory forgotten or changed, a page deleted from the history
takes the find with it, and it is not kept again. A find leaves the list once the person did anything with it or a
surface showed it, and TELL_DAYS after it was kept.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Iterator
from functools import cached_property
from pathlib import Path

from mibo import life, profile, recommend, taste, today
from mibo.model.answer import first_object
from mibo.recall import person
from mibo.store import db
from mibo.store.appfiles import read_json
from mibo.store.library import BROWSED, DISMISSED, Item, Library
from mibo.store.storage import atomic_write_text
from mibo.text import channels
from mibo.text.textproc import UNTRUSTED_INPUT_RULES, clip, fence_pages, fence_user_data, strip_json_fences
from mibo.web import browsed

logger = logging.getLogger("mibo.foryou")

FILE = "foryou.json"
# In the app's settings (welcome.app_settings): off on a new install, on in a home that had finds before the
# switch existed (welcome.settle_keeping).
SWITCH = "keep_finds"
# The numbers below are our own; no product or paper sets them.
KEEP_MAX = 5
MENTION_DAYS = 14
TOOK_DAYS = 30
ORDER = ("wonder", "mentioned", "like", "memory", "took", "read")
# The model's kinds, by the letter an entry's id starts with in the call.
READ = {"L": "like", "F": "memory", "C": "mentioned"}
# An earlier find's title as a fact's word, at most this many characters [own choice].
TITLE_MAX = 32
# [own choice] One call reads at most READ_MAX finds against the newest LINES_MAX lines and FACTS_MAX memories,
# each cut to ENTRY_MAX characters; the words a fact rests on are at most SPAN_MAX characters of its entry.
READ_MAX, LINES_MAX, FACTS_MAX, ENTRY_MAX, SPAN_MAX = 12, 40, 30, 200, 40
EXCERPT = 160

_RUNS = "一-鿿ぁ-ヺー가-힣"
_RUN = re.compile(f"[{_RUNS}]")
_lock = threading.Lock()

_ASK = (
    "You keep finds for a person to look at later. Below is what is on record of them, each entry with an id, and "
    "numbered finds. For each find, give the id of the one entry it is truly about: the same particular thing, "
    "person, work, place or wish, not merely the same broad field. Copy the fewest words of that entry that name "
    "the thing, 1 to 4, exactly as the entry writes them. Most finds are about no entry: give null for those. "
    'Answer with JSON only: {"finds": [{"n": 1, "entry": "<id or null>", "words": "<copied words>"}]}.\n\n')


def on(desktop: Path) -> bool:
    return read_json(Path(desktop) / "app.json").get(SWITCH) is True


def _finder(term: str) -> re.Pattern:
    """`term` in casefolded text: a word of letters whole, a run of Han, kana or Hangul anywhere. A word is
    whole between such runs too ("take notes in Obsidian"), which are written with no space."""
    word = re.escape(term.casefold())
    letter = f"[^\\W\\d_{_RUNS}]"
    return re.compile(word if _RUN.match(term) else f"(?<!{letter}){word}(?!{letter})")


def _span(text: str, words) -> list[int] | None:
    """Where `words` are in `text`, [start, length], case aside; None when they are not there or too long."""
    words = " ".join(str(words or "").split())
    found = re.search(re.escape(words).replace(r"\ ", r"\s+"), text, re.I) if 0 < len(words) <= SPAN_MAX else None
    return [found.start(), len(found.group())] if found else None


class Record:
    """What is on record of the person at `now`, each part read once when a fact first asks for it."""

    def __init__(self, runtime: Path, now: float, lang: str):
        self.runtime, self.now, self.lang = Path(runtime), now, lang
        self.library = Library(self.runtime)

    @cached_property
    def events(self) -> list:
        from mibo.panels import feed
        return feed.events(self.runtime)

    @cached_property
    def topics(self) -> list[str]:
        from mibo.panels import feed
        return feed.load_topics(self.runtime)

    @cached_property
    def wonders(self) -> list[dict]:
        """The walks the person sent out with words they typed, newest first."""
        rows = [row for row in today._wonders(self.runtime)["done"] if row.get("typed")]
        return sorted(rows, key=lambda row: -row["at"])

    @cached_property
    def store(self) -> person.Person:
        return person.Person(self.runtime / person.FILE)

    @cached_property
    def lines(self) -> list[tuple]:
        """(chat, seq, when, text) of the person's own lines in their chats with the character, newest first: those
        that may be told back to them (person.Person.tellable: read by a fold while their health details were kept,
        and nothing of their health by the model's kind, no words read), and none while memory is off."""
        may = self.store.tellable()
        rows = db.at(self.runtime).read(
            "SELECT conv, seq, t, text FROM chatlog WHERE self = 0 AND gone = 0 AND t >= ? "
            "ORDER BY t DESC, seq DESC", (self.now - MENTION_DAYS * 86400,))
        return [(conv, seq, at, text) for conv, seq, at, text in rows
                if channels.is_dm(conv) and may(conv, seq, at, text)]

    @cached_property
    def likes(self) -> list[dict]:
        return sorted(profile.load(self.runtime, False)["likes"], key=lambda row: -row["at"])

    @cached_property
    def remembered(self) -> list[dict]:
        """What is remembered of them that may be a reason, newest first: nothing of their health, nothing
        they dislike, and nothing while memory is off."""
        if not self.store.on:
            return []
        rows = [fact for fact in self.store.facts()
                if fact["kind"] != "dislike" and not person.health(fact["kind"])]
        return sorted(rows, key=lambda fact: -fact["at"])

    @cached_property
    def entries(self) -> dict[str, tuple[str, float, str]]:
        """{ref: (kind, when, text)} of what a find may be about, newest first of each kind: the likes, what is
        remembered, the lines."""
        found = {f"like:{row['at']}": ("like", row["at"], str(row["topic"])) for row in self.likes}
        found.update({f"fact:{fact['id']}": ("memory", fact["at"], fact["text"]) for fact in self.remembered})
        found.update({f"chat:{conv}:{seq}": ("mentioned", at, text) for conv, seq, at, text in self.lines})
        return found

    def _subject(self, item: Item) -> tuple[str, str]:
        from mibo.panels import feed
        shaped = feed.shape(item, {})
        return (recommend.own_subject(item), shaped["title"]) if shaped else ("", "")

    @cached_property
    def history(self) -> dict:
        return taste.history(self.events)

    @cached_property
    def taken(self) -> dict[str, list[tuple]]:
        """Per subject, (when, id, title) of the earlier finds they liked, played through or came back to."""
        found: dict[str, list[tuple]] = {}
        since = self.now - TOOK_DAYS * 86400
        for ident, h in self.history.items():
            if (h["acted"] or 0) < since or not (h["like"] or h["back"] or taste._played(h)):
                continue
            item = self.library.get(ident)
            if item is None or item.via == BROWSED:
                continue
            own, title = self._subject(item)
            if own:
                found.setdefault(own, []).append((h["acted"], ident, title))
        return {own: sorted(rows, reverse=True) for own, rows in found.items()}

    @cached_property
    def pages(self) -> dict[str, list[tuple]]:
        """Per subject, (when, id, title) of the pages they read in the app's browser; none while that is not
        shared with the character."""
        found: dict[str, list[tuple]] = {}
        if not browsed.shared(self.runtime / "desktop"):
            return found
        for item in self.library.items(since=self.now - TOOK_DAYS * 86400):
            if item.via == BROWSED:
                own, title = self._subject(item)
                if own:
                    found.setdefault(own, []).append((item.seen_at, item.id, title))
        return {own: sorted(rows, reverse=True) for own, rows in found.items()}

    def how(self, ref: str) -> str:
        """What they did with the earlier find a "took" fact names: "like", "play", or "open" for one they came
        back to."""
        h = self.history[ref.removeprefix("item:")]
        return "like" if h["like"] else "play" if taste._played(h) else "open"

    @cached_property
    def held(self) -> list[re.Pattern]:
        """A finder for every word on record of the person that a sentence could take for a reason: what they
        said they like, the topics they ticked, what they sent a walk to look into."""
        names = [str(row["topic"]) for row in self.likes] + [row["w"] for row in self.wonders]
        names += [name for topic in self.topics for name in (topic, taste._topic_name(topic, self.lang))]
        return [_finder(name) for name in sorted({" ".join(name.split()) for name in names} - {""})]

    def touched(self, ident: str) -> bool:
        """Whether a surface showed the find or the person did anything with it."""
        from mibo.panels import feed
        return bool(feed.of(self.runtime, ident))

    # Each kind yields (ref, when, the word the fact rests on), newest first.

    def _wonder(self, item: Item, own: str) -> Iterator[tuple]:
        for row in self.wonders:
            if item.id in row["ids"]:
                yield f"wonder:{row['at']}", row["at"], row["w"]

    def _took(self, item: Item, own: str) -> Iterator[tuple]:
        for at, ident, title in self.taken.get(own, ()):
            if ident != item.id:
                yield f"item:{ident}", at, clip(title, TITLE_MAX)

    def _read(self, item: Item, own: str) -> Iterator[tuple]:
        for at, ident, title in self.pages.get(own, ()):
            if ident != item.id:
                yield f"item:{ident}", at, clip(title, TITLE_MAX)

    def fact(self, item: Item, judged: dict | None) -> dict | None:
        """The first fact about the person that bears this find out, as the store keeps it: the walk it came
        from, what the model read it as about (`judged`), an earlier find on its main subject; None for none."""
        own = recommend.own_subject(item)
        first = next(self._wonder(item, own), None)
        if first:
            return {"k": "wonder", "ref": first[0], "at": first[1]}
        if judged:
            return judged
        for kind in ("took", "read"):
            first = next(getattr(self, "_" + kind)(item, own), None)
            if first:
                return {"k": kind, "ref": first[0], "at": first[1]}
        return None

    def anchor(self, fact: dict, item: Item) -> str | None:
        """The word a kept fact rests on as it stands now; None when it no longer holds."""
        if fact["k"] in READ.values():
            entry = self.entries.get(fact["ref"])
            if entry is None:
                return None
            if fact["k"] == "like":
                return entry[2]
            start, length = fact.get("span") or (0, 0)
            word = entry[2][start:start + length].strip()
            return word or None
        own = recommend.own_subject(item)
        return next((word for ref, _, word in getattr(self, "_" + fact["k"])(item, own) if ref == fact["ref"]), None)


def _load(runtime: Path) -> dict:
    try:
        saved = json.loads((Path(runtime) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {"looked": saved.get("looked", 0.0), "items": saved.get("items", []), "dropped": saved.get("dropped", {}),
            "read": saved.get("read", {})}


def _save(runtime: Path, saved: dict) -> None:
    atomic_write_text(Path(runtime) / FILE, json.dumps(saved, ensure_ascii=False))


def _waiting(saved: dict, record: Record) -> list[dict]:
    """The kept finds that still hold, oldest kept first, each with its find and the word its fact rests on;
    `saved` loses the rest, and a find whose fact is gone is not kept again."""
    from mibo.panels import feed
    since = record.now - life.TELL_DAYS * 86400
    saved["dropped"] = {ident: at for ident, at in saved["dropped"].items() if at >= since}
    saved["read"] = {ident: at for ident, at in saved["read"].items() if at >= since}
    rows = []
    for entry in saved["items"]:
        item = record.library.get(entry["id"])
        shaped = feed.shape(item, {}) if item else None
        if (shaped is None or item.state == DISMISSED or item.told or entry["kept_at"] < since
                or record.touched(item.id)):
            continue
        word = record.anchor(entry["fact"], item)
        if word is None:
            saved["dropped"][item.id] = record.now
            continue
        rows.append({**entry, "anchor": word, "item": item, "shaped": shaped})
    saved["items"] = [{key: row[key] for key in ("id", "kept_at", "fact")} for row in rows]
    return rows


def _pool(record: Record, saved: dict, here: frozenset[str]) -> list[tuple[dict, Item]]:
    return [(shaped, item) for shaped, item in recommend.pool(record.library, record.events, record.now, record.topics,
                                                             set(here))
            if item.id not in saved["dropped"] and all(item.id != row["id"] for row in saved["items"])]


def unread(runtime: Path, now: float, lang: str, here: frozenset[str] = frozenset()) -> tuple[list[Item], dict]:
    """What a round asks the model about: the pool's first READ_MAX finds it has not read, while fewer than
    KEEP_MAX wait and something is on record, with what is on record; ([], {}) for nothing to ask."""
    record = Record(runtime, now, lang)
    with _lock:
        saved = _load(runtime)
        if len(_waiting(saved, record)) >= KEEP_MAX or not record.entries:
            return [], {}
        finds = [item for _, item in _pool(record, saved, here) if item.id not in saved["read"]][:READ_MAX]
    return finds, record.entries


def ask_prompt(finds: list[Item], entries: dict) -> tuple[str, str, dict[str, str]]:
    """The call that reads finds against what is on record (the newest FACTS_MAX memories and LINES_MAX lines),
    and the entry each id it gives stands for."""
    ids, rows = {}, []
    most = {"like": len(entries), "memory": FACTS_MAX, "mentioned": LINES_MAX}
    said = {"like": "they said they like", "memory": "remembered of them", "mentioned": "they said in a chat"}
    for letter, kind in READ.items():
        refs = [ref for ref, entry in entries.items() if entry[0] == kind][:most[kind]]
        for n, ref in enumerate(refs, 1):
            ids[f"{letter}{n}"] = ref
            text = " ".join(entries[ref][2].split())[:ENTRY_MAX]
            rows.append(f"{letter}{n} ({said[kind]}): {fence_user_data(text)}")
    things = "\n\n".join(f"{n}. [{item.kind}] {item.title}\nsite: {item.site}\n"
                         + " ".join((item.description or item.text).split())[:EXCERPT] for n, item in enumerate(finds, 1))
    return _ASK + UNTRUSTED_INPUT_RULES, "On record:\n" + "\n".join(rows) + "\n\nThe finds:\n" + fence_pages(things), ids


def judged(answer, finds: list[Item], entries: dict, ids: dict[str, str]) -> dict[str, dict]:
    """{find id: fact} of the answer's rows that name an entry and copy words that are that entry's own."""
    value = first_object(strip_json_fences(str(answer or "")))
    rows = value.get("finds") if isinstance(value, dict) else None
    found = {}
    for row in rows if isinstance(rows, list) else ():
        n, ref = (row.get("n"), ids.get(str(row.get("entry")))) if isinstance(row, dict) else (None, None)
        if not (isinstance(n, int) and 1 <= n <= len(finds) and ref) or finds[n - 1].id in found:
            continue
        kind, at, text = entries[ref]
        span = _span(text, row.get("words"))
        if span or kind == "like":
            found[finds[n - 1].id] = {"k": kind, "ref": ref, "at": at, **({"span": span} if span else {})}
    return found


def keep(runtime: Path, now: float, lang: str, here: frozenset[str] = frozenset(),
         read: dict[str, dict] | None = None, asked: list[str] = ()) -> int:
    """One round: what no longer holds leaves, and the ranking's best unseen finds a fact bears out are kept
    until KEEP_MAX wait, none from the source or on a topic of another kept one, none of those in `here`
    (the main chat already shows them). `read`: what the model read finds as about ({id: fact}), `asked` the finds
    it was asked about, not asked again. How many were kept."""
    from mibo.panels import feed
    record = Record(runtime, now, lang)
    with _lock:
        saved = _load(runtime)
        rows = _waiting(saved, record)
        saved["read"].update(dict.fromkeys(asked, now))
        veins = feed.Veins(record.runtime, record.topics)
        held = [veins.of(row["shaped"], row["item"]) for row in rows]
        kept = 0
        for shaped, item in _pool(record, saved, here):
            if len(held) >= KEEP_MAX:
                break
            vein = veins.of(shaped, item)
            if any(veins.same(vein, other) for other in held):
                continue
            fact = record.fact(item, (read or {}).get(item.id))
            if fact:
                saved["items"].append({"id": item.id, "kept_at": now, "fact": fact})
                held.append(vein)
                kept += 1
        _save(runtime, saved)
    return kept


async def look(runtime: Path, home: Path, values: dict, now: float, lang: str,
               here: frozenset[str] = frozenset()) -> int:
    """A round with the model: the finds it has not read are read against what is on record in one call, then
    kept (`keep`). Without a model, or when the call fails, the round keeps on the other facts alone."""
    import asyncio
    finds, entries = await asyncio.to_thread(unread, runtime, now, lang, here)
    read, asked = {}, []
    if finds and profile.configured(values):
        system, user, ids = ask_prompt(finds, entries)
        try:
            answer = await profile.ask(runtime, home, values, "keep", system, user,
                                       max_tokens=40 * len(finds) + 100, now=now)
        except Exception as exc:
            logger.warning("foryou: the model did not read the finds (%s)", type(exc).__name__)
        else:
            read, asked = judged(answer, finds, entries, ids), [item.id for item in finds]
    return await asyncio.to_thread(keep, runtime, now, lang, here, read, asked)


def waiting(runtime: Path, now: float, lang: str, record: Record | None = None) -> list[dict]:
    """The kept finds still to be looked at, oldest kept first, each {"id", "kept_at", "fact", "anchor", "item",
    "shaped"}. `record`: the caller's own of this moment, when it reads more from it. The "looked" an earlier
    version's “Recommendation history” list kept is no longer read."""
    with _lock:
        saved = _load(runtime)
        if not saved["items"]:
            return []
        was = json.dumps(saved)
        rows = _waiting(saved, record or Record(runtime, now, lang))
        if json.dumps(saved) != was:
            _save(runtime, saved)
    return rows


def fact_of(runtime: Path, ident: str) -> dict | None:
    """The fact a find waits on, as the store keeps it; None for one that is not kept."""
    return next((entry["fact"] for entry in _load(runtime)["items"] if entry["id"] == ident), None)
