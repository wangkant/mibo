"""Web addresses given to the character in a conversation, and the ones it composed (crossing.py). Once steered by
outside material, a composed address opens only if given: in the person's typed messages, the app's own material (not
an echo of the model), or on a host the app knows; otherwise not in the full set, on the reviewer's pass in the lean
set. One carrying a credential the person did not type never opens, so a secret read cannot leave in an address. Kept
in runtime/desktop/given.json as truncated SHA-256 digests only; a temporary chat's in this process alone."""
from __future__ import annotations

import asyncio
import contextlib
import errno
import functools
import hashlib
import json
import re
import socket
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from mibo import guards
from mibo.model.turns import current_turn, run_of
from mibo.safety import acting, cardwait, crossing, review, standing
from mibo.safety.crossing import steered
from mibo.safety.opcarry import leaving
from mibo.safety.reviewfloor import CREDENTIAL, NOT_SECRET, SECRET_NAMES, SECRET_TEXT, _field_words, carries_secret
from mibo.store import storage
from mibo.store.appfiles import json_to_change
from mibo.store.situation import _suffixes, host_of, site_of
from mibo.text import i18n
from mibo.text.channels import private_chat
from mibo.text.textproc import strip_web_desc

FILE = "given.json"
MOST, MOST_CHATS = 2000, 32
# The tools whose results hand the model addresses it may open.
SOURCES = frozenset({"web_search", "read_page", "find_on_site", "bring_find"})
# The tools that open the address the model gives as `url`.
READS = frozenset({"read_page"})
# An address as the chat page finds one in a message (linkcard.js URL_RE): cut by `_cut`, its closing marks trimmed.
SCHEMED = re.compile(r"https?://\S+", re.I)
_CLOSING = ".,;:!?)]"
# A host with no scheme before it: dotted names ending in a public suffix, a port and a path after it.
BARE = re.compile(r"(?<![A-Za-z0-9_@./:%-])((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63})(?::\d{1,5})?"
                  r"(?:[/?]\S*)?", re.I)
_PATH_SAFE = "/:@!$&'()*+,;=~"
_QUERY_SAFE = _PATH_SAFE + "?"
# What the model is told when an address it composed is not opened: in the person's turn, and in a scheduled run.
NOT_OPENED = {
    "turn": ("Error: not opened: {url} is an address you wrote yourself, not one from their messages, a search result "
             "or a page you read, and this conversation has read outside material. Find the page with web_search and "
             "read a result. If you are sure of an address the search does not find, give it to them in your reply "
             "for them to open."),
    "run": ("Error: not opened: in a scheduled run nobody is watching, an address you wrote yourself, not taken "
            "from their request, a search result or a page you read, is not opened. Search for the page with "
            "web_search and read a result, or put it into propose_action for them to open."),
}
# What it is told of an address a page handed over that is not opened: one inside the person's own network, and one more
# of a page's own links once the turn read this computer.
INSIDE_NOT_OPENED = ("Error: not opened: {url} is an address inside their own network or on this computer, and their own "
                     "messages do not name it. If it is what they want, give it to them in your reply for them to open, "
                     "or ask them which address they mean.")
FOLLOWED_NOT_OPENED = ("Error: not opened: {url}. This turn read what is on this computer and opened {count} addresses "
                       "that this site's own pages listed. Answer from what you have read; if this page is needed, give "
                       "its address to them in your reply for them to open.")
# The addresses given by nothing but their own site's pages that one turn opens freely after it read this computer
# [own choice]: which of a long list are opened, and in what order, can itself spell out what was read.
FOLLOWS = 3
# What the model is told when its address carries a credential the person's own messages do not hold.
CREDENTIAL_NOT_OPENED = ("Error: not opened: the address carries what reads as a credential (a key, a password, a "
                         "code or a card number) that their own messages do not hold, and no address takes one out. "
                         "Open the page without it; if the page needs it, they enter it themselves.")


