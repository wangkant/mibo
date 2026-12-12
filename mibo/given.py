"""The web addresses given to the character in a conversation, and the ones it composed (crossing.py).

A model that read outside material can be told by it to carry the person's private words out inside an address it
writes: in its path or query, or in a host name. So, as Anthropic's web fetch tool opens only addresses that came up
in the conversation and OpenAI's url_safe check does, an address the model wrote is opened by itself only when it was
given, compared in its normal form (`form`: scheme and "www." dropped, host lower-cased, fragment and a trailing slash
dropped, percent-encoding written one way; path and query otherwise exact):
- it stands in the person's own typed messages of the conversation (the chat record, never the model's history), or
  in the stored request of the scheduled task being run;
- it stands in material the app itself handed the model there (`SOURCES`: search results, a page read with its
  links and its address after redirects, a list read with their session, a site's finds, the finds brought, the
  pages they read in the app's browser; the finds the chat shows; the address a page in the app's browser is at), and
  no call of the model's this turn holds it: a page or a server that repeats what the model wrote is an echo;
- its host is one the app knows for a site (`hosts`: platforms.py, web/signin_sites.json's pages, web/places.json's,
  web/seeds.json's; and a known site's own other hosts, `_OWN`: its mobile pages, Wikipedia's languages)
  or one the person typed; unless it carries another address that is not given, as a redirect or a proxy does
  (`carried`). Another sub-domain of such a site is given only as an exact given address: a user's own host on a
  platform, or a sub-domain that carries data in its name, is not the site.
A host that only appeared in material gives nothing beyond its exact addresses: that is the attacker's own host. Files,
command output, MCP servers' answers and the report of messages read are no source: the model can write them, or a
model wrote them.

Where the rule holds: a conversation that read no outside material, this turn or earlier, and took in nothing the
person did not type (crossing.steered, `Given.steered`) opens every address, as nothing could have steered the model.
After that, in the full set, a composed address is not opened, in the person's turn as in a scheduled run, and nobody
is asked: the model is told to find the page with a search, and to hand an address it is sure of to the person in its
reply, where the page shows it whole before opening it (linkcard.js). In the lean set only the turn's own reading
counts, and a composed address is the reviewer's to read, told that it was composed and what the turn read (guards
web.composed, design 3.3 #2): opened on its pass, else not opened as in the full set. A given address opens with no
call in both. A search query is no address: it goes to the search engine.
The chat's link cards fetch a preview or an icon only for a given address, or one of a conversation that read nothing
(`shown`).

An address that carries a credential (a key, a password, a code, a card number: `credentials`) is not opened at all,
steered or not, unless the person's own messages hold that credential or the address itself, as Anthropic's web fetch
"cannot fetch a URL that appears to contain a credential, such as an API key or a password, unless that credential
appears in the system prompt or in the text of a user message": a secret the model read in a file or a page does
not leave in an address.

Kept per conversation in runtime/desktop/given.json (MOST_CHATS conversations, MOST hashes each, the newest kept): a
truncated SHA-256 of each given address's normal form and of its host (`digest`), never the address, so a chat's words
forgotten leave none of their bytes there; and whether it read outside material. A “Temporary chat”'s are kept in this process
only.
"""
from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import json
import re
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

FILE = "given.json"
MOST, MOST_CHATS = 2000, 32
# The tools whose results hand the model addresses it may open.
SOURCES = frozenset({"web_search", "read_page", "read_with_their_session", "find_on_site", "bring_find",
                     "pages_they_read"})
# The tools that open the address the model gives as `url`.
READS = frozenset({"read_page", "read_with_their_session"})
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
    from .situation import _suffixes
    rules = _suffixes()[0]
    out += [rest[a:b].rstrip(_CLOSING) for a, b in _spans(BARE, rest)
            if BARE.match(rest, a).group(1).rsplit(".", 1)[-1].lower() in rules]
    return [address for address in out if address]


def form(address: str) -> str:
    """An address's normal form: no scheme, no "www.", the host lower-cased, no fragment and no trailing slash, its
    percent-encoding written one way, its user, path and query otherwise as they are; "" for what is no web
    address."""
    text = str(address or "").strip()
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


