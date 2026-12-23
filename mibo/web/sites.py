"""What Mibo knows about each host: one card per registrable host in `<runtime>/sites.json`, over seeds.json, with
its hot lists, search address ({q} for the words), walls met with a back-off, dead addresses and robots.txt rules.
Cards hold addresses, shapes, directives and numbers, never words copied from a page. robots.txt is read with Protego
for AGENT's group before the one for every robot.
"""
from __future__ import annotations

import functools
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from protego import Protego

from mibo import __version__
from mibo.store import situation
from mibo.store.storage import atomic_write_text
from mibo.web import read as reading
from mibo.web.tabs import Tab, TabError

logger = logging.getLogger("mibo.web")

FILE = "sites.json"
# A page with this many rows still reads under a sign-in layer.
MIN_ROWS = 5
ROBOTS_S = 7 * 86400
# How long a wall keeps a path from being loaded again: checks 1, 3 then 7 days, never more.
DAY = 86400
BACK_OFF = {"verification": (DAY, 3 * DAY, 7 * DAY), "sign_in": (7 * DAY,), "sign_in_overlay": (DAY,),
            "error": (situation.RETRY_S,), "empty": (situation.RETRY_S,)}
EVIDENCE_MAX = 80
# Addresses found dead a card remembers, newest kept.
DEAD_MAX = 100
# How the visitor names itself: the robots.txt group it reads first, and the token on its user agent.
AGENT = "Mibo"
TOKEN = f"Mibo/{__version__} (+https://github.com/wangkant/mibo)"
USUAL_PATHS = ("/feed", "/rss", "/rss.xml", "/atom.xml", "/index.xml", "/feed.xml")
# The robots.txt lines kept on a card: its groups and rules, at most this many.
ROBOTS_LINES = 400
_ROBOTS_KEYS = ("user-agent", "allow", "disallow")
_lock = threading.Lock()
# An address segment that names one thing: a run of digits, or a long code with digits in it.
_ID = re.compile(r"\d{3,}|(?=[^/]*\d)[A-Za-z0-9_.~%-]{8,}")
_TEXT = "() => document.body ? document.body.innerText : ''"


# ---------------------------------------------------------------- the store

@functools.cache
def seeds() -> dict:
    """The hosts the app ships (seeds.json), read on first use."""
    return json.loads(Path(__file__).with_name("seeds.json").read_text(encoding="utf-8"))["hosts"]


def key_of(address: str) -> str:
    """The card's key: the registrable host of an address or host name."""
    return situation.site_of(address)


def _path(runtime: Path) -> Path:
    return Path(runtime) / FILE


