"""Every source (the area modules' `SOURCES` and the person's own feeds), and the rounds that read them into the
library: every own feed and `weights.ROUND` drawn public sources, keeping what is new. Each round re-infers the
situation and reads through a recording transport, so an unreachable source stops taking a place."""
from __future__ import annotations

import asyncio
import functools
import importlib
import json
import logging
import random
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote, urljoin

import httpx

from mibo.feed import foryou, labels, profile, subjects, taste
from mibo.feed import reactions as feed_panel
from mibo.feed.sources import base, judge, weights
from mibo.feed.sources.base import Source
from mibo.store import db, situation
from mibo.store.appfiles import app_settings, save_app_settings
from mibo.store.library import Library, item_id
from mibo.store.situation import host_of
from mibo.system import activity, quiet
from mibo.system.waits import woken
from mibo.web import feeds, fetch, platforms
from mibo.web.feeds import Find
from mibo.web.pagefacts import PICTURE_FETCH_MAX, public_address, small_picture

logger = logging.getLogger("agent.sources")

# The modules that list sources.
AREAS = ("tech", "china", "world", "culture", "regional", "video", "social")
# Sources fetched at the same time in one round.
AT_ONCE = 6
# A round soon after the app starts, then this often.
FIRST_ROUND_S = 20
ROUND_EVERY_S = 30 * 60
# [own choice] While nobody has used the computer since the last round, one this often: what comes in is for later.
AWAY_EVERY_S = 6 * 3600
# In the app's settings, beside the switch that keeps finds (foryou.SWITCH): when the person last asked for a find,
# written again no sooner than NOTED_S. The clock's rounds go on for them this long after it [own choice].
ASKED = "find_asked"
ASKED_S = 3 * 86400
NOTED_S = 3600
# [own choice] What was read longer ago than this is read again before a find they ask for is chosen, and they wait
# for it at most WAIT_S; asked again within TRIED_S of a reading, they do not.
FRESH_S = 86400
WAIT_S = 20
TRIED_S = 60
COVER_HOPS = 4
# A page is read this far for the picture it declares: the head holds it.
HEAD_READ_MAX = 300_000
# The pause between two pages of one site read for their pictures.
PAGE_PAUSE_S = 0.4
# A thing about to be shown waits this long for its page's picture.
SHOWN_COVER_S = 6
# One the person asked for and is waiting on gets this long: most pages answer within it.
ASKED_COVER_S = 1.5
ERROR_MAX = 160

_broken: set[str] = set()


# ----------------------------------------------------------------- the catalogue --

def _module(name: str):
    """One sibling module, or None: one that is missing or broken never takes the others down."""
    try:
        return importlib.import_module(f"{__package__}.{name}")
    except Exception as exc:
        # The catalogue is read on every view: one line per module, not per view.
        if name not in _broken:
            _broken.add(name)
            logger.warning("sources: %s could not be loaded (%s: %s); the others go on",
                           name, type(exc).__name__, exc)
        return None


def custom():
    return _module("custom")


def all_sources(own_entries: list[dict]) -> dict[str, Source]:
    """Every source by key: the area modules' first, each with its platform (`platforms.PREFIXES` for one that
    names none), then one per saved own entry."""
    found: dict[str, Source] = {}
    for name in AREAS:
        module = _module(name)
        for source in getattr(module, "SOURCES", ()):
            if source.key not in found:
                found[source.key] = source if source.platform else replace(
                    source, platform=platforms.of_source(source.key))
    own = custom() if own_entries else None
    if own is not None:
        try:
            for entry in own_entries:
                source = own.source_for(entry)
                found[source.key] = source
        except Exception as exc:
            logger.warning("sources: the person's own feeds could not be listed (%s: %s)", type(exc).__name__, exc)
    return found


@functools.cache
def _filed() -> dict:
    """What each catalogue source brings, by its key: subject keys of feed/subjects.py, the main one first, filed once by
    a model from the source's name and line about itself (tools/source_subjects.py), as a feed directory files its
    feeds."""
    return json.loads(Path(__file__).with_name("subjects.json").read_text(encoding="utf-8"))


