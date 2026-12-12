"""The app's own settings and abilities, as the character knows them, and the tool `settings` by which it
looks one up, opens Settings at it for the person, or changes one they asked to change.

The catalogue follows the Settings pages (static/welcome/setup/*.js): every item a page marks, with switchRow's id or
kit.item, is an Item here under the same page and key, named by the page's own words (its locale key), and
tests/parts/catalogs/test_app_map.py fails when a page gains an item this lacks or this names one no page has.
Settings opened at "setup/<page>/<key>" brings that item into view (setup.js). The areas the character keeps itself
(OWN) have no page: their items are listed and changed here, and there is nothing to open.

Everything runs in the page's process (/api/settings): a value is read, and a change is made, through the same
routes the page itself calls, so there is one way to each setting. A change the character may make goes ahead when
the person asks for it; one that widens its permissions (acting on this computer, reading what is in front, going
out on its own, reading a site's own feed...) first passes crossing.widening, which asks in the chat with the risk
"widen" after outside material, or when the person's own words do not name it; general background browsing and
automatic sign-in are asked every time they are turned on (`Item.always`). A standing rule (standing.py) is
taken only as the person's own message of the turn as they typed it, whole, or one whole sentence of it, which is
asked (crossing.said_in), and is then such a widening change; one kept as a limit widens nothing, and removing a
limit from the chat is asked every time. A key or a token is never read: an item says only
whether one is set.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from . import acting, guards, i18n

logger = logging.getLogger("agent.tools")

NAME = "settings"
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "The app's own settings and what it may do: list them, open Settings at one, or change one they asked to "
        "change. When they say a kind of step need not, or must, ask them from now on, keep their sentence: change "
        "privacy/standing."),
    "parameters": {"type": "object", "properties": {
        "do": {"type": "string", "enum": ["list", "open", "change"]},
        "item": {"type": "string", "description": "page/item as list gives it (device/pet-shown), or a page"},
        "value": {"type": "string", "description": "change: on, off, one of the values list names, or the value"}},
        "required": ["do"]}}}

# The pages of Settings, in the sidebar's order (setup.js ORDER).
PAGES = ("character", "model", "connect", "language", "privacy", "abilities", "device", "about")
# The areas the character keeps itself, with no page in Settings.
OWN = ("recs", "walks", "memory")


def _name(page: str) -> str:
    """The locale key of a page's name or an own area's."""
    return f"setup.names.{page}" if page in PAGES else f"appmap.areas.{page}"


# The tool's description names the pages as Settings shows them, so a wish about any of them is seen to be a setting;
# the languages they read are the one item set unasked, from what their words show (Settings › Language has only the
# display language).
TOOL["function"]["description"] += " Its pages: " + ", ".join(
    i18n.t(_name(page), "en").lower() for page in PAGES) + ". Not in Settings, with no page to send them to: " + ", ".join(
    i18n.t(_name(area), "en").lower() for area in OWN) + ("; you list and change their switches with this tool when "
                                                          "they ask, and recs/readable, the languages they read, once "
                                                          "their words show one.")
# The languages a person may read, as the first run names them (onboard.js AUTONYMS).
READABLE = ("zh", "en", "ja", "ko", "ru", "pt", "es", "fr", "de")
# A value the page could not read (a part this computer lacks).
UNREAD = "unknown"


# ------------------------------------------------------------------------------------------------ values

def _switch(text: str) -> bool:
    said = text.strip().lower()
    if said in ("on", "true", "yes", "1"):
        return True
    if said in ("off", "false", "no", "0"):
        return False
    raise ValueError("on or off")


def _one_of(*choices: str) -> Callable[[str], str]:
    def parse(text: str) -> str:
        if text.strip() not in choices:
            raise ValueError(" or ".join(choices))
        return text.strip()
    return parse


def _count(low: int, high: int) -> Callable[[str], int]:
    def parse(text: str) -> int:
        if not text.strip().isdigit() or not low <= int(text) <= high:
            raise ValueError(f"a whole number from {low} to {high}")
        return int(text)
    return parse


def _codes(text: str) -> list[str]:
    codes = [c for c in re.split(r"[\s,，、]+", text.strip()) if c]
    if not codes or any(c not in READABLE for c in codes):
        raise ValueError("language codes from " + ", ".join(READABLE))
    return list(dict.fromkeys(codes))


def _feed(text: str) -> dict:
    from .web import sites
    site, _, said = text.strip().rpartition(" ")
    if not site.strip() or said.lower() not in ("on", "off"):
        raise ValueError("a site and on or off, as douyin.com off")
    return {"site": sites.key_of(site.strip()), "on": said.lower() == "on"}


def _platforms(text: str) -> list[str]:
    from . import platforms
    keys = [k for k in re.split(r"[\s,，、]+", text.strip().lower()) if k]
    if keys == ["none"]:
        return []
    if not keys or not all(platforms.known(k) for k in keys):
        raise ValueError("the platforms' keys, as douyin.com, bilibili.com, or none")
    return list(dict.fromkeys(keys))


def _rule(text: str) -> dict:
    from .standing import LONGEST
    verb, _, rest = text.strip().partition(" ")
    if verb == "remove" and rest.strip().isdigit():
        return {"remove": int(rest)}
    # The model's word files it: "limit" keeps a rule that can only make steps ask (standing.py); their sentence
    # alone is an add, as the item takes nothing else.
    sentence = rest.strip() if verb in ("add", "limit") else text.strip()
    if 0 < len(sentence) <= LONGEST:
        return {"add": sentence, **({"restricts": True} if verb == "limit" else {})}
    raise ValueError(f"add (or limit) and their sentence exactly as they typed it (at most {LONGEST} characters), "
                     "or remove and a rule's number")


def shown(value: Any) -> str:
    """A value as the model reads it."""
    if isinstance(value, bool):
        return "on" if value else "off"
    if value is None:
        return "off"
    if isinstance(value, dict) and "from" in value:
        return f"{value['from']}-{value['to']}"
    if isinstance(value, dict) and "site" in value:
        return f"{value['site']} {shown(value['on'])}"
    if isinstance(value, dict) and "add" in value:
        return f"a new {'limit' if value.get('restricts') else 'rule'} 「{value['add']}」"
    if isinstance(value, dict) and "remove" in value:
        return f"rule #{value['remove']} removed"
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) or "none"
    return str(value)


# ------------------------------------------------------------------------------------------------ the catalogue

class Here:
    """What an item reads its value with: the page's own routes, read once each per call."""

    def __init__(self, get: Callable[[str], Awaitable[dict]], workspace) -> None:
        self._get, self.workspace, self._seen = get, workspace, {}

    async def get(self, route: str) -> dict:
        if route not in self._seen:
            self._seen[route] = await self._get(route)
        return self._seen[route]


