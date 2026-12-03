"""What the character keeps for its person to look at when they choose (the app's 留给你 list, the mark beside
the pet). Nothing here is brought to them.

A round (`keep`) goes through the ranking's best unseen finds (recommend.pool) and keeps those that one fact
about this person bears out, KEEP_MAX waiting at most, no two from one source or on one topic. The facts, in
the order they are looked for, the newest of a kind first:

    wonder     they typed the words a walk went looking for, and the walk kept this find
    mentioned  a line of theirs in a chat of the last MENTION_DAYS has a word of its title
    like       a like they said that the find's own words say, or that names the subject they carry
    memory     something remembered of them names the subject its own words carry
    took       an earlier find on that subject they liked, played through or came back to, TOOK_DAYS back
    read       a page on that subject they read in the app's browser, TOOK_DAYS back, while that is shared

A topic ticked at the first run is a box ticked once, and the character's own sentence on a find is the
character's: neither keeps one.

`<runtime>/foryou.json` holds references and times, none of the person's words: {"looked", "items": [{"id",
"kept_at", "fact": {"k", "ref", "at"}}], "dropped": {id: at}}. Every read looks each fact up again where it
lives (`Record.anchor`): a like taken back, a line or a memory forgotten, a page deleted from the history takes
the find with it, and it is not kept again. A find leaves the list once the person did anything with it or a
surface showed it, and TELL_DAYS after it was kept. No model is called here.
"""
from __future__ import annotations

import json
import re
import threading
from collections.abc import Iterator
from functools import cached_property
from pathlib import Path

from . import browsed, channels, db, life, person, profile, recommend, subjects, taste, timewords, today
from . import setup_wizard as sw
from .library import BROWSED, DISMISSED, Item, Library
from .storage import atomic_write_text
from .textproc import _EN_STOPWORDS

FILE = "foryou.json"
# In the app's settings (welcome.app_settings): off on a new install, on in a home that had finds before the
# switch existed (welcome.settle_keeping).
SWITCH = "keep_finds"
# The numbers below are our own; no product or paper sets them.
KEEP_MAX = 5
MENTION_DAYS = 14
TOOK_DAYS = 30
# A word of a title is told as theirs when few of their lines have it and few titles in the library do: one in
# every other line or title says nothing of this person.
LINES_SHARE, TITLES_SHARE, FEW = 0.2, 0.02, 2
# A word of Latin letters is at least WORD_MIN long; a run of Han, kana or Hangul RUN_MIN to RUN_MAX.
WORD_MIN, RUN_MIN, RUN_MAX = 4, 2, 8
ORDER = ("wonder", "mentioned", "like", "memory", "took", "read")
# An earlier find's title as a fact's word, at most this many characters (as panels/feedpage.REASON_TITLE).
TITLE_MAX = 32

_RUNS = "一-鿿ぁ-ヺー가-힣"
_PIECES = re.compile(f"[{_RUNS}]+|[^\\W\\d_{_RUNS}]+")
_RUN = re.compile(f"[{_RUNS}]")
_lock = threading.Lock()


def on(desktop: Path) -> bool:
    return sw._read_json(Path(desktop) / "app.json").get(SWITCH) is True


def terms(title: str) -> list[str]:
    """The words of a title a line of the person's may share, longest first, as the title spells them: words
    of WORD_MIN letters that are not stop words, and every stretch of RUN_MIN to RUN_MAX characters of a run
    of Han, kana or Hangul that holds no function character."""
    found: dict[str, None] = {}
    for piece in _PIECES.findall(title):
        if not _RUN.match(piece):
            if len(piece) >= WORD_MIN and piece.casefold() not in _EN_STOPWORDS:
                found[piece] = None
            continue
        for size in range(min(RUN_MAX, len(piece)), RUN_MIN - 1, -1):
            for start in range(len(piece) - size + 1):
                part = piece[start:start + size]
                if not person._STOP_CHARS.intersection(part):
                    found[part] = None
    return sorted(found, key=len, reverse=True)


def _finder(term: str) -> re.Pattern:
    """`term` in casefolded text: a word of letters whole, a run of Han, kana or Hangul anywhere. A word is
    whole between such runs too ("用Obsidian记"), which are written with no space."""
    word = re.escape(term.casefold())
    letter = f"[^\\W\\d_{_RUNS}]"
    return re.compile(word if _RUN.match(term) else f"(?<!{letter}){word}(?!{letter})")


def _clip(title: str) -> str:
    title = " ".join(title.split())
    return title if len(title) <= TITLE_MAX else title[:TITLE_MAX - 1] + "…"