def brings(runtime: Path, sources: dict[str, Source]) -> dict[str, tuple]:
    """What each of `sources` brings, by key: a catalogue source's as the catalogue files it, a feed of the
    person's own the subject its labelled finds are most often filed under first (feed/labels.py); () for none yet."""
    found = {key: tuple(_filed().get(key, ())) for key, source in sources.items() if source.group != "own"}
    own = [key for key, source in sources.items() if source.group == "own"]
    firsts: dict[str, Counter] = {key: Counter() for key in own}
    if own:
        for key, first in db.at(runtime).read(
                "SELECT source, json_extract(item, '$.subjects[0]') FROM library WHERE source IN "
                f"({','.join('?' * len(own))}) AND json_extract(item, '$.subjects[0]') IS NOT NULL", tuple(own)):
            firsts[key][first] += 1
    return {**found, **{key: tuple(k for k, _ in counts.most_common(1)) for key, counts in firsts.items()}}


# ----------------------------------------------------------- what is kept on disk --

def _choice(read) -> dict:
    return {"own": [json.loads(entry) for entry, in read("SELECT entry FROM own_feeds ORDER BY n")],
            "last": {key: {"at": at, "count": count, "error": error}
                     for key, at, count, error in read("SELECT key, at, count, error FROM source_reads")}}


def load_choice(runtime: Path) -> dict:
    """The person's own feeds, and how each source's last read went."""
    return _choice(db.at(runtime).read)


def change_choice(runtime: Path, change: Callable[[dict], None]) -> dict:
    """Read, change and write both as one transaction; what was written."""
    with db.at(runtime).write() as conn:
        choice = _choice(lambda sql: conn.execute(sql).fetchall())
        change(choice)
        conn.execute("DELETE FROM own_feeds")
        conn.executemany("INSERT INTO own_feeds VALUES (?,?,?)",
                         [(entry["key"], n, json.dumps(entry, ensure_ascii=False)) for n, entry in enumerate(choice["own"])])
        conn.execute("DELETE FROM source_reads")
        conn.executemany("INSERT INTO source_reads VALUES (?,?,?,?)",
                         [(key, row["at"], row["count"], row["error"]) for key, row in choice["last"].items()])
        return choice


def weighed(runtime: Path, lang: str, sources: dict[str, Source], rng: random.Random | None = None) -> list[dict]:
    """Every public source with its weight for this person, highest first (see `weights.weigh`):
    the languages they read (the character's own first, the others less), the defaults of the character's
    language, the platforms the person chose, the situation's supply term, and the taste model's sampled
    coefficient for each source while the model is on."""
    runtime = Path(runtime)
    chosen = set(feed_panel.load_platforms(runtime))
    public = [s for s in sources.values() if s.group != "own"]
    origin = None
    if taste.enabled(runtime):
        sampler = taste.Sampler(taste.load(runtime), taste.Priors(runtime), (rng or random.Random()).getrandbits(32))
        origin = lambda key: sampler.theta("origin:src:" + key)  # noqa: E731
    own = situation.primary(lang)
    defaults = {code for code in situation.default_langs(runtime, lang) if situation.primary(code) == own}
    return weights.weigh(public, weights.load(runtime), situation.readable(runtime) | situation.expand({lang}),
                         own=situation.expand({lang}), unreadable=situation.unreadable(runtime), defaults=defaults,
                         supply=situation.supplier(runtime), origin=origin,
                         retry_s=situation.retry_s(runtime),
                         topical=pulls(runtime, public, time.time()), platforms=chosen,
                         here=situation.value(runtime, "region"))


# How far back what a source brought tells what it is about, and the fresh unseen things on an interest
# that count as enough of it for now.
YIELD_DAYS = 14
ENOUGH = 10
#: What counts as the library's supply of an interest: unseen things on it that came in this lately.
SUPPLY_DAYS = 2


def interests(runtime: Path) -> list[str]:
    """What the person is interested in, as they put it: the topics they named,
    then those they said they like in the chat and the profile's search words; none they said they do not want."""
    ticked = feed_panel.load_topics(runtime)
    return [t for t in dict.fromkeys(ticked + profile.search_topics(runtime)) if not profile.unwanted(runtime, t)]


def supply(runtime: Path, topics: list[str], now: float, unread: frozenset = frozenset()) -> dict[str, int]:
    """For each topic, how many things on it came into the library in the last SUPPLY_DAYS and were not shown
    yet: what the ranking can still bring of it. Things from the sources in `unread` (in a language the
    person does not read) do not count."""
    shown = feed_panel._marks(feed_panel.events(runtime))[0]
    said = profile.said_subjects(runtime)
    held = dict.fromkeys(topics, 0)
    for item in Library(runtime).items(since=now - SUPPLY_DAYS * 86400):
        if item.id not in shown and item.source not in unread:
            for topic in feed_panel.topics_on(topics, item, said):
                held[topic] += 1
    return held