def _cut(address: str) -> str:
    """`address` up to where the chat page ends one: <>"' or a non-ASCII punctuation, separator or control
    (linkify-it's src_ZPCc, as in chattext.js and linkcard.js)."""
    for n, c in enumerate(address):
        if c in "<>\"'" or (ord(c) > 127 and unicodedata.category(c)[0] in "PZC"):
            return address[:n]
    return address


def _spans(pattern: re.Pattern, text: str) -> list[tuple[int, int]]:
    """Where `pattern` finds an address in `text`, each cut; the search goes on after the cut."""
    spans, at = [], 0
    while match := pattern.search(text, at):
        end = match.start() + len(_cut(match.group(0)))
        if pattern.fullmatch(text, match.start(), end):
            spans.append((match.start(), end))
        at = max(end, match.start() + 1)
    return spans


def found(text: str) -> list[str]:
    """The web addresses in `text`, with their scheme or without one, as written."""
    text = str(text or "")
    schemed = _spans(SCHEMED, text)
    out = [text[a:b].rstrip(_CLOSING) for a, b in schemed]
    rest, at = [], 0
    for a, b in schemed:
        rest += [text[at:a], " "]
        at = b
    rest = "".join(rest) + text[at:]
    rules = _suffixes()[0]
    out += [rest[a:b].rstrip(_CLOSING) for a, b in _spans(BARE, rest)
            if BARE.match(rest, a).group(1).rsplit(".", 1)[-1].lower() in rules]
    return [address for address in out if address]


def _number(host: str) -> str:
    """The host a browser reaches for `host`, when that is a number or this computer: percent-encoding and look-alike
    characters read, 127.1 and 2130706433 as the IPv4 address each is; any other host as it is."""
    from mibo.web.ingestion import internal_host  # noqa: PLC0415 up
    meant = unquote(host)
    with contextlib.suppress(UnicodeError):
        meant = meant.encode("idna").decode("ascii")
    meant = meant.lower().rstrip(".")
    if re.fullmatch(r"[0-9a-fx.]+", meant):
        with contextlib.suppress(OSError):
            return socket.inet_ntoa(socket.inet_aton(meant))
    return meant if meant and internal_host(meant) else host


def as_opened(address: str) -> str:
    """A web address as a browser takes it (the WHATWG URL standard's special schemes): before the query a backslash is a
    slash, and two slashes follow the scheme however many were written. Everything judges and opens this one, so
    "http://192.168.1.1\\@known.example" is never taken for known.example. Any other text as it is."""
    text = re.sub(r"[\t\r\n]", "", str(address or "")).strip()
    head = re.match(r"[^?#]*", text).group(0)
    scheme = re.match(r"(https?):[\\/]*", head, re.I)
    if not scheme:
        return text
    authority, slash, path = head[scheme.end():].replace("\\", "/").partition("/")
    user, at, place = authority.rpartition("@")
    host, colon, port = (place, "", "") if place.startswith("[") else place.partition(":")
    return f"{scheme.group(1).lower()}://{user}{at}{_number(host)}{colon}{port}{slash}{path}{text[len(head):]}"


def form(address: str) -> str:
    """An address's normal form: no scheme, no "www.", the host lower-cased, no fragment and no trailing slash, its
    percent-encoding written one way, its user, path and query otherwise as they are; "" for what is no web
    address."""
    text = as_opened(address)
    if not re.match(r"[a-z][a-z0-9+.-]*://", text, re.I):
        text = "//" + text
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return ""
    host = (parts.hostname or "").rstrip(".").removeprefix("www.")
    if (parts.scheme and parts.scheme.lower() not in ("http", "https")) or not host:
        return ""
    with contextlib.suppress(UnicodeError):
        host = host.encode("idna").decode("ascii")
    user = parts.netloc.rpartition("@")[0]
    path = quote(unquote(parts.path), safe=_PATH_SAFE)
    query = quote(unquote(parts.query), safe=_QUERY_SAFE)
    return (f"{quote(unquote(user), safe=':') + '@' if user else ''}{host}"
            f"{f':{port}' if port and port not in (80, 443) else ''}{path.removesuffix('/')}"
            f"{'?' + query if query else ''}")


