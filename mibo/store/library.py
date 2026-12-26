"""The finds the character has read or been brought, kept on this computer: one row each in the database's
`library` table, its cover (made small) in `<runtime>/library/pictures/`."""
from __future__ import annotations

import functools
import hashlib
import json
import math
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from dateutil.parser import isoparse

from mibo.store import db

KINDS = ("video", "article", "post", "page")
# What became of an item: the owner's doing, never the character's.
NEW, KEPT, DISMISSED = "", "kept", "dismissed"
CHAT = "chat"
TEXT_MAX = 20_000
EXCERPT_MAX = 400
PICTURE_MAX_BYTES = 200_000
ITEMS_MAX = 2000
# A thing the person opened, liked, played or read this recently is kept past the limit while older ones can go.
REACTED_DAYS = 45
# A source's find nobody kept or opened retires this long after it came: the feed would not bring it now.
STALE_DAYS = 30
# What the feed counts as the person taking a thing up; a showing or a skip is not.
ENGAGED = ("open", "like", "play", "read")
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


@functools.lru_cache(maxsize=2 * ITEMS_MAX)
def _moment(date: str) -> datetime | None:
    """The moment a source's date names (ISO 8601, or RFC 822 as in RSS), in UTC, which it is read in where it names no
    zone; None for anything else, a month or a year alone too."""
    if len(date) < 8:
        return None
    for read in (isoparse, parsedate_to_datetime):
        try:
            named = read(date)
            return (named if named.tzinfo else named.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            pass
    return None


@dataclass
class Item:
    """One thing read or watched. `embed` is the site's own player address,
    set only when the page offered one and its host is allowed; `why` is the
    character's sentence; `fits` says it kept this for its owner."""
    url: str
    site: str = ""
    kind: str = "page"
    title: str = ""
    author: str = ""
    published: str = ""
    length: int | None = None        # seconds, for a video
    description: str = ""
    text: str = ""
    embed: str = ""
    picture: str = ""                   # file name under pictures/, or ""
    seen_at: int = 0
    why: str = ""
    fits: bool = False
    told: bool = False
    state: str = NEW
    id: str = ""
    source: str = ""                    # the public source that brought it
    # The character's own judgement: love 0-3 (-1 before it was asked), a few short English tags,
    # and whether it was asked at all, so "not asked" and "asked, said no" differ.
    love: int = -1
    tags: list = field(default_factory=list)
    judged: bool = False
    # What it is about, as the model filed it (feed/labels.py): subject keys of feed/subjects.py, the main one first, and
    # whether it was filed at all, so "not filed yet" and "filed under none" differ.
    subjects: list = field(default_factory=list)
    labelled: bool = False
    # CHAT when the character read it during a chat;
    # "" for a source's find.
    via: str = ""

    def came_out(self) -> float | None:
        """When it was published, as its source says; None where that says no time, or one more than a day after it was
        found (when a film is to be shown). Less than that is the moment it was found: many feeds give their own local
        time as GMT."""
        named = _moment(self.published)
        at = named.timestamp() if named else math.inf
        return min(at, self.seen_at) if at <= self.seen_at + 86400 else None

    def age(self, now: float) -> float:
        """Seconds since it was published, or since it was found where its source says no time."""
        out = self.came_out()
        return max(0.0, now - (self.seen_at if out is None else out))

    def dated(self) -> str:
        """`came_out` for a page: the day alone where the source names no hour, "" where it says no time."""
        out = self.came_out()
        if out is None:
            return ""
        if len(self.published) <= 10:
            return _moment(self.published).date().isoformat()
        # Not by fromtimestamp: Windows refuses it a time before 1970, as an old song's or film's is.
        return (_EPOCH + timedelta(seconds=out)).isoformat(timespec="seconds")

    def card(self) -> dict:
        """What the page draws: public facts, no file paths."""
        excerpt = " ".join((self.description or self.text).split())[:EXCERPT_MAX]
        return {"kind": self.kind, "title": self.title, "site": self.site, "author": self.author,
                "length": self.length, "picture": f"/api/library/picture/{self.id}" if self.picture else "",
                "embed": self.embed, "url": self.url, "excerpt": excerpt, "readable": bool(self.text.strip())}


def item_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def row(item: Item) -> tuple:
    """The library row of `item`: the columns a query picks rows by, and the whole thing."""
    return item.id, item.seen_at, item.state, item.via, item.source, json.dumps(asdict(item), ensure_ascii=False)


_FIELDS = {f.name for f in fields(Item)}


def _known(saved: dict) -> Item:
    # Rows an older version wrote may hold fields Item no longer has.
    return Item(**{k: v for k, v in saved.items() if k in _FIELDS})


def _item(saved: str) -> Item:
    return _known(json.loads(saved))


# Library writes in this process, per database: what `version` counts.
_writes: dict[Path, int] = {}


class Library:
    def __init__(self, runtime: Path):
        self.root = Path(runtime) / "library"
        self.pictures = self.root / "pictures"
        self.db = db.at(runtime)

    # -- items

    def add(self, item: Item) -> Item:
        """Keep `item`; one already there for the same address is replaced, with the owner's choice kept."""
        item.id = item.id or item_id(item.url)
        item.kind = item.kind if item.kind in KINDS else "page"
        item.text = item.text[:TEXT_MAX]
        item.seen_at = item.seen_at or int(time.time())
        with self.db.write() as conn:
            before = self.get(item.id)
            if before is not None:
                item.state, item.told = before.state, before.told or item.told
                if not item.judged:
                    item.judged, item.love, item.tags = before.judged, before.love, before.tags
                if not item.labelled:
                    item.labelled, item.subjects = before.labelled, before.subjects
            conn.execute("INSERT OR REPLACE INTO library VALUES (?,?,?,?,?,?)", row(item))
            self._wrote()
        return item

    def get(self, ident: str) -> Item | None:
        found = self.db.read("SELECT item FROM library WHERE id = ?", (str(ident),))
        return _item(found[0][0]) if found else None

    def items(self, *, newest_first: bool = True, since: float = 0) -> list[Item]:
        """Every thing, or those found at `since` or later."""
        order = "DESC" if newest_first else "ASC"
        found = self.db.read(f"SELECT item FROM library WHERE seen_at >= ? ORDER BY seen_at {order}, id {order}", (since,))
        # Every thing in one parse: far quicker than one parse a row.
        return [_known(saved) for saved in json.loads("[" + ",".join(saved for saved, in found) + "]")]

    def states(self) -> dict[str, tuple[str, int]]:
        """{id: (state, seen_at)} of every thing, without reading the things themselves."""
        found = self.db.read("SELECT id, state, seen_at FROM library")
        return {ident: (state, seen_at) for ident, state, seen_at in found}

    def sources(self) -> dict[str, str]:
        """{id: the source that brought it} of every thing."""
        return dict(self.db.read("SELECT id, source FROM library"))

    def version(self) -> tuple[int, int]:
        """Changes when the library does, in this process or another: for a reader that keeps the things it read."""
        return _writes.get(self.db.path, 0), self.db.version()[1]

    def _wrote(self) -> None:
        _writes[self.db.path] = _writes.get(self.db.path, 0) + 1

    def change(self, ident: str, **values) -> Item | None:
        # Read and written in one transaction, so two changes to one thing at once both stay.
        with self.db.write() as conn:
            item = self.get(ident)
            if item is None:
                return None
            for name, value in values.items():
                if name in ("state", "told", "why", "fits", "love", "tags", "judged", "picture", "subjects", "labelled"):
                    setattr(item, name, value)
            conn.execute("INSERT OR REPLACE INTO library VALUES (?,?,?,?,?,?)", row(item))
            self._wrote()
        return item

    def _gone(self, ids: list[str]) -> None:
        """The things `ids` out of the library, with their pictures."""
        with self.db.write() as conn:
            for n in range(0, len(ids), 500):
                part = ids[n:n + 500]
                marks = ",".join("?" * len(part))
                for saved, in conn.execute(f"SELECT item FROM library WHERE id IN ({marks})", part).fetchall():
                    picture = _item(saved).picture
                    if picture:
                        (self.pictures / picture).unlink(missing_ok=True)
                conn.execute(f"DELETE FROM library WHERE id IN ({marks})", part)
            self._wrote()

    def compact(self) -> None:
        """Retire the stale (a source's find older than STALE_DAYS that nobody kept or took up). Past
        the limit the dismissed go first, then the oldest shown and never taken up, then the oldest not taken up
        in REACTED_DAYS, then the oldest of the rest; a kept one never goes."""
        with self.db.write() as conn:
            since = time.time() - REACTED_DAYS * 86400
            marks = ",".join("?" * len(ENGAGED))
            taken = {i for i, in conn.execute(f"SELECT DISTINCT id FROM feed_events WHERE at >= ? AND action IN ({marks})",
                                              (since, *ENGAGED))}
            shown = {i for i, in conn.execute("SELECT DISTINCT id FROM feed_events")}
            rows = conn.execute("SELECT id, seen_at, state, via FROM library ORDER BY seen_at, id").fetchall()
            old = time.time() - STALE_DAYS * 86400
            # What was read in a chat stays.
            stale = [i for i, at, state, via in rows if at < old and state != KEPT and i not in taken and not via]
            retired = set(stale)
            left = [r for r in rows if r[0] not in retired]
            # In the order the limit takes them: each thing by the first rule it falls under, oldest first.
            order = sorted((0 if state == DISMISSED else 1 if i in shown and i not in taken else 2 if i not in taken
                            else 3, n, i) for n, (i, at, state, via) in enumerate(left) if state != KEPT)
            over = [i for _, _, i in order[:max(0, len(left) - ITEMS_MAX)]]
            self._gone(stale + over)

    def drop(self, gone) -> list[str]:
        """Every item `gone(item)` is true of out of the library at once, with its picture, and no byte of them left
        in the database: their ids."""
        with self.db.write():
            dropped = [r.id for r in self.items(newest_first=False) if gone(r)]
            self._gone(dropped)
        if dropped:
            self.db.scrubbed()
        return dropped

    # -- pictures

    def save_picture(self, ident: str, data: bytes, suffix: str = ".jpg") -> str:
        """Keep a cover that is already small; "" when it is too large or empty."""
        if not data or len(data) > PICTURE_MAX_BYTES or suffix not in (".jpg", ".png", ".webp"):
            return ""
        self.pictures.mkdir(parents=True, exist_ok=True)
        name = f"{ident}{suffix}"
        (self.pictures / name).write_bytes(data)
        return name

    def picture_path(self, ident: str) -> Path | None:
        item = self.get(ident)
        if item is None or not item.picture:
            return None
        path = (self.pictures / item.picture).resolve()
        return path if path.is_file() and path.parent == self.pictures.resolve() else None