def pulls(runtime: Path, sources: list[Source], now: float) -> dict[str, float] | None:
    """Per source key, its pull toward the person's interests (`interests`): over the interests, the
    largest of how short the library is of it (1 with nothing fresh, unseen and readable on it, 1/2 with ENOUGH) times
    the share of its finds of YIELD_DAYS the model filed that are on it (feed/labels.py). The share starts from what the
    catalogue says the source brings (one thing on the interest when that is on it, a tenth when not) and moves
    with what it brings. None when the person named no interest."""
    topics = interests(runtime)
    if not topics:
        return None
    reads = situation.readable(runtime)
    held = supply(runtime, topics, now, frozenset(s.key for s in sources if s.lang and s.lang not in reads))
    need = {t: 1 / (1 + held[t] / ENOUGH) for t in topics}
    said = profile.said_subjects(runtime)
    brought: dict[str, list] = {}
    for item in Library(runtime).items(since=now - YIELD_DAYS * 86400):
        if item.source and item.labelled:
            row = brought.setdefault(item.source, [0, dict.fromkeys(topics, 0)])
            row[0] += 1
            for topic in feed_panel.topics_on(topics, item, said):
                row[1][topic] += 1
    filed = brings(runtime, {source.key: source for source in sources})
    out = {}
    for source in sources:
        count, hits = brought.get(source.key, (0, {}))
        about = f"{source.name} {source.about}"
        out[source.key] = max(need[t] * (hits.get(t, 0) + (1.0 if subjects.bears(t, set(filed[source.key]), about, said)
                                                            else 0.1)) / (count + 2) for t in topics)
    return out


# --------------------------------------------------------------------- one round --

def short(exc: BaseException) -> str:
    if isinstance(exc, asyncio.TimeoutError | httpx.TimeoutException):
        return "timeout"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"http {exc.response.status_code}"
    words = " ".join(str(exc).split())
    return f"{type(exc).__name__}: {words}"[:ERROR_MAX] if words else type(exc).__name__


async def _fetch(http: httpx.AsyncClient, source: Source, gate: asyncio.Semaphore) -> tuple[list[Find], str, str]:
    """What a source brought, its error, and how the read went for `weights.read`: blocked when the
    transport could not reach it (its error, or every request it made failed so), else failed or ok."""
    async with gate:
        counts = situation.tally()
        try:
            finds = await asyncio.wait_for(source.fetch(http), base.TIMEOUT_S)
        except Exception as exc:
            logger.info("sources: %s did not answer (%s)", source.key, short(exc))
            blocked = isinstance(exc, situation.COUNTED) or (counts["fail"] and not counts["ok"])
            return [], short(exc), weights.BLOCKED if blocked else weights.FAILED_READ
    finds = list(finds)[:base.PER_SOURCE]
    # A source that reads several feeds and keeps what answered says nothing when none did.
    return finds, "", weights.BLOCKED if not finds and counts["fail"] and not counts["ok"] else weights.OK


async def _cover(http: httpx.AsyncClient, address: str, referer: str) -> bytes:
    """The cover made small, or b"": only https to public addresses, every redirect checked again."""
    for _ in range(COVER_HOPS):
        # An http picture, or a redirect to one, is asked for over https, as a browser upgrades it.
        address = feeds.secure(address)
        if not address.startswith("https://") or not await public_address(address):
            return b""
        # A header takes ASCII only: an address with Chinese in its path goes percent-encoded.
        coming_from = {"Referer": quote(referer, safe=":/?#[]@!$&'()*+,;=%~")}
        async with http.stream("GET", address, headers=coming_from, follow_redirects=False) as answer:
            if answer.is_redirect:
                address = urljoin(address, answer.headers.get("location", ""))
                continue
            if answer.status_code != 200 or int(answer.headers.get("content-length") or 0) > PICTURE_FETCH_MAX:
                return b""
            data = bytearray()
            async for chunk in answer.aiter_bytes():
                data.extend(chunk)
                if len(data) > PICTURE_FETCH_MAX:
                    return b""
        return await asyncio.to_thread(small_picture, bytes(data))
    return b""