def digest(shaped: str) -> str:
    """What is kept of a normal form or a host: the first 16 hex digits of its SHA-256."""
    return hashlib.sha256(shaped.encode("utf-8")).hexdigest()[:16]


def digests(addresses) -> list[str]:
    """The hashes `Given` keeps for `addresses`: of each one's normal form and of its host ("host " before it)."""
    out = []
    for address in addresses:
        shaped = form(address)
        if shaped:
            out += [digest(shaped), digest("host " + host_of(shaped))]
    return out


def carried(address: str) -> list[str]:
    """The addresses an address carries in its path or query, as a redirect or a proxy takes one: written with a
    scheme anywhere, as a query's value, or as a path segment with more path after it (Google's /amp/s/<host>/),
    percent-encoded or not; a file name ending the path is no host."""
    try:
        parts = urlsplit(str(address or "").strip())
    except ValueError:
        return []
    inside = unquote(unquote(f"{parts.path}?{parts.query}"))
    segments = unquote(unquote(parts.path)).split("/")[:-1]
    return found(re.sub(r"[=&]", " ", inside)) + found(" ".join(segments))


def credentials(url: str) -> list[str] | None:
    """The credentials an address carries, read per path segment and query pair, [] for none; None when one is no
    single part's value (a card number, a code in the next segment), so only the whole address counts."""
    text = unquote(str(url or ""))
    held, rest = [], []
    for part in re.split(r"([/?&#;])", text):
        name, pair, value = part.partition("=")
        words = _field_words(name)
        last = "apikey" if words[-2:] in (["api", "key"], ["private", "key"]) else (words or [""])[-1]
        matches = list(SECRET_TEXT.finditer(part))
        if matches:
            # Each value after its name ("password=...", "Bearer ..."), else the whole match (a key by its prefix);
            # what no match covers (a card after a PIN) is still checked with the rest.
            held += [re.split(r"[\s:=\"']+", m.group(0).strip(), maxsplit=1)[-1] for m in matches]
            rest.append(SECRET_TEXT.sub(" ", part))
        elif pair and last in SECRET_NAMES and not set(words[:-1]) & NOT_SECRET and CREDENTIAL.fullmatch(value):
            held.append(value)
        else:
            rest.append(part)
    return None if carries_secret("".join(rest)) else list(dict.fromkeys(held))


def typed(url: str, words: list[str]) -> bool:
    """Whether the person's own `words` hold what an address that carries a credential carries: the address itself,
    or every credential in it."""
    held = credentials(url)
    if form(url) in {form(a) for w in words for a in found(w)}:
        return True
    said = "\n".join(words)
    return bool(held) and all(secret in said for secret in held)


@functools.lru_cache(maxsize=1)
def hosts() -> frozenset[str]:
    """The hosts the app knows for its sites, as `form` writes them: each platform's registrable host, and the hosts
    of the pages the large sites and the places opened by name name."""
    from mibo.engine.resolve import PLACES  # noqa: PLC0415 up
    from mibo.web import signin  # noqa: PLC0415 up
    from mibo.web.platforms import PLATFORMS  # noqa: PLC0415 up
    pages = [row.get(key) for row in signin.hints() for key in ("home", "signin")]
    pages += [url for row in signin.hints() for url in row.get("messages", ())]
    pages += [row.get(key) for row in json.loads(PLACES.read_text(encoding="utf-8")) for key in ("home", "signin")]
    seeds = json.loads(PLACES.with_name("seeds.json").read_text(encoding="utf-8"))["hosts"]
    pages += [p for row in seeds.values() for p in (row.get("home"), row.get("search"), *(row.get("hot") or []))]
    return frozenset([*PLATFORMS, *seeds, *(row["site"] for row in signin.hints()),
                      *(host_of(form(p)) for p in pages if p)])


# The other hosts a known site runs itself: its mobile pages, Wikipedia's languages, Hacker News. Any other
# sub-domain may be a user's own page there.
_OWN = re.compile(r"(?:m|mobile)\.(.+)|[a-z]{2,3}(?:-[a-z]+)?(?:\.m)?\.(wikipedia\.org)|news\.(ycombinator\.com)")