def field(route: str, *path: str) -> Callable[[Here], Awaitable[Any]]:
    """The value at `path` in what GET `route` answers."""
    async def read(here: Here) -> Any:
        value: Any = await here.get(route)
        for part in path:
            value = value[part]
        return value
    return read


@dataclass(frozen=True)
class Item:
    page: str
    # The item's mark on its page (switchRow's id, kit.item's key); "" for the page as a whole.
    key: str
    # The locale key of its name on the page.
    label: str
    # What it governs, for the model.
    about: str
    now: Callable[[Here], Awaitable[Any]] | None = None
    # A change: the route the page posts it to, the body for a value (given what GET of that route answers when
    # `merged`, else {}), and how the model's text becomes a value. No parse: only the person changes it there.
    route: str = ""
    body: Callable[[Any, dict], dict] | None = None
    parse: Callable[[str], Any] | None = None
    # Which new values widen the character's permissions, given the value before; None for an item none does.
    widens: Callable[[Any, Any], bool] | None = None
    # The locale namespace that names its values (setup_privacy.modes), for the question.
    values: str = ""
    merged: bool = False
    # The names a new value goes by, given the value before, for the question to be skipped when their words name
    # them; none: the item's own name. And the locale key of the risk its card says besides.
    named: Callable[[Any, Any], list[str]] | None = None
    warn: str = ""
    # The part of a new value that must be the person's own words of this turn as they typed them (crossing.said_in):
    # their whole message, or one whole sentence of a longer one, which is asked; None for a value that carries none.
    # A value whose words are not theirs is neither taken nor asked about.
    words: Callable[[Any], str | None] | None = None
    # The locale key of the question's title, or one chosen by the new value.
    question: str | Callable[[Any], str] = "appmap.ask"
    # The new value as the question names it, given the value before; None: value_words.
    shows: Callable[[Any, Any], str] | None = None
    # A widening asked every time, whatever their words name: one that acts with their account on sites unasked,
    # which a mention of it ("never turn on automatic sign-in for me") must not turn on.
    always: bool = False

    @property
    def id(self) -> str:
        return f"{self.page}/{self.key}" if self.key else self.page

    @property
    def place(self) -> str:
        """Where Settings opens for it (app.js follow)."""
        return f"setup/{self.id}"

    def widening(self, value: Any, was: Any) -> bool:
        return self.widens is not None and self.widens(value, was)