async def _page_picture(http: httpx.AsyncClient, address: str) -> str:
    """The picture a page declares for itself (og:image and its kin), or "": what a link preview shows, for a
    find whose source gave none. Only https to public addresses, every redirect checked again."""
    for _ in range(COVER_HOPS):
        address = feeds.secure(address)
        if not address.startswith("https://") or not await public_address(address):
            return ""
        async with http.stream("GET", address, follow_redirects=False) as answer:
            if answer.is_redirect:
                address = urljoin(address, answer.headers.get("location", ""))
                continue
            if answer.status_code != 200 or "html" not in answer.headers.get("content-type", ""):
                return ""
            data = bytearray()
            async for chunk in answer.aiter_bytes():
                data.extend(chunk)
                if len(data) >= HEAD_READ_MAX:
                    break
            types = answer.headers.get("content-type", "")
        return fetch.head(fetch.decoded(bytes(data), types), address)[0]["picture"]
    return ""


async def _own_picture(http: httpx.AsyncClient, found: Find, gate: asyncio.Semaphore,
                       hosts: dict[str, asyncio.Lock]) -> str:
    # One site's pages are asked for one at a time with a pause between: a dozen at once is a flood to it.
    async with hosts.setdefault(host_of(found.item.url), asyncio.Lock()), gate:
        try:
            return await asyncio.wait_for(_page_picture(http, found.item.url), base.TIMEOUT_S)
        except Exception:
            return ""
        finally:
            await asyncio.sleep(PAGE_PAUSE_S)


async def _fill(http: httpx.AsyncClient, library: Library, lacking: list[Find], gate: asyncio.Semaphore) -> int:
    """The pages' own pictures for kept finds that have none; how many got one."""
    hosts: dict[str, asyncio.Lock] = {}
    declared = await asyncio.gather(*(_own_picture(http, f, gate, hosts) for f in lacking))
    # One address declared by two pages is the site's emblem, not a cover of either.
    emblems = {address for address, count in Counter(declared).items() if count > 1}
    for found, address in zip(lacking, declared):
        found.picture = "" if address in emblems else address
    covers = await asyncio.gather(*(_covered(http, f, gate) for f in lacking))
    return await asyncio.to_thread(_attach, library, lacking, covers)


def _attach(library: Library, finds: list[Find], covers: list[bytes]) -> int:
    """The covers kept with finds already in the library; how many there were."""
    for found, cover in zip(finds, covers):
        if cover:
            library.change(found.item.id, picture=library.save_picture(found.item.id, cover))
    return sum(1 for cover in covers if cover)


async def cover_kept(runtime: Path, kept: list[Find]) -> int:
    """The covers that finds already in the library name (a signed-in feed's rows), fetched as a visitor and kept
    with them; how many there were."""
    gate = asyncio.Semaphore(AT_ONCE)
    async with base.client(**situation.client_options(runtime)) as http:
        covers = await asyncio.gather(*(_covered(http, f, gate) for f in kept))
    return await asyncio.to_thread(_attach, Library(runtime), kept, covers)


async def cover_shown(runtime: Path, item, within: float = SHOWN_COVER_S) -> str:
    """Its page's own picture kept for a library thing that has none, as it is about to be shown, waited for
    `within` seconds; the picture's file name, or ""."""
    library = Library(runtime)
    others = await asyncio.to_thread(library.items) if item.source else []
    other = next((i for i in others if i.source == item.source and i.id != item.id), None)

    async def fetch_cover(http: httpx.AsyncClient) -> bytes:
        # Another page of the same source is read beside this one: what it declares too is the site's emblem,
        # not this thing's cover.
        theirs = asyncio.ensure_future(_page_picture(http, other.url)) if other else None
        try:
            address = await _page_picture(http, item.url)
            if address and theirs and address == await theirs:
                return b""
            return await _cover(http, address, item.url)
        finally:
            if theirs:
                theirs.cancel()

    async with base.client(**situation.client_options(runtime)) as http:
        try:
            cover = await asyncio.wait_for(fetch_cover(http), within)
        except Exception:
            return ""
    if not cover:
        return ""
    kept = await asyncio.to_thread(lambda: library.change(item.id, picture=library.save_picture(item.id, cover)))
    return kept.picture if kept else ""


async def _covered(http: httpx.AsyncClient, found: Find, gate: asyncio.Semaphore) -> bytes:
    if not found.picture:
        return b""
    async with gate:
        try:
            return await asyncio.wait_for(_cover(http, found.picture, found.item.url), base.TIMEOUT_S)
        except Exception:
            # A cover is a nicety: whatever the network did, the find is kept without one.
            return b""