class Record:
    """What is on record of the person at `now`, each part read once when a fact first asks for it."""

    def __init__(self, runtime: Path, now: float, lang: str):
        self.runtime, self.now, self.lang = Path(runtime), now, lang
        self.library = Library(self.runtime)
        self._rare: dict[str, bool] = {}

    @cached_property
    def events(self) -> list:
        from .panels import feed
        return feed.events(self.runtime)

    @cached_property
    def topics(self) -> list[str]:
        from .panels import feed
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
        """(chat, seq, when, casefolded text) of the person's own lines in their chats with the character,
        newest first; none that speaks of their health, and none while memory is off."""
        if not self.store.on:
            return []
        rows = db.at(self.runtime).read(
            "SELECT conv, seq, t, text FROM chatlog WHERE self = 0 AND gone = 0 AND t >= ? "
            "ORDER BY t DESC, seq DESC", (self.now - MENTION_DAYS * 86400,))
        return [(conv, seq, at, text.casefold()) for conv, seq, at, text in rows
                if channels.is_dm(conv) and not person.health("", text)]

    @cached_property
    def said(self) -> str:
        return "\n".join(text for *_, text in self.lines)

    @cached_property
    def titles(self) -> list[str]:
        # The titles alone: the app's own poll reads this, and the things themselves are large.
        return [title.casefold() for title, in self.library.db.read("SELECT json_extract(item, '$.title') FROM library")]

    @cached_property
    def likes(self) -> list[dict]:
        return sorted(profile.load(self.runtime, False)["likes"], key=lambda row: -row["at"])

    @cached_property
    def remembered(self) -> list[dict]:
        """What is remembered of them that may be a reason, newest first: nothing of their health, nothing
        they dislike or said no to, and nothing while memory is off."""
        if not self.store.on:
            return []
        rows = [fact for fact in self.store.facts()
                if fact["kind"] != "dislike" and not person.health(fact["kind"], fact["text"])
                and not timewords.has_negation(fact["text"])]
        return sorted(rows, key=lambda fact: -fact["at"])

    def _subject(self, item: Item) -> tuple[str, str]:
        from .panels import feed
        shaped = feed.shape(item, {})
        return (recommend.own_subject(item, shaped), shaped["title"]) if shaped else ("", "")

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
        said they like, the topics they ticked, what they sent a walk to look into, the subjects of what is
        remembered of them."""
        names = [str(row["topic"]) for row in self.likes] + [row["w"] for row in self.wonders]
        names += [name for topic in self.topics for name in (topic, taste._topic_name(topic, self.lang))]
        names += [subjects.name(key, self.lang) for fact in self.remembered for key in subjects.mentioned(fact["text"])]
        return [_finder(name) for name in sorted({" ".join(name.split()) for name in names} - {""})]

    def touched(self, ident: str) -> bool:
        """Whether a surface showed the find or the person did anything with it."""
        from .panels import feed
        return bool(feed.of(self.runtime, ident))

    def rare(self, term: str, finder: re.Pattern) -> bool:
        if term not in self._rare:
            lines = sum(1 for *_, text in self.lines if finder.search(text))
            titles = sum(1 for title in self.titles if finder.search(title))
            # The find's own title is one of the titles.
            self._rare[term] = (lines <= max(FEW, LINES_SHARE * len(self.lines))
                                and titles - 1 <= max(FEW, TITLES_SHARE * len(self.titles)))
        return self._rare[term]

    # Each kind yields (ref, when, the word the fact rests on), newest first.

    def _wonder(self, shaped: dict, item: Item, own: str) -> Iterator[tuple]:
        for row in self.wonders:
            if item.id in row["ids"]:
                yield f"wonder:{row['at']}", row["at"], row["w"]

    def _mentioned(self, shaped: dict, item: Item, own: str) -> Iterator[tuple]:
        # Most words of a title are in none of their lines: those are passed over in one search each.
        found = [(term, finder) for term, finder in ((term, _finder(term)) for term in terms(shaped["title"]))
                 if finder.search(self.said) and self.rare(term, finder)]
        for conv, seq, at, text in self.lines if found else ():
            word = next((term for term, finder in found if finder.search(text)), None)
            if word:
                yield f"chat:{conv}:{seq}", at, word

    def _like(self, shaped: dict, item: Item, own: str) -> Iterator[tuple]:
        # The ranking reads a like for one word of a subject ("咖啡") as the whole subject (recommend.carries):
        # right to rank by, but no reason to tell under a find on something else of that subject.
        text = " ".join((shaped["title"], shaped["text"])).casefold()
        names = {own, *(name.casefold() for name in subjects.SUBJECTS[own][1])} if own else set()
        for row in self.likes:
            topic = str(row["topic"])
            if topic.casefold() in names or _finder(topic).search(text):
                yield f"like:{row['at']}", row["at"], topic

    def _memory(self, shaped: dict, item: Item, own: str) -> Iterator[tuple]:
        for fact in self.remembered if own else ():
            if own in subjects.mentioned(fact["text"]):
                yield f"fact:{fact['id']}", fact["at"], subjects.name(own, self.lang)

    def _took(self, shaped: dict, item: Item, own: str) -> Iterator[tuple]:
        for at, ident, title in self.taken.get(own, ()):
            if ident != item.id:
                yield f"item:{ident}", at, _clip(title)

    def _read(self, shaped: dict, item: Item, own: str) -> Iterator[tuple]:
        for at, ident, title in self.pages.get(own, ()):
            if ident != item.id:
                yield f"item:{ident}", at, _clip(title)

    def _of(self, kind: str, shaped: dict, item: Item) -> Iterator[tuple]:
        return getattr(self, "_" + kind)(shaped, item, recommend.own_subject(item, shaped))

    def fact(self, shaped: dict, item: Item) -> dict | None:
        """The first fact about the person that bears this find out, as the store keeps it; None for none."""
        for kind in ORDER:
            first = next(self._of(kind, shaped, item), None)
            if first:
                return {"k": kind, "ref": first[0], "at": first[1]}
        return None

    def anchor(self, fact: dict, shaped: dict, item: Item) -> str | None:
        """The word a kept fact rests on as it stands now; None when it no longer holds."""
        return next((word for ref, _, word in self._of(fact["k"], shaped, item) if ref == fact["ref"]), None)


def _load(runtime: Path) -> dict:
    try:
        saved = json.loads((Path(runtime) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {"looked": saved.get("looked", 0.0), "items": saved.get("items", []), "dropped": saved.get("dropped", {})}


def _save(runtime: Path, saved: dict) -> None:
    atomic_write_text(Path(runtime) / FILE, json.dumps(saved, ensure_ascii=False))


def _waiting(saved: dict, record: Record) -> list[dict]:
    """The kept finds that still hold, oldest kept first, each with its find and the word its fact rests on;
    `saved` loses the rest, and a find whose fact is gone is not kept again."""
    from .panels import feed
    since = record.now - life.TELL_DAYS * 86400
    saved["dropped"] = {ident: at for ident, at in saved["dropped"].items() if at >= since}
    rows = []
    for entry in saved["items"]:
        item = record.library.get(entry["id"])
        shaped = feed.shape(item, {}) if item else None
        if (shaped is None or item.state == DISMISSED or item.told or entry["kept_at"] < since
                or record.touched(item.id)):
            continue
        word = record.anchor(entry["fact"], shaped, item)
        if word is None:
            saved["dropped"][item.id] = record.now
            continue
        rows.append({**entry, "anchor": word, "item": item, "shaped": shaped})
    saved["items"] = [{key: row[key] for key in ("id", "kept_at", "fact")} for row in rows]
    return rows


def keep(runtime: Path, now: float, lang: str, here: frozenset[str] = frozenset()) -> int:
    """One round: what no longer holds leaves, and the ranking's best unseen finds a fact bears out are kept
    until KEEP_MAX wait, none from the source or on a topic of another kept one, none of those in `here`
    (the main chat already shows them). How many were kept."""
    from .panels import feed
    record = Record(runtime, now, lang)
    with _lock:
        saved = _load(runtime)
        rows = _waiting(saved, record)
        veins = feed.Veins(record.topics)
        held = [veins.of(row["shaped"], row["item"]) for row in rows]
        known = {row["id"] for row in rows} | set(saved["dropped"])
        kept = 0
        for shaped, item in recommend.pool(record.library, record.events, now, record.topics, set(here)):
            if len(held) >= KEEP_MAX:
                break
            vein = veins.of(shaped, item)
            if item.id in known or any(veins.same(vein, other) for other in held):
                continue
            fact = record.fact(shaped, item)
            if fact:
                saved["items"].append({"id": item.id, "kept_at": now, "fact": fact})
                held.append(vein)
                kept += 1
        _save(runtime, saved)
    return kept


def waiting(runtime: Path, now: float, lang: str, record: Record | None = None) -> tuple[list[dict], int]:
    """(the kept finds still to be looked at, oldest kept first, each {"id", "kept_at", "fact", "anchor",
    "item", "shaped"}; how many of them were kept since the person last looked). `record`: the caller's own
    of this moment, when it reads more from it."""
    with _lock:
        saved = _load(runtime)
        if not saved["items"]:
            return [], 0
        was = json.dumps(saved)
        rows = _waiting(saved, record or Record(runtime, now, lang))
        if json.dumps(saved) != was:
            _save(runtime, saved)
    return rows, sum(1 for row in rows if row["kept_at"] > saved["looked"])


def looked(runtime: Path, now: float) -> None:
    """The person opened the list: what is kept after this counts as new."""
    with _lock:
        _save(runtime, {**_load(runtime), "looked": now})


def fact_of(runtime: Path, ident: str) -> dict | None:
    """The fact a find waits on, as the store keeps it; None for one that is not kept."""
    return next((entry["fact"] for entry in _load(runtime)["items"] if entry["id"] == ident), None)