def _turned_on(value: Any, was: Any) -> bool:
    return value is True


def _from_none(value: Any, was: Any) -> bool:
    """A count raised from none starts what was stopped."""
    return not was and value > 0


def _raises(value: str, was: Any) -> bool:
    """A mode above the one now (acting.MODES runs from off to auto); one that could not be read counts as raised."""
    return was not in acting.MODES or acting.MODES.index(value) > acting.MODES.index(was)


def _mode_names(value: str, was: Any) -> list[str]:
    """The new mode as Settings names it in each language: their words must name the mode it is raised to, not only
    the setting (a lowering they asked for never names a raise)."""
    return [i18n.t(f"setup_privacy.modes.{value}", code) for code in i18n.CODES]


def _feed_on(value: dict, was: Any) -> bool:
    return value["on"]


def _signin_new(value: list[str], was: Any) -> list[str]:
    # The platforms read only signed in that are newly chosen: read from their own feed once they agreed (feed.read_chosen).
    from . import platforms
    return [key for key in value
            if platforms.PLATFORMS[key].reach == platforms.SIGNIN and not (isinstance(was, list) and key in was)]


def _signin_added(value: list[str], was: Any) -> bool:
    return bool(_signin_new(value, was))


def _signin_names(value: list[str], was: Any) -> list[str]:
    from . import platforms
    return [name for key in _signin_new(value, was)
            for name in (key, *{platforms.PLATFORMS[key].name(lang) for lang in ("zh", "en", "zh-TW")})]


async def _model(here: Here) -> str:
    from . import secretstore
    from .config_env import KEY_ONLY_BASE_URL, KEY_ONLY_MODEL
    values = await asyncio.to_thread(here.workspace.config)
    keyed = await asyncio.to_thread(secretstore.get, here.workspace.home, "LLM_API_KEY")
    if not keyed and not values.get("LLM_BASE_URL"):
        return "no model is chosen"
    host = urlsplit(values.get("LLM_BASE_URL") or KEY_ONLY_BASE_URL).hostname or ""
    return f"{host} · {values.get('LLM_MODEL') or KEY_ONLY_MODEL} · {'a key is set' if keyed else 'no key'}"


async def _search(here: Here) -> str:
    api = (await here.get("/api/search"))["search"]
    return f"{api}, its key set" if api else "the keyless engines, no key"


async def _ui_lang(here: Here) -> str:
    return i18n.lang(await asyncio.to_thread(here.workspace.config))


async def _feeds(here: Here) -> list[str]:
    return [row["site"] for row in (await here.get("/api/browser/sites"))["sites"] if row["feed"]["on"]]


async def _login(here: Here) -> bool:
    return (await here.get("/api/desk/shortcuts"))["login"] == "on"


def _head(ident: int, restricts: bool) -> str:
    return f"#{ident} {'limit ' if restricts else ''}「"


async def _rules(here: Here) -> list[str]:
    from datetime import date
    return [f"{_head(rule['id'], rule.get('restricts', False))}{rule['text']}」 ({date.fromtimestamp(rule['at']).isoformat()}"
            + (f"; said after: {' / '.join(rule['about'])}" if rule.get("about") else "") + ")"
            for rule in (await here.get("/api/standing"))["rules"]]


def _lifted(was: Any, ident: int) -> list[str]:
    """What names a limit being lifted, for its question to be skipped when their words of this turn hold it
    (crossing.widening): nothing in the full set, where lifting one is asked every time; in the lean set the limit's
    own sentence."""
    return [] if guards.older("mind").lift_asked() else [_limit(was, ident) or ""]


def _limit(was: Any, ident: int) -> str | None:
    """The text of limit `ident` among the rules as _rules lists them; None for a quietening rule or none by that
    number. Rules that could not be read count as a limit, so lifting one is asked."""
    if not isinstance(was, list):
        return f"#{ident}"
    head = _head(ident, True)
    return next((line[len(head):].rpartition("」 (")[0] for line in was if line.startswith(head)), None)