def _keep(library: Library, new: list[tuple[Find, bytes]]) -> None:
    for found, cover in new:
        item = found.item
        item.id = item_id(item.url)
        # What a source brings was not chosen by the character: the feed ranks it by taste.
        item.fits, item.why = False, ""
        if cover:
            item.picture = library.save_picture(item.id, cover)
        library.add(item)
    library.compact()


def plan(runtime: Path, lang: str, rng: random.Random) -> list[Source]:
    """This round's sources: every own feed, and the public ones `weights.pick` draws."""
    sources = all_sources(load_choice(runtime)["own"])
    own = [s for s in sources.values() if s.group == "own"]
    return own + [row["source"] for row in weights.pick(weighed(runtime, lang, sources, rng), rng)]


async def run_round(runtime: Path, lang: str, landed: Callable[[], None] = lambda: None) -> tuple[int, list[str]]:
    """Read this round's sources and keep what is new; how many new things were kept, and which sources were read.
    `landed` is called once the new things are kept, before their pages are asked for the pictures they lack."""
    runtime = Path(runtime)
    await situation.retry_down(runtime)
    await asyncio.to_thread(situation.infer, runtime, lang)
    before = await asyncio.to_thread(load_choice, runtime)
    picked = await asyncio.to_thread(plan, runtime, lang, random.Random())
    library = Library(runtime)
    known = {item.id for item in await asyncio.to_thread(library.items)}
    gate = asyncio.Semaphore(AT_ONCE)
    async with base.client(**situation.client_options(runtime, lang)) as http:
        answers = await asyncio.gather(*(_fetch(http, s, gate) for s in picked))
        new: list[Find] = []
        for source, (finds, _, _) in zip(picked, answers):
            for found in finds:
                ident = item_id(found.item.url)
                if ident not in known:
                    known.add(ident)
                    found.item.source = source.key
                    new.append(found)
        covers = await asyncio.gather(*(_covered(http, f, gate) for f in new))
        if new:
            # Kept first, so the feed has them while the picture-less ones' pages are asked for theirs.
            await asyncio.to_thread(_keep, library, list(zip(new, covers)))
            landed()
            lacking = [found for found, cover in zip(new, covers) if not cover]
            filled = await _fill(http, library, lacking, gate) if lacking else 0
            logger.info("sources: %d of %d new things had no picture; %d took their page's", len(lacking), len(new),
                        filled)
    now = int(time.time())

    def record(saved: dict) -> None:
        # A feed of their own the person removed while the round ran leaves no trace.
        removed = {e["key"] for e in before["own"]} - {e["key"] for e in saved["own"]}
        for source, (finds, error, _) in zip(picked, answers):
            if source.key not in removed:
                saved["last"][source.key] = {"at": now, "count": len(finds), "error": error}

    await asyncio.to_thread(change_choice, runtime, record)
    await asyncio.to_thread(weights.read, runtime, {s.key: outcome for s, (_, _, outcome) in zip(picked, answers)
                                                    if s.group != "own"}, now)
    logger.info("sources: a round of %d sources kept %d new things", len(picked), len(new))
    return len(new), [s.key for s in picked]


# ---------------------------------------------------------------------- the loop --

def _newest(last: dict) -> int:
    """When one of these reads was last made, 0 for never."""
    return max((row["at"] for row in last.values()), default=0)


def _served(runtime: Path) -> bool:
    """Whether the clock's round is of use: finds are kept for the person, a feed is their own, or they asked for a
    find lately; and they have used the computer since the last round, or that was AWAY_EVERY_S ago."""
    settings, choice, now = app_settings(runtime / "desktop"), load_choice(runtime), time.time()
    if not (settings.get(foryou.SWITCH) is True or choice["own"] or now - float(settings.get(ASKED) or 0) < ASKED_S):
        return False
    since = now - _newest(choice["last"])
    # A reading dated after now (the clock was set back) is none.
    return not 0 <= since < AWAY_EVERY_S or activity.idle() < since


def stale(runtime: Path) -> bool:
    """Whether what a find would be chosen from is missing, or was last read more than FRESH_S ago; not where a reading
    just now brought nothing, as with no network."""
    now, last = time.time(), load_choice(runtime)["last"]
    if 0 <= now - _newest(last) < TRIED_S:
        return False
    if not any(not item.via for item in Library(runtime).items()):
        return True
    read = _newest({key: row for key, row in last.items() if not row["error"]})
    return bool(last) and now - read > FRESH_S