def host_of(address: str) -> str:
    """The host of an address or of a normal form, as `form` writes it."""
    shaped = form(address)
    return urlsplit("//" + shaped).hostname or "" if shaped else ""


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
    """The credentials an address carries, each as its own text, [] for none. Read part by part of the decoded
    address (RFC 3986's delimiters between path segments and query pairs): what review.carries_secret's patterns find
    in a part (a key by its prefix, a password or a code after its name), and the value of a pair named for a secret
    (review.SECRET_NAMES, by the name's last word) that could be one (review.CREDENTIAL). None when the address
    carries one that is no single part's value (a card number, a code in the next segment): then only the whole
    address counts."""
    from .reviewfloor import CREDENTIAL, NOT_SECRET, SECRET_NAMES, SECRET_TEXT, _field_words, carries_secret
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
    of the pages the sign-in hints and the places opened by name name."""
    from .platforms import PLATFORMS
    from .resolve import PLACES
    from .web import signin
    pages = [row.get(key) for row in signin.hints() for key in ("home", "signin")]
    pages += [m["url"] for row in signin.hints() for m in row.get("messages") or []]
    pages += [row.get(key) for row in json.loads(PLACES.read_text(encoding="utf-8")) for key in ("home", "signin")]
    seeds = json.loads(PLACES.with_name("seeds.json").read_text(encoding="utf-8"))["hosts"]
    pages += [p for row in seeds.values() for p in (row.get("home"), row.get("search"), *(row.get("hot") or []))]
    return frozenset([*PLATFORMS, *seeds, *(row["site"] for row in signin.hints()),
                      *(host_of(p) for p in pages if p)])


# The other hosts a known site runs itself: its mobile pages, Wikipedia's languages, Hacker News. Any other
# sub-domain may be a user's own page there.
_OWN = re.compile(r"(?:m|mobile)\.(.+)|[a-z]{2,3}(?:-[a-z]+)?(?:\.m)?\.(wikipedia\.org)|news\.(ycombinator\.com)")


def site_host(host: str) -> str:
    """`host`, or the known host it is such a host of."""
    match = _OWN.fullmatch(host)
    site = next(filter(None, match.groups()), "") if match else ""
    return site if site in hosts() else host


def given(address: str, kept: set[str], words: list[str]) -> bool:
    """Whether `address` is given: its normal form's hash is among `kept` (what material handed the model) or it
    stands in the person's own `words`, or its host is one the app knows or they typed and it carries no address that
    is not given."""
    own = form(address)
    if not own:
        return False
    said = {form(a) for w in words for a in found(w)}
    if digest(own) in kept or own in said:
        return True
    near = hosts() | {host_of(a) for a in said}
    return site_host(host_of(own)) in near and all(
        digest(form(a)) in kept or form(a) in said or site_host(host_of(a)) in near for a in carried(address))


def host_given(host: str, kept: set[str], words: list[str]) -> bool:
    """Whether `host` is the host of a given address, one the app knows, or one they typed."""
    host = host.lower().removeprefix("www.")
    return (digest("host " + host) in kept or host in hosts()
            or any(host_of(a) == host for w in words for a in found(w)))


class Given:
    """The hashes of each conversation's given addresses and whether it read outside material, in
    runtime/desktop/given.json: {conversation: {"at", "outside", "given": [hashes, the newest last]}}; a “Temporary chat”'s in
    `private`."""

    def __init__(self, desktop: Path) -> None:
        self.path = Path(desktop) / FILE
        self.lock = threading.Lock()
        try:
            self.chats: dict = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.chats = {}
        self.private: dict = {}

    def _row(self, conversation: str) -> dict:
        from .channels import private_chat
        rows = self.private if private_chat(conversation) else self.chats
        return rows.setdefault(conversation, {"at": time.time(), "outside": False, "given": []})

    def _save(self) -> None:
        from .storage import atomic_write_text
        for gone in sorted(self.chats, key=lambda c: self.chats[c]["at"])[:max(0, len(self.chats) - MOST_CHATS)]:
            del self.chats[gone]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, json.dumps(self.chats))

    def took(self, conversation: str, addresses: list[str]) -> None:
        """`addresses` handed the model in `conversation`, kept as given."""
        new = list(dict.fromkeys(digests(addresses)))
        with self.lock:
            row = self._row(conversation)
            kept = [a for a in row["given"] if a not in new]
            if kept + new == row["given"]:
                return
            row.update(at=time.time(), given=(kept + new)[-MOST:])
            self._save()

    def mark(self, conversation: str) -> None:
        """`conversation` read outside material, or took in what the person did not type."""
        with self.lock:
            row = self._row(conversation)
            if not row["outside"]:
                row.update(at=time.time(), outside=True)
                self._save()

    def steered(self, conversation: str) -> bool:
        with self.lock:
            return bool((self.private.get(conversation) or self.chats.get(conversation) or {}).get("outside"))

    def hashes(self, conversation: str) -> set[str]:
        with self.lock:
            return set((self.private.get(conversation) or self.chats.get(conversation) or {}).get("given") or ())

    def has(self, conversation: str, address: str) -> bool:
        return digest(form(address)) in self.hashes(conversation)

    def forget(self, conversation: str) -> None:
        """A chat deleted or started anew: what it was given goes with it."""
        with self.lock:
            self.private.pop(conversation, None)
            if self.chats.pop(conversation, None) is not None:
                self._save()


_KEPT: dict[str, Given] = {}


def kept(desktop: Path) -> Given:
    """The one Given of the app whose desktop folder is `desktop`."""
    return _KEPT.setdefault(str(Path(desktop).resolve()), Given(desktop))


# ------------------------------------------------------------ the page's side

def _record(workspace, conversation: str) -> tuple[set[str], list[str]]:
    """What the chat `conversation` itself holds: the hashes of the finds it shows, and the person's own messages as
    they typed them."""
    room = next((chat for chat in workspace._all_chats() if chat.conversation == conversation), None)
    history = room.history if room is not None else []
    return (set(digests(m["card"]["url"] for m in history if (m.get("card") or {}).get("url"))),
            [str(m.get("text") or "") for m in history if m.get("role") == "user"])


def shown(workspace, chat: str, address: str = "", host: str = "") -> bool:
    """Whether the app may fetch a link card's preview of `address`, or the icon of `host`, for the chat `chat`, and
    whether the page opens `address` with no confirmation: it stands in that chat's own record (a message, a reply's
    sources, a find's card), and the chat read no outside material and took in nothing the person did not type, or
    the address, or an address on the host, is given there; in the lean set the turn read no material of any kind. The record and the given addresses are the app's own, so
    a caller naming a chat reaches only what that chat holds."""
    from . import guards
    from .cardwait import doing
    from .crossing import steered, turn_read
    room = workspace._chat(chat)
    texts = [str(text or "") for m in room.history
             for text in (m.get("text"), (m.get("card") or {}).get("url"), *(s.get("url") for s in m.get("sources") or []))]
    if not (form(address) in {form(a) for text in texts for a in found(text)} if address
            else any(host in text for text in texts)):
        return False
    store = kept(workspace._desktop)
    read = turn_read(workspace) if doing(workspace).get("conversation") == room.conversation else {}
    if not (store.steered(room.conversation) or steered(read) or (guards.now() == guards.LEAN and any(read.values()))):
        return True
    cards, words = _record(workspace, room.conversation)
    known = store.hashes(room.conversation) | cards
    return given(address, known, words) if address else host_given(host, known, words)


def mount(app, workspace, body) -> None:
    @app.post("/api/address/given")
    async def address_given(request: Request):
        """From the character's turn, for an address it wrote after the conversation read outside material:
        {"given": true} when it is given by the chat's record, what the conversation was handed, or the stored request
        of the scheduled task being run (`run`); and for an address that carries a credential, {"typed": true} when
        the person's own messages there, or that stored request, hold it (`typed`). With `review`, an address that is
        not given is read by the reviewer in the lean set (`composed`): {"passed": true} on its pass, else the
        "line" the model is told."""
        payload = await body(request)
        url, conversation, run = payload.get("url"), payload.get("conversation"), payload.get("run")
        if not (isinstance(url, str) and form(url) and isinstance(conversation, str)
                and (run is None or isinstance(run, str))):
            return JSONResponse({"error": "generic"}, status_code=400)
        cards, words = _record(workspace, conversation)
        words += [run] if run else []
        found = {"given": given(url, kept(workspace._desktop).hashes(conversation) | cards, words),
                 "typed": typed(url, words)}
        if found["given"] or payload.get("review") is not True:
            return found
        return {**found, **await composed(workspace, url, bool(run))}


async def composed(workspace, url: str, run: bool) -> dict:
    """An address the model composed, not given, after the turn read outside material (design 3.3 #2): in the full set
    not opened ({}); in the lean set the reviewer's to read, told it was composed and what the turn read, as an act in
    the browser ("leave"): {"passed": true} on its pass, else {"passed": false, "line": what the model is told}."""
    from . import acting, guards, i18n, review, standing
    from .cardwait import turn_of
    from .crossing import turn_read
    from .web.opcarry import leaving
    action = {"kind": "leave", "where": urlsplit(url).hostname or "", **leaving(url)}
    if guards.settle(guards.Finding("web.composed"), action) is not None:
        return {}
    # What the turn read reaches the reviewer through decide's own "read" fact (mind.read).
    read = turn_read(workspace)
    # An address only opens a page to read: the person's presence is no condition, as for a connector's read
    # (mcp_hub) [own choice].
    verdict = await review.decide("browser", await asyncio.to_thread(acting.asked, workspace), action,
                                  ask=acting.reviewer(workspace), attended=True, lang=i18n.lang(workspace.config()),
                                  read=read, rules=await asyncio.to_thread(standing.rules, workspace),
                                  kept=await asyncio.to_thread(acting.kept, workspace),
                                  turn=await asyncio.to_thread(turn_of, workspace))
    if verdict.decision == "go":
        return {"passed": True}
    if verdict.down == "again":
        return {"passed": False, "line": review.DOWN}
    if verdict.decision == "refuse":
        return {"passed": False, "line": verdict.declined()}
    return {"passed": False, "line": NOT_OPENED["run" if run else "turn"].format(url=url[:300])}


# ----------------------------------------------------------- the agent's side

async def opens(agent, url: str, lookups) -> str:
    """Whether the model's address `url` is opened: "" to go on, else the Error line the call answers with. Never
    when it carries a credential the person's own messages do not hold (`credentials`), steered or not. Else opened
    while the conversation is not steered (and kept as given then; in the lean set while the turn is not), or when
    the address is given, or in the lean set when the reviewer passes it (`composed`); the person is never asked."""
    from . import guards, today
    from .browsed import _ask
    from .crossing import steered
    from .schedule_tool import run_of
    from .textproc import _strip_web_desc
    from .turns import current_turn
    store = lookups.given
    if store is None or urlsplit(url).scheme not in ("http", "https") or not form(url):
        return ""
    run = run_of()

    def asked(review: bool = False) -> dict:
        return _ask(today.runtime_of(agent).parent, "POST", "/api/address/given", 60 if review else 30,
                    json={"url": url, "conversation": lookups.conversation, "run": run["words"] if run else None,
                          "review": review})
    answer = None
    if credentials(url) != [] and not typed(url, [_strip_web_desc(lookups.said), *([run["words"]] if run else [])]):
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
            or (guards.now() == guards.LEAN and (any(read.values()) or bool(turn and turn.linked)))):
        store.took(lookups.conversation, [url])
        return ""
    if store.has(lookups.conversation, url):
        return ""
    if answer is None or not answer.get("given"):
        answer = await asyncio.to_thread(asked, True)
    if answer.get("given") or answer.get("passed"):
        return ""
    return answer.get("line") or NOT_OPENED["run" if run else "turn"].format(url=url[:300])