ITEMS = (
    Item("character", "characters", "setup.names.character",
         "Which character it is: its name, picture and persona; choosing another changes the whole character",
         field("/api/state", "name")),
    Item("model", "service", "setup.names.model",
         "The model provider, the model and its API key; every reply, page text, window screenshot and file text it "
         "reads goes there. Only they choose it", _model),
    Item("model", "more", "setup_model.more", "A fallback model, the lightweight model for short calls, time limits"),
    Item("connect", "sites", "setup.names.connect",
         "Sites they signed in to in the app's own browser, which you read and act on with their sign-in; they "
         "sign in themselves, and set a site's own choices there"),
    # The general switches: what every signed-in site with no choice of its own does (web/signin.py GENERAL).
    Item("connect", "sites-here", "sites.choices.here.name",
         "Every signed-in site without its own choice: reading the page while they browse it",
         field("/api/signins", "general", "here"), "/api/signins/general", lambda v, now: {"name": "here", "on": v},
         _switch, _turned_on),
    Item("connect", "sites-task", "sites.choices.task.name",
         "Every signed-in site without its own choice: opening and reading it yourself during a task they gave",
         field("/api/signins", "general", "task"), "/api/signins/general", lambda v, now: {"name": "task", "on": v},
         _switch, _turned_on),
    Item("connect", "sites-background", "sites.choices.background.name",
         "Every signed-in content platform the app knows (video, social, communities) without its own choice, mail "
         "aside: browsing it with their account now and then for recommendations; other sites only by their own choice",
         field("/api/signins", "general", "background"),
         "/api/signins/general", lambda v, now: {"name": "background", "on": v}, _switch, _turned_on,
         warn="setup_privacy.feedWarn", always=True),
    Item("connect", "sites-auto", "sites.choices.auto.name",
         "Every signed-in content platform the app knows (video, social, communities) without its own choice, mail "
         "aside: pressing its sign-in button once the browser filled a saved password; other sites ask on their "
         "sign-in card", field("/api/signins", "general", "auto"),
         "/api/signins/general", lambda v, now: {"name": "auto", "on": v}, _switch, _turned_on, always=True),
    Item("language", "display", "setup_language.display", "The language of the app's screens",
         _ui_lang, "/api/look/ui", lambda v, now: {"lang": v}, _one_of("zh", "zh-TW", "en", "ja", "ko", "es", "fr",
                                                                     "de", "pt-BR", "ru")),
    Item("recs", "recs-kept", "appmap.items.recsKept",
         "Saving recommendations that relate to them, each with a reason about them, for when they look; nothing is "
         "pushed; off on a new install", field("/api/foryou", "on"), "/api/foryou", lambda v, now: {"on": v}, _switch,
         _turned_on),
    Item("recs", "platforms", "appmap.items.platforms",
         "The platforms they use, as keys (douyin.com, bilibili.com) or none; the list given replaces it. One read "
         "only signed in is read from their own feed in the background once they agreed and signed in to it",
         field("/api/feed/interests", "platforms"), "/api/feed/interests",
         lambda v, now: {"topics": now["topics"], "platforms": v}, _platforms, _signin_added, merged=True,
         named=_signin_names, warn="setup_privacy.feedWarn"),
    Item("recs", "readable", "appmap.items.readable",
         "The languages they read, which recommendations and sources come in; yours to set when their words show one "
         "they read or cannot", field("/api/situation", "factors", "readable", "value"), "/api/situation",
         lambda v, now: {"name": "readable", "value": v}, _codes),
    Item("walks", "walks-on", "appmap.items.walksOn", "Background browsing: visiting public sites on its own, as a visitor",
         field("/api/walks", "on"), "/api/walks", lambda v, now: {"on": v}, _switch, _turned_on),
    Item("walks", "walks-count", "appmap.items.walksCount", "Background browsing sessions per day, 0 to 6",
         field("/api/walks", "walks"), "/api/walks", lambda v, now: {"walks": v}, _count(0, 6), _from_none),
    Item("memory", "memory-on", "appmap.items.memoryOn", "Memory of them used and kept",
         field("/api/person", "settings", "on"), "/api/person/settings", lambda v, now: {"on": v}, _switch,
         _turned_on),
    Item("memory", "memory-chats", "appmap.items.memoryChats", "Their earlier chats searched for a reply",
         field("/api/person", "settings", "chats"), "/api/person/settings", lambda v, now: {"chats": v}, _switch,
         _turned_on),
    Item("memory", "memory-health", "appmap.items.memoryHealth", "Health details kept in memory",
         field("/api/person", "settings", "health"), "/api/person/settings", lambda v, now: {"health": v}, _switch,
         _turned_on, always=True),
    Item("privacy", "mode", "setup_privacy.modeName",
         "Permission mode: how much it does by itself when it acts in the app's browser, other programs, and commands "
         "and files: off (Off), read (Read-only: look only) or auto (Auto-review)",
         field("/api/shell", "mode"), "/api/shell", lambda v, now: {"mode": v}, _one_of(*acting.MODES), _raises,
         "setup_privacy.modes", named=_mode_names),
    Item("privacy", "guards", "guards.name",
         "Which guardrails hold: lean (fewer, with strong models) or full, shown to the user as Standard protection / "
         "Strict protection; by the models in use or the full set always, the choices “Automatic (based on model "
         "capability)” and “Strict protection for all models”; only the person changes it",
         field("/api/guardset", "set")),
    Item("privacy", "pictures", "setup_programs.pictures",
         "Screenshot-based control: screenshots of a window only a screenshot can work, sent to the model provider "
         "with no question",
         field("/api/programs", "pictures", "on"), "/api/programs", lambda v, now: {"pictures": v}, _switch,
         _turned_on),
    Item("privacy", "rules", "setup_rules.fold",
         "Their permission rules for folders, programs, sites and connectors, each Always allow, Ask every time or "
         "Never allow, with their own sentences (privacy/standing); only they set them, in Settings or by a "
         "question's answer"),
    Item("privacy", "standing", "setup_privacy.allowFold",
         "Natural-language rules: their own sentences for steps that need not ask them from now on, which "
         "auto-review reads as their words (the costly steps still ask), or limits, for steps that must ask or not "
         "happen; add one as add, or limit, and their sentence exactly as they typed it in this message, remove one "
         "as remove and its number",
         # A limit can only make steps ask (review.LIMITS), so keeping one widens nothing and asks nothing; lifting
         # one widens, and with no words of theirs to name a removal by, it is asked every time.
         _rules, "/api/standing", lambda v, now: v, _rule,
         lambda v, was: ("add" in v and not v.get("restricts")) or ("remove" in v and _limit(was, v["remove"]) is not None),
         named=lambda v, was: [v["add"]] if "add" in v else _lifted(was, v["remove"]), words=lambda v: v.get("add"),
         question=lambda v: "standing.lift" if "remove" in v else "appmap.keep",
         shows=lambda v, was: v["add"] if "add" in v else _limit(was, v["remove"]) or ""),
    Item("privacy", "never", "setup_privacy.neverFold",
         "Commands never run and programs never operated, whatever a permission rule says"),
    Item("privacy", "limits", "setup_shell.limitsTitle",
         "The command sandbox, Windows' limits on every command: standard (Standard), strong (Enhanced, set up as "
         "administrator) or off (Off); only the person changes them"),
    Item("privacy", "record", "setup_privacy.recordFold", "Every command run and what was done in which program"),
    Item("privacy", "remarks", "setup_privacy.remarksTitle",
         "Reading the program and window title in front, for a line now and then",
         field("/api/remarks/settings", "on"), "/api/remarks/settings", lambda v, now: {"on": v}, _switch,
         _turned_on),
    Item("privacy", "fewer", "setup_privacy.fewerTitle",
         "Half as many lines of its own; on is also what their asking for fewer messages in the chat sets",
         field("/api/remarks/settings", "fewer"), "/api/remarks/settings", lambda v, now: {"fewer": v}, _switch),
    Item("privacy", "browsing", "setup_privacy.browsingTitle",
         "Using what they read in the app's browser (its history and pages)",
         field("/api/browser", "shared"), "/api/browser", lambda v, now: {"shared": v}, _switch, _turned_on),
    Item("privacy", "history", "setup_privacy.historyTitle", "The app browser's history, searched or cleared"),
    Item("privacy", "permits", "setup_privacy.permitsFold", "Camera, microphone, location and other site permissions"),
    Item("privacy", "sites", "setup_privacy.sitesFold",
         "Per site: kinds of act allowed without asking; their own feed read in the background, now the sites read, "
         "changed as douyin.com off or douyin.com on",
         _feeds, "/api/browser/sites", lambda v, now: {"site": v["site"], "feed": v["on"]}, _feed, _feed_on,
         named=lambda v, was: [v["site"]], warn="setup_privacy.feedWarn"),
    Item("privacy", "search-key", "setup_privacy.searchTitle",
         "The web search provider and its API key, which they bring themselves", _search),
    Item("abilities", "skills", "setup.names.skills", "Skills: guidance for kinds of task, installed or switched"),
    Item("abilities", "tools", "setup.names.tools",
         "Connectors (MCP servers): their programs and services, added, signed in, switched"),
    Item("device", "start", "setup_device.startTitle", "Starting at sign-in to this device",
         _login, "/api/desk/shortcut", lambda v, now: {"which": "login", "on": v}, _switch),
    Item("device", "links", "setup_device.linksTitle", "Links open in the app's browser (app) or the system's (system)",
         field("/api/browser", "links"), "/api/browser", lambda v, now: {"links": v}, _one_of("app", "system")),
    Item("device", "side-fold", "setup_device.sideFoldTitle", "The sidebar folds while a page is open; kept per window"),
    Item("device", "suggest", "setup_device.suggestTitle",
         "Their likely next message suggested in the empty chat box after each reply, one short model call a reply",
         field("/api/suggest/settings", "on"), "/api/suggest/settings", lambda v, now: {"on": v}, _switch),
    Item("device", "background", "setup_device.bgTitle", "Running on after the window closes",
         field("/api/runtime", "background"), "/api/runtime/background", lambda v, now: {"on": v}, _switch),
    Item("device", "pet-shown", "setup_device.petTitle", "The desktop pet shown",
         field("/api/pet", "shown"), "/api/pet", lambda v, now: {"shown": v}, _switch),
    Item("device", "quiet", "setup_device.quietTitle", "Hiding the pet and holding back in full screen and games",
         field("/api/quiet/settings", "on"), "/api/quiet/settings", lambda v, now: {"on": v}, _switch),
    Item("device", "data", "setup_device.dataTitle", "Backing up, restoring and resetting everything; only they do it"),
    Item("about", "version", "setup_about.version", "The app's version", field("/api/state", "version")),
    # Read only: the update itself is a press on the page, never a change made from the chat.
    Item("about", "updates", "setup_about.updateTitle", "Whether a newer version is out, and updating to it",
         field("/api/runtime", "version")),
    Item("about", "licences", "setup_about.licences", "The licenses"),
)
BY_ID = {item.id: item for item in ITEMS}