def _note_asked(runtime: Path) -> None:
    now = time.time()
    if now - float(app_settings(runtime / "desktop").get(ASKED) or 0) >= NOTED_S:
        save_app_settings(runtime / "desktop", **{ASKED: int(now)})


# The rounds that go on in this process, by runtime folder: what a find the person asks for waits on.
_going: dict[Path, Rounds] = {}


async def fresh(runtime: Path) -> None:
    """Before a find the person asked for is chosen: that they asked is noted, and where there is nothing to choose from,
    or nothing read lately, the sources are read now, waited for until something is kept, at most WAIT_S."""
    rounds = _going.get(Path(runtime).resolve())
    if rounds is None:
        return
    await asyncio.to_thread(_note_asked, Path(runtime))
    if quiet.active() or not await asyncio.to_thread(stale, Path(runtime)):
        return
    rounds.landed.clear()
    rounds.ask()
    await woken(rounds.landed, WAIT_S)


class Rounds:
    """A round soon after start, then every ROUND_EVERY_S where it is of use (`_served`), and at once when asked; on a
    connection paid by use only when asked.
    `runtime` and `lang` are read again for each round, so a changed setting counts. `home` is the folder
    whose settings name the character's model, the runtime's parent unless given."""

    def __init__(self, runtime: Callable[[], Path], lang: Callable[[], str],
                 home: Callable[[], Path] | None = None):
        self.runtime, self.lang = runtime, lang
        self.home = home or (lambda: self.runtime().parent)
        self.running = False
        self._wake = asyncio.Event()
        # A round has kept something new, or ended.
        self.landed = asyncio.Event()
        self.last_count: int | None = None
        self.last_picked: list[str] = []
        # Called after a round that kept something new (the page shares it and tells the pet).
        self.found: Callable[[], None] = lambda: None

    def ask(self, *, even_if_running: bool = False) -> None:
        """A round now; while one runs, another right after it only when `even_if_running`."""
        if even_if_running or not self.running:
            self._wake.set()

    @property
    def busy(self) -> bool:
        """A round is running or about to: what the page shows as reading."""
        return self.running or self._wake.is_set()

    async def _wait(self, seconds: float) -> bool:
        """Waits for the clock or for ask(); whether it was ask()."""
        await woken(self._wake, seconds)
        asked = self._wake.is_set()
        self._wake.clear()
        return asked

    async def _spared(self) -> bool:
        """The clock's round is left out while it is of no use to the person (`_served`), and while the connection is
        paid by use, once a round was ever read."""
        runtime = self.runtime()
        try:
            # Inferred here, as with every round left out nothing else would notice the connection change back.
            await asyncio.to_thread(situation.infer, runtime, self.lang())
            return ((situation.value(runtime, "metered") and bool(load_choice(runtime)["last"]))
                    or not await asyncio.to_thread(_served, runtime))
        except Exception:
            logger.exception("sources: the connection could not be read")
            return False

    async def _judge(self) -> None:
        try:
            await judge.judge(self.runtime(), self.home())
        except Exception:
            # The person's model may be down or slow; what was kept waits for the next round's judgement.
            logger.exception("sources: the character's judgement failed")

    async def _label(self) -> None:
        try:
            await labels.label(self.runtime(), self.home())
        except Exception:
            # Unlabelled finds are ranked by what their source brings until the next round's call.
            logger.exception("sources: labelling what came in failed")

    async def loop(self) -> None:
        # The first start checks a few hosts, so the gate and the region exist before the first round.
        first = asyncio.create_task(situation.probe(self.runtime(), self.lang()))
        here = self.runtime().resolve()
        _going[here] = self
        try:
            asked = await self._wait(FIRST_ROUND_S)
            while True:
                await quiet.wait()
                if not asked and await self._spared():
                    asked = await self._wait(ROUND_EVERY_S)
                    continue
                self.running = True
                try:
                    self.last_count, self.last_picked = await run_round(self.runtime(), self.lang(),
                                                                            self.landed.set)
                except Exception:
                    logger.exception("sources: a round failed")
                finally:
                    self.running = False
                    self.landed.set()
                # What the round kept is filed under subjects, then judged by the character, when enough waits.
                await self._label()
                await self._judge()
                if self.last_count:
                    self.found()
                asked = await self._wait(ROUND_EVERY_S)
        finally:
            _going.pop(here, None)
            first.cancel()