def site_host(host: str) -> str:
    """`host`, or the known host it is such a host of."""
    match = _OWN.fullmatch(host)
    site = next(filter(None, match.groups()), "") if match else ""
    return site if site in hosts() else host


def given(address: str, kept: set[str], words: list[str], private: bool = False) -> bool:
    """Whether `address` is given: its normal form's hash is among `kept` (what material handed the model) or it
    stands in the person's own `words`, or its host is one the app knows or they typed and it carries no address that
    is not given. A host only they typed gives none with a query in other words than theirs, and once the turn read what is
    `private` (crossing.holds_private) none that the model wrote: it could carry that out. One inside the person's own
    network never is by its host being known or typed for another."""
    own = form(address)
    if not own:
        return False
    said = {form(a) for w in words for a in found(w)}
    if digest(own) in kept or own in said:
        return True
    if internal(address):
        return names_host(address, words)
    near = hosts() | {host_of(a) for a in said}
    if site_host(host_of(own)) not in hosts() and (private or not all(
            crossing.own_words(value, words) for _, value in parse_qsl(_place(address).query, keep_blank_values=True) if value)):
        return False
    return site_host(host_of(own)) in near and all(
        digest(form(a)) in kept or form(a) in said or site_host(host_of(form(a))) in near for a in carried(address))


def internal(address: str) -> bool:
    """Whether an address is on this computer or inside its network by its host alone, as a browser reads it."""
    from mibo.web.ingestion import internal_host  # noqa: PLC0415 up
    host = _place(address).hostname
    return bool(host) and internal_host(host)


def _place(address: str):
    """An address's parts as a browser takes it; none for one that is no address."""
    try:
        parts = urlsplit(as_opened(address))
        return parts if parts.hostname else urlsplit("")
    except ValueError:
        return urlsplit("")


def listed_inside(address: str, pages) -> bool:
    """Whether an address inside the person's own network is a link of one of `pages` on that same host and port."""
    return _place(address).netloc.rpartition("@")[2] in {_place(page).netloc.rpartition("@")[2] for page in pages}


def names_host(address: str, words) -> bool:
    """Whether the person's own `words` hold the host of `address`, with a scheme or bare."""
    host = _place(address).hostname or ""
    return (":" in host and host in " ".join(words).lower()) or crossing.named(host, words, site=True)


def host_given(host: str, kept: set[str], words: list[str]) -> bool:
    """Whether `host` is the host of a given address, one the app knows, or one they typed."""
    host = host.lower().removeprefix("www.")
    return (digest("host " + host) in kept or host in hosts()
            or any(host_of(form(a)) == host for w in words for a in found(w)))