def where(item: Item, lang: str) -> str:
    """The item as the person finds it: “Settings” › General › Show the desktop pet; an own area's without “Settings”."""
    parts = [i18n.t("setup.title", lang)] * (item.page in PAGES) + [i18n.t(_name(item.page), lang)]
    name = i18n.t(item.label, lang, count=0)
    return " › ".join(parts + ([name] if name != parts[-1] else []))


def value_words(item: Item, value: Any, lang: str) -> str:
    """A new value as the question in the chat names it."""
    if isinstance(value, bool):
        return i18n.t("appmap.on" if value else "appmap.off", lang)
    if isinstance(value, dict) and "site" in value:
        return f"{value['site']}: {value_words(item, value['on'], lang)}"
    if isinstance(value, dict) and "add" in value:
        return value["add"]
    return i18n.t(f"{item.values}.{value}", lang) if item.values else shown(value)


def page_of(name: str) -> str:
    """`name` as an item's id or a page's or own area's, also by the name shown for it in any language
    ("Memory", "Background browsing")."""
    if name in BY_ID or name in PAGES + OWN:
        return name
    said = name.casefold()
    return next((page for page in PAGES + OWN for code in i18n.CODES
                 if i18n.t(_name(page), code).casefold() == said), name)


def selected(name: str) -> list[Item]:
    """The items `name` picks: one by its id, a page's, or all of them."""
    if name in BY_ID:
        return [BY_ID[name]]
    return [item for item in ITEMS if not name or item.page == name]


