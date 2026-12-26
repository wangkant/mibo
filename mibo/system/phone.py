"""Messages to the person's own phone, one way: a scheduled task's result, and that a question waits while nobody is at
the computer, sent to the one address they set in Settings (panels/phone.py), which the credential store keeps. A service
is a row of SERVICES. No tool of the character's reaches this, and nothing sent holds a password, a code or a card number,
as the chat's copy holds none (secretwords.mask), nor a link: an address in it becomes its site's name (`plain`), so a
page's words can neither draw a preview nor be pressed there."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import sys
from dataclasses import dataclass, field

import httpx

from mibo.store import secretstore
from mibo.store.situation import _suffixes, host_of, site_of
from mibo.system import activity
from mibo.text import i18n, secretwords
from mibo.text.channels import private_chat

logger = logging.getLogger("agent.tools")

# What the credential store keeps it under: {"service", "address", "chat", "to", "titles"}.
KEY = "phone"
TIMEOUT_S = 15
# What ends a request before its message has left: the service, or the proxy on the way to it, was not reached.
UNREACHED = (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError)
# The waits before each try: a computer that just woke has no network yet, and a service may ask for patience.
TRIES_S = (0, 20, 120)
# How long a question waits, with no key or mouse input meanwhile, before the phone is told of it. Slack tells the phone
# one minute after the desktop's screen locks (slack.com/help/articles/201355156).
AWAY_S = 60.0


@dataclass(frozen=True)
class Service:
    # The address as the person gives it, whole; its named parts fill `url` and `body`.
    address: re.Pattern
    url: str
    body: dict
    # The most bytes of a message, its title among them.
    most: int
    # What the answer holds when the message was taken, and the field that says why not.
    taken: dict
    why: str
    # The answers that ask for a later try, by the value of `taken`'s field.
    later: tuple = ()
    # A part the address may leave out.
    usual: dict = field(default_factory=dict)
    # Where the service lists who wrote to the address, for one that cannot write first: the latest is written to.
    writers: str = ""


SERVICES = {
    # docs.ntfy.sh/publish: "Publish as JSON" to the root, a topic of up to 64 characters, 4,096 bytes a message.
    "ntfy": Service(
        re.compile(r"(?:(?P<root>https://[\w.-]+(?::\d{1,5})?|http://(?:127\.0\.0\.1|localhost)(?::\d+)?)/)?"
                   r"(?P<topic>[A-Za-z0-9_-]{1,64})", re.ASCII),
        "{root}", {"topic": "{topic}", "title": "{title}", "message": "{text}"}, 4096, {}, "error",
        usual={"root": "https://ntfy.sh"}),
    # core.telegram.org/bots/api: sendMessage (4096 characters) and getUpdates; a bot cannot write first.
    "telegram": Service(
        re.compile(r"(?P<token>\d+:[A-Za-z0-9_-]{20,})", re.ASCII),
        "https://api.telegram.org/bot{token}/sendMessage",
        {"chat_id": "{chat}", "text": "{title}\n{text}", "link_preview_options": {"is_disabled": True}}, 4096,
        {"ok": True}, "description", writers="https://api.telegram.org/bot{token}/getUpdates"),
    # developer.work.weixin.qq.com/document/path/99110: text, 2048 bytes; 45009 is its limit of 20 a minute.
    "wecom": Service(
        re.compile(r"https://qyapi\.weixin\.qq\.com/cgi-bin/webhook/send\?key=(?P<key>[\w-]+)", re.ASCII),
        "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={key}",
        {"msgtype": "text", "text": {"content": "{title}\n{text}"}}, 2048, {"errcode": 0}, "errmsg", (45009,)),
    # open.feishu.cn/document/client-docs/bot-v3/add-custom-bot: text, 20 KB a request; 11232 comes at round hours.
    "feishu": Service(
        re.compile(r"https://open\.(?P<site>feishu\.cn|larksuite\.com)/open-apis/bot/v2/hook/(?P<key>[\w-]+)", re.ASCII),
        "https://open.{site}/open-apis/bot/v2/hook/{key}",
        {"msg_type": "text", "content": {"text": "{title}\n{text}"}}, 4096, {"code": 0}, "msg", (11232,)),
}


class Unsent(Exception):
    """The message was not taken: `code` for the page (panels/phone.py), `said` the service's own words, `later` whether
    another try may do."""

    def __init__(self, code: str, said: str = "", later: bool = False) -> None:
        super().__init__(code)
        self.code, self.said, self.later = code, said, later


# An address in a text, with a scheme (its host in any script) or as a name of at most 127 parts (RFC 1035) and a path:
# its site is what is said of it.
_REST = r"[^\s<>\"'\u0080-\U0010ffff]+(?<![.,;:!?)\]])"
_LINK = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]{0,20}://(?:(?:[\w-]+\.){1,126}[\w-]+(?=[:/?#]))?" + _REST)
_BARE = re.compile(r"(?<![\w.-])\.*(?:[\w-]+\.+){1,126}[a-zA-Z]{2,}(?::\d+)?[/?#]" + _REST)
# Where a messenger would still make a link, a mention or a mark of its own: a hair space, the thinnest there is, ends
# each. A mark nobody sees would not: Android takes one as a letter of the name (AOSP, android.util.Patterns.UCS_CHAR).
_LIVE = re.compile(r"(?<=[@<])(?=\S)|(?<=:)(?=//)|(?<=[^\s.])(?=\.(?:[^\W\d_]{2}|\d+\.\d+\.\d))")


def _site(found: re.Match) -> str:
    return site_of(host_of(found[0]))


def _named(found: re.Match) -> str:
    # Only a name that ends as sites do is one: "node.js/npm" is not.
    site = _site(found)
    return site if site.rpartition(".")[2] in _suffixes()[0] else found[0]


def plain(text: str) -> str:
    """`text` with nothing in it to press: an address as its site's name, and no bare name a messenger makes a link of."""
    return _LIVE.sub("\u200a", _BARE.sub(_named, _LINK.sub(_site, text)))