class Given:
    """The hashes of each conversation's given addresses and whether it read outside material, in
    runtime/desktop/given.json: {conversation: {"at", "outside", "given": [hashes, the newest last]}}, with "own" (those
    given by nothing but a page of their own site) and "read" (it read material of any kind) once there is any; a
    “Temporary chat”'s in `private`."""

    def __init__(self, desktop: Path) -> None:
        self.path = Path(desktop) / FILE
        self.lock = threading.Lock()
        self.chats: dict = {}
        self.private: dict = {}
        # Whether `chats` holds what the file did (`_join`).
        self.joined = False
        self._join()

    def _join(self) -> bool:
        """What the file held taken in, at the first use it can be read at; False while another program holds it, when
        nothing is written over it and every conversation counts as steered."""
        if self.joined:
            return True
        try:
            held = json_to_change(self.path)
        except PermissionError:
            return False
        self.joined, since, self.chats = True, self.chats, held
        for conversation, row in since.items():
            into = self._row(conversation)
            self._add(into, row["given"], set(row.get("own", [])))
            into.update({key: True for key in ("outside", "read") if row.get(key)})
        if since:
            self._save()
        return True

    @staticmethod
    def _add(row: dict, new: list[str], listed: set[str]) -> bool:
        """`new` kept in `row` as given last, `listed` those a page of their own site listed; whether it changed."""
        before, was = row["given"], row.get("own", [])
        own = [a for a in was if a not in new or a in listed] + [a for a in new if a in listed and a not in before]
        kept = [a for a in before if a not in new]
        if kept + new == before and own == was:
            return False
        row.update(at=time.time(), given=(kept + new)[-MOST:], **({"own": own[-MOST:]} if own or was else {}))
        return True

    def _row(self, conversation: str) -> dict:
        rows = self.private if private_chat(conversation) else self.chats
        return rows.setdefault(conversation, {"at": time.time(), "outside": False, "given": []})

    def _of(self, conversation: str) -> dict:
        return self.private.get(conversation) or self.chats.get(conversation) or {}

    def _unknown(self, conversation: str) -> bool:
        return not self._join() and not private_chat(conversation)

    def _save(self) -> None:
        if not self._join():
            return
        for gone in sorted(self.chats, key=lambda c: self.chats[c]["at"])[:max(0, len(self.chats) - MOST_CHATS)]:
            del self.chats[gone]
        storage.atomic_write_text(self.path, json.dumps(self.chats))

    def took(self, conversation: str, addresses: list[str], pages=()) -> None:
        """`addresses` handed the model in `conversation`, kept as given; `pages`: the pages that listed them."""
        new = list(dict.fromkeys(digests(addresses)))
        sites = {site_of(form(page)) for page in pages} - {""}
        listed = {digest(form(a)) for a in addresses if site_of(form(a)) in sites}
        with self.lock:
            self._join()
            if self._add(self._row(conversation), new, listed):
                self._save()

    def mark(self, conversation: str, outside: bool = True) -> None:
        """`conversation` read outside material, or took in what the person did not type; `outside` false: it read
        material of this computer alone."""
        with self.lock:
            self._join()
            row = self._row(conversation)
            if not row.get("outside" if outside else "read"):
                row.update(at=time.time(), **{"outside" if outside else "read": True})
                self._save()

    def steered(self, conversation: str) -> bool:
        with self.lock:
            return self._unknown(conversation) or bool(self._of(conversation).get("outside"))

    def read_any(self, conversation: str) -> bool:
        """An earlier turn of `conversation` read material of any kind."""
        with self.lock:
            row = self._of(conversation)
            return self._unknown(conversation) or bool(row.get("outside") or row.get("read"))

    def after_any(self, conversation: str, read: dict) -> bool:
        """Material of any kind was read in `conversation`: by the turn under way (`read`, crossing.turn_read) or an earlier one."""
        return any(read.values()) or self.read_any(conversation)

    def hashes(self, conversation: str, key: str = "given") -> set[str]:
        with self.lock:
            self._join()
            return set(self._of(conversation).get(key) or ())

    def has(self, conversation: str, address: str) -> bool:
        return digest(form(address)) in self.hashes(conversation)

    def own(self, conversation: str, address: str) -> bool:
        """Whether nothing but a page of its own site gave `address`."""
        return digest(form(address)) in self.hashes(conversation, "own")

    def forget(self, conversation: str) -> None:
        """A chat deleted or started anew: what it was given goes with it. PermissionError while another program holds
        the file and what it held is not known."""
        with self.lock:
            self.private.pop(conversation, None)
            if self._unknown(conversation):
                raise PermissionError(errno.EACCES, "in use", str(self.path))
            if self.chats.pop(conversation, None) is not None:
                self._save()


_KEPT: dict[str, Given] = {}


def kept(desktop: Path) -> Given:
    """The one Given of the app whose desktop folder is `desktop`."""
    key = str(Path(desktop).resolve())
    return _KEPT.get(key) or _KEPT.setdefault(key, Given(desktop))


# ------------------------------------------------------------ the page's side

def chat_record(workspace, conversation: str) -> tuple[set[str], list[str]]:
    """What the chat `conversation` itself holds: the hashes of the finds it shows and of the addresses in what the
    person pasted, and their own messages as they typed them."""
    room = workspace.room_of(conversation)
    history = room.history if room is not None else []
    cards = [m["card"]["url"] for m in history if (m.get("card") or {}).get("url")]
    mine = [m for m in history if m.get("role") == "user"]
    pasted = [url for m in mine for words, handed in crossing.stretches(m) if handed for url in found(words)]
    return (set(digests(url for url in [*cards, *pasted] if not internal(url))), [crossing.by_hand(m) for m in mine])