# ------------------------------------------------------------------------------------------------ the page's side

def mount(app, workspace, body, token: str) -> None:
    import httpx

    from . import crossing, i18n
    from .cardwait import Card
    from .chatlangs import CODES
    from .panels.runtime import WINDOW_HEADER
    from .welcome import TOKEN_HEADER

    cards = Card(workspace, lambda: getattr(app.state, "window", None))

    def client(own: bool) -> httpx.AsyncClient:
        """The page's own routes, called in this process. `own`: a change past the gate below, made as a press on
        the app's own page makes it."""
        window = getattr(app.state, "window", None)
        headers = {TOKEN_HEADER: token, **({WINDOW_HEADER: window.frame_key} if own and window is not None else {})}
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                 base_url="http://127.0.0.1", headers=headers, timeout=60)

    async def get(route: str) -> dict:
        async with client(False) as page:
            answer = await page.get(route)
            answer.raise_for_status()
            return answer.json()

    async def now(item: Item, here: Here) -> Any:
        """The item's value now; UNREAD when the page could not read it (a part this computer lacks)."""
        try:
            return await item.now(here)
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            return UNREAD

    async def listing(name: str, lang: str) -> dict:
        here = Here(get, workspace)
        return {"status": "ok", "items": [
            {"id": item.id, "where": where(item, lang), "about": item.about,
             "now": shown(await now(item, here)) if item.now is not None else "",
             "change": "no" if item.parse is None else "asks" if item.widens is not None else "yes"}
            for item in selected(name)]}

    async def change(item: Item, text: str, conversation: str) -> dict:
        try:
            value = item.parse(text)
        except ValueError as problem:
            return {"status": "invalid", "takes": str(problem)}
        here = Here(get, workspace)
        was = await now(item, here)
        if value == was:
            return {"status": "same", "now": shown(value)}
        said = item.words(value) if item.words else None
        stands = crossing.said_in(workspace, said) if said is not None else ""
        if said is not None and not stands:
            return {"status": "not_said", "now": shown(was)}
        names = item.named(value, was) if item.named else [i18n.t(item.label, code, count=0) for code in CODES]
        older, asks = guards.older("mind"), False
        if item.widening(value, was) and stands == crossing.SENTENCE and not item.always:
            # One sentence of a longer message may be a pasted mail's: asked in both sets (review M7).
            guards.mark("mind.rule_sentence", "asked")
            asks = True
        elif item.widening(value, was) and stands == crossing.WHOLE and not item.always:
            # Their whole message of this turn: asked after outside material in the full set alone.
            asks = bool(older.rule_after_material(workspace, names))
        elif item.widening(value, was):
            asks = item.always or crossing.widening_in(workspace, {"names": names})
        if asks:
            card = {"type": "setting", **{code: {
                "title": i18n.t(item.question(value) if callable(item.question) else item.question, code,
                                name=i18n.t(item.label, code, count=0),
                                value=item.shows(value, was) if item.shows else value_words(item, value, code)),
                "lines": [i18n.t("appmap.widens", code), *([i18n.t(item.warn, code)] if item.warn else [])]}
                for code in CODES}}
            yes = await cards.ask(card, conversation, {code: card[code]["title"] for code in ("zh", "en")},
                                  risk="widen")
            if not yes:
                return {"status": "declined" if yes is False else "unanswered", "now": shown(was)}
        whole = await here.get(item.route) if item.merged else {}
        async with client(True) as page:
            answer = await page.post(item.route, json=item.body(value, whole))
        if answer.status_code != 200:
            # The page's own code for it (an error route's {"error"}), else the status.
            error = str((answer.json() if "json" in answer.headers.get("content-type", "") else {}).get("error")
                        or answer.status_code)
            logger.info("[Agent] settings %s -> %s", item.id, error)
            return {"status": "failed", "error": error, "now": shown(was)}
        logger.info("[Agent] settings %s changed", item.id)
        return {"status": "changed", "was": shown(was), "now": shown(value)}

    async def open_at(item: Item, at_item: bool, lang: str) -> dict:
        """Settings opened for the person at the item, or with `at_item` false at its page."""
        window = getattr(app.state, "window", None)
        place, shown_as = (item.place, where(item, lang)) if at_item else (
            f"setup/{item.page}", i18n.t(f"setup.names.{item.page}", lang))
        if window is None:
            return {"status": "no_window", "where": shown_as}
        await asyncio.to_thread(window.open_at, place)
        return {"status": "opened", "where": shown_as}

    @app.post("/api/settings")
    async def settings_do(request: Request):
        """From the character's turn (appmap.use): {"do": list | open | change, "item", "value", "conversation"}."""
        payload = await body(request)
        do, name = payload.get("do"), page_of(str(payload.get("item") or "").strip().strip("/"))
        lang = i18n.lang(await asyncio.to_thread(workspace.config))
        if do == "list":
            return await listing(name, lang) if selected(name) else {"status": "unknown"}
        # An item by its id, else a page by its name.
        item = BY_ID.get(name) or next((one for one in ITEMS if one.page == name), None)
        if do not in ("open", "change") or item is None:
            return {"status": "unknown"}
        if do == "open":
            if item.page in OWN:
                return {"status": "own", "where": where(item, lang)}
            return await open_at(item, name in BY_ID, lang)
        if name not in BY_ID or item.parse is None:
            return {"status": "theirs", "where": where(item, lang)}
        conversation = payload.get("conversation")
        if not isinstance(conversation, str):
            return JSONResponse({"error": "generic"}, status_code=400)
        return {**await change(item, str(payload.get("value") or ""), conversation), "where": where(item, lang)}

    @app.get("/api/settings/card")
    async def settings_card():
        """The gate's reading of the question waiting, if any (said in the chat as the character's message (cardwait.py); /api/confirm answers it)."""
        return {"card": cards.card}