def _cut(text: str, most: int) -> str:
    held = text.encode("utf-8")
    return text if len(held) <= most else held[:most - 3].decode("utf-8", "ignore") + "…"


def _filled(body, parts: dict):
    if isinstance(body, dict):
        return {key: _filled(value, parts) for key, value in body.items()}
    return body.format(**parts).strip() if isinstance(body, str) else body


def read(home) -> dict:
    """What is set, {} when nothing is."""
    return json.loads(secretstore.get(home, KEY) or "{}")


def keep(home, kept: dict) -> None:
    secretstore.put(home, KEY, json.dumps(kept) if kept else "")


async def _asked(url: str, body: dict | None, service: Service) -> dict:
    """The service's answer to `body`, or to a plain request without one; Unsent when it did not take it."""
    try:
        # http is an own server on this computer, which no proxy reaches.
        async with httpx.AsyncClient(timeout=TIMEOUT_S, trust_env=not url.startswith("http:")) as client:
            answer = await (client.get(url) if body is None else client.post(url, json=body))
    except httpx.HTTPError as error:
        # One sent whose answer did not come may have arrived: it is not sent twice.
        raise Unsent("phone_unreached", later=isinstance(error, UNREACHED)) from None
    try:
        said = answer.json()
    except ValueError:
        said = None
    said = said if isinstance(said, dict) else {}
    if answer.is_success and all(said.get(key) == value for key, value in service.taken.items()):
        return said
    raise Unsent("phone_refused", str(said.get(service.why) or f"HTTP {answer.status_code}")[:200],
                 answer.status_code == 429 or answer.is_server_error
                 or any(said.get(key) in service.later for key in service.taken))