def shown(workspace, chat: str, address: str = "", host: str = "") -> bool:
    """Whether the app may fetch a link card's preview of `address`, or the icon of `host`, for the chat `chat`, and
    whether the page opens `address` with no confirmation: it stands in that chat's own record (a message, a reply's
    sources, a find's card), and the chat read no outside material and took in nothing the person did not type, or
    the address, or an address on the host, is given there; in the lean set neither this turn nor one before it read
    material of any kind. The record and the given addresses are the app's own, so a caller naming a chat reaches only
    what that chat holds."""
    room = workspace.room(chat)
    texts = [str(text or "") for m in room.history
             for text in (m.get("text"), (m.get("card") or {}).get("url"), *(s.get("url") for s in m.get("sources") or []))]
    if not (form(address) in {form(a) for text in texts for a in found(text)} if address
            else any(host in text for text in texts)):
        return False
    store = kept(workspace.desktop)
    read = crossing.turn_read(workspace) if guards.doing(workspace).get("conversation") == room.conversation else {}
    if not (store.steered(room.conversation) or steered(read) or (
            guards.now() == guards.LEAN and store.after_any(room.conversation, read))):
        return True
    cards, words = chat_record(workspace, room.conversation)
    known = store.hashes(room.conversation) | cards
    return given(address, known, words) if address else host_given(host, known, words)


def not_opened(url: str, run: bool, followed=()) -> str:
    """What the model is told when `url` is not opened, by why it was held."""
    line = FOLLOWED_NOT_OPENED if followed else INSIDE_NOT_OPENED if internal(url) else NOT_OPENED[
        "run" if run else "turn"]
    return line.format(url=url[:300], count=len(followed))


async def composed(workspace, url: str, run: bool, followed=()) -> dict:
    """An address the model composed, not given, after the turn read outside material (design 3.3 #2), one inside the
    person's own network they did not name, or one more after `followed` (`opens`): in the full set not opened ({}); in
    the lean set the reviewer's to read, told which and what the turn read, as an act in the browser ("leave"):
    {"passed": true} on its pass, else {"passed": false, "line": what the model is told}."""
    action = {"kind": "leave", "where": urlsplit(url).hostname or "", **leaving(url)}
    finding = guards.Finding("web.followed", {"addresses": " ".join(str(a)[:120] for a in followed[-12:])}) if followed \
        else guards.Finding("web.inside" if internal(url) else "web.composed")
    if guards.settle(finding, action) is not None:
        return {}
    # What the turn read reaches the reviewer through decide's own "read" fact (mind.read).
    read = crossing.turn_read(workspace)
    # An address only opens a page to read: the person's presence is no condition, as for a connector's read
    # (mcp_hub) [own choice].
    verdict = await review.decide("browser", await asyncio.to_thread(acting.asked, workspace), action,
                                  ask=acting.reviewer(workspace), attended=True, lang=i18n.lang(workspace.config()),
                                  read=read, rules=await asyncio.to_thread(standing.reviewed, workspace),
                                  kept=await asyncio.to_thread(acting.kept, workspace),
                                  turn=await asyncio.to_thread(cardwait.turn_of, workspace))
    if verdict.decision == "go":
        return {"passed": True}
    if verdict.down == "again":
        return {"passed": False, "line": review.DOWN}
    if verdict.decision == "refuse":
        return {"passed": False, "line": verdict.declined()}
    return {"passed": False, "line": not_opened(url, run, followed)}