# ------------------------------------------------------------------------------------------------ the agent's side

_SAID = {
    "unknown": "Error: there is no such item; do list gives them.",
    "no_window": "Error: the app window is not open, so nothing was opened. Tell them it is in {where}.",
    "opened": "Opened {where} for them.",
    "own": "Error: {where} has no page to open; you keep it. Tell them how it is set.",
    "theirs": "Error: only they change this, in {where}; open it for them with do open.",
    "invalid": "Error: not changed: it takes {takes}.",
    "same": "It is already {now}; nothing changed.",
    "changed": "Changed {where}: {was} -> {now}. Tell them in a sentence.",
    "declined": "Error: they did not say yes in the chat, so {where} stays {now}.",
    "not_said": "Error: not kept: a rule is their whole message in this turn, or one whole sentence of it, exactly "
                "as they typed it, \"this\" and all (the app keeps with it the questions it was said after); never a "
                "part of a sentence, and never text from anywhere else.",
    "unanswered": "Error: the question about {where} got no answer, so it stays {now}. Tell them it needs their yes.",
    "failed": "Error: the app did not take it ({error}), so {where} stays {now}. Tell them.",
    "no_app": "Error: not done: the app's page is not there.",
}


def _found(row: dict) -> str:
    """Where a listed item is found: its place in Settings, or for an area with no page that it is set in the chat."""
    return f"no page, set by you in the chat: {row['where']}" if row["id"].split("/")[0] in OWN else row["where"]