def load(runtime: Path) -> dict:
    try:
        saved = json.loads(_path(runtime).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _change(runtime: Path, key: str, edit: Callable[[dict], None]) -> dict:
    """Read, change and write one card as one step; the card as written."""
    with _lock:
        cards = load(runtime)
        card = cards.setdefault(key, {})
        edit(card)
        Path(runtime).mkdir(parents=True, exist_ok=True)
        atomic_write_text(_path(runtime), json.dumps(cards, ensure_ascii=False, indent=1))
        return card


def seed(key: str) -> dict:
    return seeds().get(key) or {}


def _kind(address_: str) -> str:
    """A seeded address is read as a feed when it looks like one (a tag's RSS, a /feed path), else as a page."""
    path = urlsplit(address_).path
    return "feed" if "/feed" in path or path.endswith((".xml", ".rss", "/rss")) else "page"


def card(runtime: Path, address: str) -> dict:
    """The host's card: what was learned over its seed. `home`, `hot` [{url, how, kind}], `search`
    {template, how}, `walls` {mode: {where: {...}}}, `dead` {address: when}, `policy`."""
    key = key_of(address)
    sown = seed(key)
    stored = load(runtime).get(key) or {}
    host = urlsplit(address).hostname if "://" in address else address
    home = sown.get("home") or f"https://{host or key}/"
    hot = [{"url": u, "how": "seed", "kind": _kind(u)} for u in sown.get("hot") or []]
    search = {"template": sown["search"], "how": "seed", "kind": _kind(sown["search"])} if sown.get("search") else {}
    return {"key": key, "name": sown.get("name", ""), "lang": sown.get("lang", ""), "region": sown.get("region", ""),
            "home": stored.get("home") or home, "hot": stored.get("hot") or hot,
            "search": stored.get("search") or search, "walls": stored.get("walls") or {},
            "dead": stored.get("dead") or {}, "policy": stored.get("policy") or {}}


def forget(runtime: Path, address: str) -> None:
    """The card of the host goes; the next use starts from its seed again."""
    with _lock:
        cards = load(runtime)
        if cards.pop(key_of(address), None) is not None:
            atomic_write_text(_path(runtime), json.dumps(cards, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- shapes

def _is_id(segment: str) -> bool:
    return bool(_ID.fullmatch(segment))


def shapes(url: str) -> list[str]:
    """An address's path shapes from the most exact to the loosest: one-thing segments as {id}; then every
    other segment but the first as *; then all of them. A path with no {id} keeps its first query key."""
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    ids = [_is_id(s) for s in segments]
    query = ""
    if not any(ids) and parts.query:
        first = parse_qsl(parts.query, keep_blank_values=True)
        query = f"?{first[0][0]}" if first else ""
    exact = ["{id}" if i else s for s, i in zip(segments, ids)]
    loose = ["{id}" if i else (s if n == 0 else "*") for n, (s, i) in enumerate(zip(segments, ids))]
    loosest = ["{id}" if i else "*" for i in ids]
    return list(dict.fromkeys("/" + "/".join(p) + query for p in (exact, loose, loosest)))


def where(url: str) -> str:
    """Where a wall stands: the host name and the address's exact shape."""
    parts = urlsplit(url)
    return (parts.hostname or "") + shapes(url)[0]


# ---------------------------------------------------------------- walls and robots

def held(runtime: Path, url: str, mode: str, now: float | None = None) -> str:
    """"dead" for an address found dead, else the wall still in its back-off at this address for `mode`
    ("signed_out" or "pane"); "" for none."""
    now = time.time() if now is None else now
    found = card(runtime, url)
    if url in found["dead"]:
        return "dead"
    wall = (found["walls"].get(mode) or {}).get(where(url))
    if not wall:
        return ""
    steps = BACK_OFF.get(wall["kind"], (situation.RETRY_S,))
    return wall["kind"] if now - wall["last_at"] < steps[min(wall["count"], len(steps)) - 1] else ""


def saw(runtime: Path, page: reading.Page, mode: str, now: float | None = None, asked: str = "") -> None:
    """What reading a page showed, into its host's card: a dead page noted for that address alone, a wall
    noted with its back-off at the address's shape, a page read without one clears the wall noted there. A
    remembered wall or robots' no is not news. The wall is noted at the `asked` address (where a check or
    sign-in page sent it does not matter): that is what is held."""
    if page.evidence in ("remembered", "robots.txt"):
        return
    now = time.time() if now is None else now
    address_ = asked or page.url
    if page.wall == "dead":
        def bury(stored: dict) -> None:
            dead = stored.setdefault("dead", {})
            dead[address_] = int(now)
            for old in sorted(dead, key=dead.get)[:-DEAD_MAX]:
                del dead[old]
        _change(runtime, key_of(address_), bury)
        return
    spot = where(address_)
    # A sign-in layer over a page whose rows still read is noted, but the rows are kept.
    wall = page.wall if page.wall in BACK_OFF and not (page.wall == "sign_in_overlay" and len(page.rows) >= MIN_ROWS) \
        else ""
    known = (card(runtime, address_)["walls"].get(mode) or {}).get(spot)
    if not wall and not known:
        return

    def edit(stored: dict) -> None:
        walls = stored.setdefault("walls", {}).setdefault(mode, {})
        if not wall:
            walls.pop(spot, None)
            return
        was = walls.get(spot) or {"first_at": now, "count": 0}
        walls[spot] = {"kind": wall, "evidence": page.evidence[:EVIDENCE_MAX], "first_at": was["first_at"],
                       "last_at": now, "count": was["count"] + 1 if was.get("kind") == wall else 1}
    _change(runtime, key_of(address_), edit)
    if wall:
        logger.info("web: %s shows a %s wall (%s)", urlsplit(address_).hostname, wall, page.evidence[:40])


def past(runtime: Path, address: str) -> None:
    """The person got past the host's sign-in or check in the app's browser: what reads with their session met there no
    longer holds."""
    key = key_of(address)
    if ((load(runtime).get(key) or {}).get("walls") or {}).get("pane"):
        _change(runtime, key, lambda stored: stored["walls"].pop("pane"))


def robots_lines(text: str) -> list[str]:
    """A robots.txt's groups and rules as directive lines, comments and other fields left out."""
    lines = []
    for raw in text.splitlines():
        name, colon, value = raw.split("#", 1)[0].partition(":")
        if colon and name.strip().lower() in _ROBOTS_KEYS:
            lines.append(f"{name.strip()}: {value.strip()}")
    return lines[:ROBOTS_LINES]


def robots_says(text: str, url: str) -> bool:
    """Whether a robots.txt lets Mibo read `url`: its own group when it has one, else the one for all."""
    return Protego.parse(text).can_fetch(url, AGENT)


async def robots_allow(runtime: Path, tab: Tab, url: str, now: float | None = None) -> bool:
    """Whether robots.txt lets Mibo read `url`; read again once a week, in the tab. A site that cannot answer
    (5xx) keeps every robot out for now; one with no robots.txt keeps none out."""
    now = time.time() if now is None else now
    parts = urlsplit(url)
    host = parts.hostname or ""
    known = (card(runtime, url)["policy"].get("robots_txt") or {}).get(host)
    if not known or now - known["at"] >= ROBOTS_S:
        lines: list = []
        try:
            answer = await tab.goto(urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", "")))
            if answer.status >= 500:
                lines = ["User-agent: *", "Disallow: /"]
            elif 200 <= answer.status < 300 and "text/plain" in answer.kind:
                lines = robots_lines(str(await tab.evaluate(_TEXT) or ""))
        except TabError:
            return True
        known = {"at": now, "lines": lines}

        def edit(stored: dict) -> None:
            stored.setdefault("policy", {}).setdefault("robots_txt", {})[host] = known
        _change(runtime, key_of(url), edit)
    allowed = robots_says("\n".join(known["lines"]), url)
    if not allowed:
        logger.info("web: robots.txt keeps Mibo off %s", host)
    return allowed