async def composed_in(workspace, store: Given, conversation: str, read: dict, words: str, before: str) -> str:
    """The first address the model wrote itself in `words`, a scheduled task's, which its runs take for the person's own: one
    carrying a credential they did not type, or once the chat read anything one that is neither given nor passed by the
    reviewer (`composed`); "" for none. Those `before` holds, the task as it stood, are theirs already."""
    stood, after = {form(a) for a in found(before)}, store.after_any(conversation, read)
    # A site's bare name carries nothing, and a file's may read as one (notes.md, backup.zip).
    wrote = [as_opened(a) if SCHEMED.match(a) else f"https://{a}" for a in found(words) if SCHEMED.match(a) or form(a) != site_of(form(a))]
    asked = [a for a in dict.fromkeys(wrote) if form(a) not in stood and (after or credentials(a) != [])]
    if not asked:
        return ""
    cards, mine = chat_record(workspace, conversation)
    listed, private = store.hashes(conversation) | cards, crossing.holds_private(read)
    for url in asked:
        if (credentials(url) != [] and not typed(url, mine)) or (after and not given(url, listed, mine, private) and not (
                await composed(workspace, url, False)).get("passed")):
            return url
    return ""


# ----------------------------------------------------------- the agent's side

def _followed(url: str, lookups, words: list[str], read: dict) -> list[str]:
    """The addresses of the site of `url` this turn opened on the word of that site's own pages alone, once `url` would
    be one more than FOLLOWS after the turn read this computer; [] while it opens as given, and is counted."""
    if not (read.get(crossing.LOCAL) or read.get(crossing.UNTYPED)) or not lookups.given.own(
            lookups.conversation, url) or given(url, set(), words):
        return []
    opened = lookups.followed.setdefault(site_of(form(url)), [])
    if url not in opened and len(opened) >= FOLLOWS:
        return opened
    if url not in opened:
        opened.append(url)
    return []


async def opens(agent, url: str, lookups) -> str:
    """Whether the model's address `url` is opened: "" to go on, else the Error line the call answers with. Never
    when it carries a credential the person's own messages do not hold (`credentials`), steered or not. Else opened
    while the conversation is not steered (and kept as given then), or when the address is given, or in the lean set
    when the reviewer passes it (`composed`); the person is never asked. Once the turn read this computer, an address
    given by nothing but its own site's pages counts as given FOLLOWS times a site, unless the app knows or they typed
    its host."""
    from mibo.feed import today  # noqa: PLC0415 up
    from mibo.web.apppage import _ask  # noqa: PLC0415 up
    store = lookups.given
    url = as_opened(url)
    if store is None or urlsplit(url).scheme not in ("http", "https") or not form(url):
        return ""
    run = run_of()
    mine = [strip_web_desc(lookups.said), *([run["words"]] if run else [])]

    def asked(for_review: bool = False, followed=()) -> dict:
        return _ask(today.runtime_of(agent).parent, "POST", "/api/address/given", 60 if for_review else 30,
                    json={"url": url, "conversation": lookups.conversation, "run": run["words"] if run else None,
                          "review": for_review, **({"followed": list(followed)} if followed else {})})
    answer = None
    if credentials(url) != [] and not typed(url, mine):
        # Not in this turn's message (what a page or a file added to it aside): the chat's own record of what they
        # typed decides.
        answer = await asyncio.to_thread(asked)
        if not answer.get("typed"):
            return CREDENTIAL_NOT_OPENED
    read = lookups.crossing.summary()
    turn = current_turn.get()
    # The full set keeps the conversation-long mark (web/older.py); in the lean set any material of the turn steers,
    # their own files and an earlier turn's reading among it, and a page their link brought (design 3.3 #2).
    if not (steered(read) or guards.older("web").sticky(store, lookups.conversation, read)
            or (guards.now() == guards.LEAN and (bool(turn and turn.linked) or store.after_any(lookups.conversation, read)))):
        store.took(lookups.conversation, [url])
        return ""
    followed: list[str] = []
    if store.has(lookups.conversation, url):
        followed = _followed(url, lookups, mine, read)
        if not followed:
            return ""
    if answer is None or followed or not answer.get("given"):
        answer = await asyncio.to_thread(asked, True, followed)
    if answer.get("given") or answer.get("passed"):
        if followed:
            followed.append(url)
        return ""
    return answer.get("line") or not_opened(url, bool(run), followed)