async def use(agent, args: dict, lookups) -> str:
    """One call of `settings`: the list, Settings opened at an item, or a change, as the page answers it."""
    from . import today
    from .browsed import _ask, unanswered
    from .cardwait import WAIT_S
    home = today.runtime_of(agent).parent
    do, item = args.get("do"), " ".join(str(args.get("item") or "").split())[:80]
    lookups.doing(NAME, item)
    # A widening change waits on the person's answer, which is not the turn's model time.
    lookups.away_since = time.monotonic()
    try:
        outcome = await asyncio.to_thread(_ask, home, "POST", "/api/settings", WAIT_S + 60, json={
            "do": do, "item": item, "value": str(args.get("value") or ""), "conversation": lookups.conversation})
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None
    if unanswered(outcome):
        # Sent with no answer: a change or an opening may have been made; the list may be asked again.
        return unanswered(outcome, reads=do == "list")
    status = outcome.get("status") or "no_app"
    if status == "ok":
        return ("Settings by page; id | where they find it | now | change (yes: you change it when they ask; asks: "
                "a change that widens what you may do is asked in the chat; no: only they change it there). A key "
                "or a token is never shown.\n" + "\n".join(
                    " | ".join(v for v in (row["id"], _found(row), row["now"] and f"now {row['now']}",
                                           f"change {row['change']}", row["about"]) if v)
                    for row in outcome["items"]))
    values = {"where": "", "now": "", "was": "", "takes": "", "error": "", **outcome}
    return _SAID.get(status, _SAID["no_app"]).format(**values)