def _parts(kept: dict) -> dict:
    service = SERVICES[kept["service"]]
    given = service.address.fullmatch(kept["address"]).groupdict()
    return {**service.usual, **{key: value for key, value in given.items() if value}, "chat": kept.get("chat", "")}


async def _post(kept: dict, title: str, text: str) -> None:
    service, parts = SERVICES[kept["service"]], _parts(kept)
    title, text = (plain(secretwords.mask(one)[0]) for one in (title, text))
    text = _cut(text, service.most - len(title.encode("utf-8")) - 1)
    await _asked(service.url.format(**parts), _filled(service.body, {**parts, "title": title, "text": text}), service)


def _code(address: str) -> str:
    """Six digits that nobody without the address, which is the bot's token, can work out."""
    return f"{int(hashlib.sha256(address.encode()).hexdigest(), 16) % 1_000_000:06d}"


async def set_up(name: str, address: str, lang: str) -> dict:
    """What to keep for the address given of service `name`, once a test message to it was taken."""
    service = SERVICES[name]
    if not service.address.fullmatch(address):
        raise Unsent("phone_invalid")
    kept = {"service": name, "address": address}
    if service.writers:
        found = await _asked(service.writers.format(**_parts(kept)), None, service)
        wrote = [one["message"] for one in found["result"] if one.get("message", {}).get("chat", {}).get("type") == "private"]
        if not wrote:
            raise Unsent("phone_no_chat")
        # Anyone may write to a bot: of several, theirs is the chat that has the code only this page shows.
        code = _code(address)
        theirs = {one["chat"]["id"]: one["chat"] for one in wrote if one.get("text", "").strip() == code} or {
            one["chat"]["id"]: one["chat"] for one in wrote}
        if len(theirs) > 1:
            raise Unsent("phone_many", code)
        (who,) = theirs.values()
        kept |= {"chat": str(who["id"]), "to": " ".join(filter(None, (
            who.get("first_name"), who.get("last_name"), who.get("username") and f"@{who['username']}")))}
    await test(kept, lang)
    return kept


async def test(kept: dict, lang: str) -> None:
    await _post(kept, "Mibo", i18n.t("lines.phoneTest", lang))


async def tell(home, title: str, text: str, lang: str) -> None:
    """`text` under `title` to the phone that is set, if one is; the title alone where that is chosen or `text` is ""."""
    if not (kept := await asyncio.to_thread(read, home)):
        return
    text = i18n.t("lines.phoneTitleOnly", lang) if kept.get("titles") or not text else text
    for wait in TRIES_S:
        await asyncio.sleep(wait)
        try:
            await _post(kept, title, text)
            return
        except Unsent as error:
            failure = error
            if not error.later:
                break
    logger.info("[Phone] %s took no message: %s %s", kept["service"], failure.code, failure.said)
    raise failure


async def _when_away(workspace, question: str, lang: str, conversation: str) -> None:
    await asyncio.sleep(AWAY_S)
    if not await asyncio.to_thread(read, workspace.home):
        return
    # Linux tells no idle time (activity.idle): there a question left this long is one nobody sees.
    while not sys.platform.startswith("linux") and (still := await asyncio.to_thread(activity.idle)) < AWAY_S:
        await asyncio.sleep(AWAY_S - still)
    if room := workspace.room_of(conversation):
        # A password they gave in this chat, which stands in the question without its word.
        question = room.masked(question)
    with contextlib.suppress(Unsent):
        await tell(workspace.home, i18n.t("lines.phoneAsks", lang), question, lang)


@contextlib.asynccontextmanager
async def told_when_away(workspace, question: str, lang: str, conversation: str):
    """While a question waits in the chat `conversation`: the phone is told of it once nobody has been at the computer
    since it was put for AWAY_S. Only the chat takes the answer, and of a temporary chat, which leaves nothing behind,
    no more is told than that a question waits."""
    waiting = asyncio.create_task(_when_away(workspace, "" if private_chat(conversation) else question, lang, conversation))
    try:
        yield
    finally:
        waiting.cancel()
