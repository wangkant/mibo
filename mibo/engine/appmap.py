"""The app's settings as the character knows them, mirroring the Settings pages item for item, and the `settings` tool
that looks one up, opens Settings at it, or changes one the person asked for, through the page's own routes, with its
Undo under the reply. A change that widens permissions is asked in the chat after outside material or when their words do
not name it; `Item.always` items are asked every time; any other is made at once, after outside material only where what
they typed asks for it. A standing rule is only their typed words; a key or token is never read, only whether set."""
from __future__ import annotations

import asyncio
import re
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from mibo import guards
from mibo.feed import today
from mibo.safety import acting, cardwait
from mibo.safety.standing import LONGEST
from mibo.store import secretstore
from mibo.text import i18n
from mibo.web import apppage, platforms
from mibo.web.apppage import unanswered

NAME = "settings"
TOOL = {"type": "function", "function": {
    "name": NAME,
    "description": (
        "The app's settings: list them, open Settings at one, or change one at once when they ask; for vague words (a "
        "cheaper model) list that item, pick one and say which. When they say a kind of step need not, or must, ask them "
        "from now on, keep their sentence: change privacy/standing."),
    "parameters": {"type": "object", "properties": {
        "do": {"type": "string", "enum": ["list", "open", "change"]},
        "item": {"type": "string", "description": "page/item as listed (device/pet-shown), or a page"},
        "value": {"type": "string", "description": "change: on, off, a value listed, or the value"}},
        "required": ["do"]}}}

# The pages of Settings, in the sidebar's order (setup.js ORDER).
PAGES = ("character", "model", "language", "privacy", "abilities", "device", "about")
# The areas the character keeps itself, with no page in Settings.
OWN = ("recs", "memory")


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
# The languages a person may read, which recs/readable takes.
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


def _keys(text: str) -> str:
    return "+".join(part.strip().title() for part in text.split("+"))


def _one_of(*choices: str) -> Callable[[str], str]:
    def parse(text: str) -> str:
        if text.strip() not in choices:
            raise ValueError(" or ".join(choices))
        return text.strip()
    return parse


def _codes(text: str) -> list[str]:
    codes = [c for c in re.split(r"[\s,，、]+", text.strip()) if c]
    if not codes or any(c not in READABLE for c in codes):
        raise ValueError("language codes from " + ", ".join(READABLE))
    return list(dict.fromkeys(codes))


def _text(text: str) -> str:
    return text.strip()


def _each(text: str) -> dict:
    name, _, said = text.strip().rpartition(" ")
    if not name.strip() or said.lower() not in ("on", "off"):
        raise ValueError("a name and on or off, as notes off")
    return {"name": name.strip(), "on": said.lower() == "on"}


def _amount(text: str) -> float:
    found = re.fullmatch(r"([\d,]*\.?\d+)\s*([km]?)", text.strip().lower())
    if found is None:
        raise ValueError("a number, as 128000 or 128k")
    return float(found[1].replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6}[found[2]]


def _window(text: str) -> str:
    return "" if text.strip().lower() == "auto" else str(int(_amount(text)))


def _month(text: str) -> dict | None:
    said = text.strip().lower()
    if said in ("off", "none"):
        return None
    number, tokens = re.subn(r"\s*tokens?$", "", said.removeprefix("$"))
    return {"kind": "tokens" if tokens else "cost", "value": _amount(number)}


def _platforms(text: str) -> list[str]:
    keys = [k for k in re.split(r"[\s,，、]+", text.strip().lower()) if k]
    if keys == ["none"]:
        return []
    if not keys or not all(platforms.known(k) for k in keys):
        raise ValueError("the platforms' keys, as douyin.com, bilibili.com, or none")
    return list(dict.fromkeys(keys))


def _topics(text: str) -> list[str]:
    names = [name for name in (part.strip() for part in re.split(r"[,，、;；\n]", text)) if name]
    if not names:
        raise ValueError("the topics, separated by commas, or none")
    return [] if [name.lower() for name in names] == ["none"] else names


def _rule(text: str) -> dict:
    verb, _, rest = text.strip().partition(" ")
    if verb == "remove" and rest.strip().isdigit():
        return {"remove": int(rest)}
    # The model's word files it: "limit" keeps a rule that can only make steps ask (safety/standing.py); their sentence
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
    if isinstance(value, dict) and "on" in value:
        return f"{value['name']} {shown(value['on'])}"
    if isinstance(value, dict) and "kind" in value:
        amount = f"{value['value']:,.2f}".rstrip("0").rstrip(".")
        return f"${amount}" if value["kind"] == "cost" else f"{amount} tokens"
    if isinstance(value, dict) and "add" in value:
        return f"a new {'limit' if value.get('restricts') else 'rule'} 「{value['add']}」"
    if isinstance(value, dict) and "remove" in value:
        return f"rule #{value['remove']} removed"
    if isinstance(value, (list, tuple)):
        return ", ".join(map(str, value)) or "none"
    return str(value) or "none"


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
class Choice:
    """One of what an item's value is picked from, as the app offers it now; `about` tells it from the others."""
    value: str
    name: str
    about: str = ""


# [own choice] The choices one answer names; the others are found by a part of their name.
CHOICES_MOST = 40


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def picked(said: str, choices: list[Choice]) -> list[Choice]:
    """The choices `said` names: the one it is, by its value or its name, else each that holds all its words."""
    words = _words(said)
    for one in choices:
        if words in (_words(one.value), _words(one.value.rpartition("/")[2]), _words(one.name)):
            return [one]
    return [one for one in choices if words and all(word in f"{one.value} {one.name}".casefold() for word in words)]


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
    # A widening asked every time, whatever their words name.
    always: bool = False
    # What its value, or the name in it, is picked from; where the app has none to offer, the value is taken as said.
    choices: Callable[[Here], Awaitable[list[Choice]]] | None = None
    # The value before in the shape of a new one, given it, where `now` says it otherwise.
    was: Callable[[Here, Any], Awaitable[Any]] | None = None
    # What a value needs to be there first: the request that adds it and the one that takes it away again on Undo; None
    # where it is there.
    adds: Callable[[Here, Any], Awaitable[tuple[tuple[str, dict], tuple[str, dict]] | None]] | None = None
    # Whether the value before can be put back as it was.
    undo: bool = True
    # The systems (sys.platform) it does something on; () for all.
    systems: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return f"{self.page}/{self.key}" if self.key else self.page

    @property
    def place(self) -> str:
        """Where Settings opens for it (app.js follow)."""
        return f"setup/{self.id}"

    def here(self) -> bool:
        return not self.systems or sys.platform in self.systems

    def widening(self, value: Any, was: Any) -> bool:
        return self.widens is not None and self.widens(value, was)


def _turned_on(value: Any, was: Any) -> bool:
    return value is True


def _raises(value: str, was: Any) -> bool:
    """A mode above the one now (acting.MODES runs from off to auto); one that could not be read counts as raised."""
    return was not in acting.MODES or acting.MODES.index(value) > acting.MODES.index(was)


def _mode_names(value: str, was: Any) -> list[str]:
    """The new mode as Settings names it in each language: their words must name the mode it is raised to, not only
    the setting (a lowering they asked for never names a raise)."""
    return [i18n.t(f"setup_privacy.modes.{value}", code) for code in i18n.CODES]


async def _model(here: Here) -> str:
    values = await asyncio.to_thread(here.workspace.config)
    keyed = await asyncio.to_thread(secretstore.get, here.workspace.home, "LLM_API_KEY")
    if not values.get("LLM_BASE_URL") or not values.get("LLM_MODEL"):
        return "no model is chosen"
    host = urlsplit(values["LLM_BASE_URL"]).hostname or ""
    return f"{host} · {values['LLM_MODEL']} · {'a key is set' if keyed else 'no key'}"


async def _replies(here: Here, value: str) -> str:
    """The model that answers in the chat; one set for the chat alone gives way to a new one, so no undo gives both back."""
    values = await asyncio.to_thread(here.workspace.config)
    main, chat = values.get("LLM_MODEL", ""), values.get("LLM_DM_MODEL", "")
    return main if chat in ("", main) else UNREAD


async def _models(here: Here) -> list[Choice]:
    """The service's models: the one in use, the last ones, those recommended, then the others, the strong list's
    first and of those the cheapest."""
    offered = await here.get("/api/modelbar/models")
    if not offered["listed"]:
        return []
    facts = offered["facts"]
    marks = {"in use": [offered["current"]], "used before": offered["recent"], "recommended": offered["good"],
             "free": offered["free"]}

    def cost(model: str) -> float:
        price = facts.get(model, {}).get("price") or [None, None]
        return float("inf") if None in price else sum(price)

    def about(model: str) -> str:
        said, price = [mark for mark, models in marks.items() if model in models], cost(model)
        if 0 < price < float("inf"):
            into, out = facts[model]["price"]
            said.append(f"${into:g} in, ${out:g} out per million tokens")
        said += [lack for fact, lack in (("tools", "calls no tools"), ("pictures", "sees no pictures"))
                 if facts.get(model, {}).get(fact) is False]
        return ", ".join(said)
    others = sorted(offered["models"], key=lambda model: (not guards.placed(model), cost(model)))
    return [Choice(model, model, about(model)) for model in dict.fromkeys(
        [offered["current"], *offered["recent"], *offered["good"], *others])]


async def _backup_models(here: Here) -> list[Choice]:
    """The models for the fallback; at a provider of its own, whose list is not read, it is taken as said."""
    if (await here.get("/api/tuning"))["values"]["LLM_FALLBACK_BASE_URL"]:
        return []
    return await _other_models(here)


async def _other_models(here: Here) -> list[Choice]:
    models = await _models(here)
    return [Choice("", "off"), *models] if models else []


def _tuned(key: str) -> dict:
    """A value of Settings' other models (panels/tuning.py): how it is read and saved."""
    return {"now": field("/api/tuning", "values", key), "route": "/api/tuning",
            "body": lambda v, now: {"values": {key: "" if v in ("off", "none") else v}}}


async def _limit_now(here: Here) -> dict | None:
    limit = (await here.get("/api/usage"))["limit"]
    return limit and {"kind": limit["kind"], "value": limit["value"]}


async def _characters(here: Here) -> list[Choice]:
    """Those there are, and the app's own that are added when one is chosen."""
    held = await here.get("/api/characters")
    own = [{"key": "custom", "name": held["custom"]["name"], "line": " ".join(held["custom"]["about"].split())[:160]}
           ] if held["custom"] else []
    return [*(Choice(row["key"], row["name"], "in use" if row["key"] == held["chosen"] else row["line"])
              for row in [*held["characters"], *own]),
            *(Choice(row["key"], row["name"], f"added when chosen: {row['line']}") for row in held["offered"])]


async def _character_added(here: Here, key: str) -> tuple[tuple[str, dict], tuple[str, dict]] | None:
    offered = {row["key"] for row in (await here.get("/api/characters"))["offered"]}
    return (("/api/characters/add", {"key": key}), ("/api/characters/remove", {"key": key})) if key in offered else None


async def _chosen(here: Here, value: str) -> str:
    return (await here.get("/api/characters"))["chosen"]


async def _skill_names(here: Here) -> list[Choice]:
    held, chinese = await here.get("/api/skills"), (await _ui_lang(here)).startswith("zh")
    return [Choice(row["name"], (chinese and row["title_zh"]) or row["title"] or row["name"], shown(row["on"]))
            for row in held["skills"]]


async def _connector_names(here: Here) -> list[Choice]:
    return [Choice(row["name"], row["name"], shown(not row["disabled"])) for row in (await here.get("/api/mcp"))["servers"]]


def _on_among(names: Callable[[Here], Awaitable[list[Choice]]]) -> dict:
    """An item that switches one of `names`: what it is picked from, those on, and one's state before."""
    async def on(here: Here) -> list[str]:
        return [one.name for one in await names(here) if one.about == "on"]

    async def was(here: Here, value: dict) -> dict:
        return {**value, "on": any(one.value == value["name"] and one.about == "on" for one in await names(here))}
    return {"now": on, "choices": names, "was": was, "parse": _each}


async def _search(here: Here) -> str:
    api = (await here.get("/api/search"))["search"]
    return f"{api}, its key set" if api else "the keyless engines, no key"


async def _phone(here: Here) -> str:
    return (await here.get("/api/phone"))["service"] or "off"


async def _ui_lang(here: Here) -> str:
    return i18n.lang(await asyncio.to_thread(here.workspace.config))


async def _login(here: Here) -> bool:
    return (await here.get("/api/desk/shortcuts"))["login"] == "on"


def _head(ident: int, restricts: bool) -> str:
    return f"#{ident} {'limit ' if restricts else ''}「"


async def _rules(here: Here) -> list[str]:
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
         "Which character you are: its name, figure and manner; another changes the whole of you from the next reply on, and "
         "one the app offers is added for it. A pack of someone else's is added first, with add_character",
         field("/api/state", "name"), "/api/character", lambda v, now: {"key": v}, _text, choices=_characters, was=_chosen,
         adds=_character_added),
    Item("model", "service", "setup.names.model",
         "The model that answers, from the next message on, one of its provider's; every reply, page text, window screenshot "
         "and file text it reads goes there. Another provider needs its key or sign-in, which only they give: open this for them",
         _model, "/api/modelbar/model", lambda v, now: {"model": v, "chat": True}, _text, choices=_models, was=_replies),
    Item("model", "plan-unasked", "setup_model.planUnasked",
         "While their ChatGPT plan is the model provider: whether memory consolidation, the sorting of recommendations and "
         "proactive messages may use it as well; only they allow it", field("/api/signin/plan", "unasked")),
    Item("model", "more", "setup_model.more", "The other models below, and the fallback model's own address and key"),
    Item("model", "fallback", "setup_model.fallback", "The model that answers when the main one fails, or off",
         parse=_text, choices=_backup_models, **_tuned("LLM_FALLBACK_MODEL")),
    Item("model", "judge", "setup_model.judge",
         "The lightweight model for short background calls, or off for the fallback or main one",
         parse=_text, choices=_other_models, **_tuned("LLM_JUDGE_MODEL")),
    Item("model", "dm", "setup_model.dm", "Another model of the same provider for the chat's replies alone, or off",
         parse=_text, choices=_other_models, **_tuned("LLM_DM_MODEL")),
    Item("model", "context-window", "setup_model.contextWindow", "The main model's window in tokens, or auto",
         parse=_window, **_tuned("CONTEXT_WINDOW")),
    Item("model", "usage-limit", "modelbar.limitSwitch",
         "The month's limit, in US dollars ($20) or tokens (5m tokens), or off; at it, background work and scheduled tasks "
         "wait", _limit_now, "/api/usage/limit", lambda v, now: {"limit": v}, _month),
    Item("language", "display", "setup_language.display", "The language of the app's screens",
         _ui_lang, "/api/look/ui", lambda v, now: {"lang": v}, _one_of("zh", "zh-TW", "en", "ja", "ko", "es", "fr",
                                                                     "de", "pt-BR", "ru")),
    Item("recs", "recs-kept", "appmap.items.recsKept",
         "Saving recommendations that relate to them, each with a reason about them, for when they look; nothing is "
         "pushed; off on a new install", field("/api/foryou", "on"), "/api/foryou", lambda v, now: {"on": v}, _switch,
         _turned_on),
    Item("recs", "topics", "appmap.items.topics",
         "The topics they want recommendations on, in their own words, separated by commas, or none; the list given "
         "replaces it", field("/api/feed/interests", "topics"), "/api/feed/interests",
         lambda v, now: {"topics": v}, _topics),
    Item("recs", "platforms", "appmap.items.platforms",
         "The platforms they use, as keys (douyin.com, bilibili.com) or none; the list given replaces it",
         field("/api/feed/interests", "platforms"), "/api/feed/interests",
         lambda v, now: {"topics": now["topics"], "platforms": v}, _platforms, merged=True),
    Item("recs", "readable", "appmap.items.readable",
         "The languages they read, which recommendations and sources come in; yours to set when their words show one "
         "they read or cannot", field("/api/situation", "factors", "readable", "value"), "/api/situation",
         lambda v, now: {"name": "readable", "value": v}, _codes),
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
         "Permission mode: how much it does by itself when it acts in other programs, their browser among them (on "
         "Windows only), and commands and files: off (Off), read (Read-only: look only) or auto (Auto-review)",
         field("/api/shell", "mode"), "/api/shell", lambda v, now: {"mode": v}, _one_of(*acting.MODES), _raises,
         "setup_privacy.modes", named=_mode_names),
    Item("privacy", "guards", "guards.name",
         "Which guardrails hold: lean (fewer, with strong models) or full, shown to the user as Standard protection / "
         "Strict protection; by the models in use or the full set always, the choices “Automatic” and “Always strict”; "
         "only the person changes it",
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
         shows=lambda v, was: v["add"] if "add" in v else _limit(was, v["remove"]) or "", undo=False),
    Item("privacy", "never", "setup_privacy.neverFold",
         "Commands never run and programs never operated, whatever a permission rule says"),
    Item("privacy", "limits", "setup_shell.limitsTitle",
         "The command sandbox, Windows' limits on every command: standard (Standard), strong (Enhanced, set up as "
         "administrator) or off (Off); only the person changes them"),
    Item("privacy", "record", "setup_privacy.recordFold", "Every command run and what was done in which program"),
    Item("privacy", "remarks", "setup_privacy.remarksTitle",
         "The desktop pet's own remarks: which program is in front is read for a line now and then while the pet is shown",
         field("/api/remarks/settings", "on"), "/api/remarks/settings", lambda v, now: {"on": v}, _switch,
         _turned_on),
    Item("privacy", "fewer", "setup_privacy.fewerTitle",
         "Half as many lines of its own; on is also what their asking for fewer messages in the chat sets",
         field("/api/remarks/settings", "fewer"), "/api/remarks/settings", lambda v, now: {"fewer": v}, _switch),
    Item("privacy", "search-key", "setup_privacy.searchTitle",
         "The web search provider and its API key, which they bring themselves", _search),
    Item("abilities", "skills", "setup.names.skills",
         "Skills: guidance for kinds of task, now those on; one is switched as its name and on or off, installed there",
         route="/api/skills", body=lambda v, now: v, **_on_among(_skill_names)),
    Item("abilities", "tools", "setup.names.tools",
         "Connectors (MCP servers): their programs and services, now those on; one is switched as its name and on or off, "
         "added and signed in there",
         route="/api/mcp", body=lambda v, now: {"server": v["name"], "disabled": not v["on"]},
         widens=lambda v, was: v["on"], named=lambda v, was: [v["name"]], **_on_among(_connector_names)),
    Item("device", "start", "setup_device.startTitle", "Starting at sign-in to this device",
         _login, "/api/desk/shortcut", lambda v, now: {"which": "login", "on": v}, _switch),
    Item("device", "summon", "setup_device.summonTitle", "The shortcut that opens the chat in a small window over any program",
         field("/api/summon", "on"), "/api/summon", lambda v, now: {"on": v}, _switch),
    Item("device", "summon-keys", "setup_device.summonKeys", "The keys of that shortcut, as Ctrl+Alt+M",
         field("/api/summon", "keys"), "/api/summon", lambda v, now: {"keys": v}, _keys),
    Item("device", "phone", "setup_device.phoneTitle",
         "Whether messages also go to their phone, and by which service (ntfy, their own Telegram bot, a WeCom or Feishu "
         "group robot): the results of scheduled tasks, each task's own choice (`phone`), and that a question waits; only "
         "they set the address", _phone),
    Item("device", "phone-only", "setup_device.phoneOnly", "Only a task's name goes to their phone, without its result",
         field("/api/phone", "titles")),
    Item("device", "background", "setup_device.bgTitle", "Running on after the window closes",
         field("/api/runtime", "background"), "/api/runtime/background", lambda v, now: {"on": v}, _switch),
    Item("device", "notify-done", "setup_device.doneTitle",
         "A system notification when a reply finishes while the app window is not in front",
         field("/api/runtime", "notifyDone"), "/api/runtime/notify", lambda v, now: {"on": v}, _switch),
    Item("device", "awake", "setup_device.awakeTitle", "Keeping the computer from sleeping while a reply or a scheduled task runs",
         field("/api/runtime", "awake"), "/api/runtime/awake", lambda v, now: {"on": v}, _switch),
    Item("device", "pet-shown", "setup_device.petTitle", "The desktop pet shown",
         field("/api/pet", "shown"), "/api/pet", lambda v, now: {"shown": v}, _switch),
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
    if value in ("", None):
        return i18n.t("appmap.none", lang)
    if isinstance(value, dict) and "on" in value:
        return f"{value['name']}: {value_words(item, value['on'], lang)}"
    if isinstance(value, dict) and "add" in value:
        return value["add"]
    return i18n.t(f"{item.values}.{value}", lang) if item.values else shown(value)


def page_of(name: str) -> str:
    """`name` as an item's id or a page's or own area's, also by the name shown for it in any language
    ("Memory", "Recommendations")."""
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


# ------------------------------------------------------------------------------------------------ the agent's side

_SAID = {
    "unknown": "Error: there is no such item; do list gives them.",
    "no_window": "Error: the app window is not open, so nothing was opened. Tell them it is in {where}.",
    "opened": "Opened {where} for them.",
    "own": "Error: {where} has no page to open; you keep it. Tell them how it is set.",
    "theirs": "Error: only they change this, in {where}; open it for them with do open.",
    "which": "Nothing changed yet: that names none, or more than one, of these. Pick the one their words mean and call again "
             "with it; ask them only where nothing fits.\n{choices}",
    "not_asked": "Error: not changed: this turn took in what they did not type (a page, a file, pasted text), and what they "
                 "typed does not ask for it. Say what you would change in your reply; it is made when they say so.",
    "invalid": "Error: not changed: it takes {takes}.",
    "not_here": "Error: {where} changes nothing on this system, so it was left as it is. Tell them.",
    "same": "It is already {now}; nothing changed.",
    "changed": "Changed {where}: {was} -> {now}. Say so in a few words{undo}.",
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
    home = today.runtime_of(agent).parent
    do, item = args.get("do"), " ".join(str(args.get("item") or "").split())[:80]
    lookups.doing(NAME, item)
    # A widening change waits on the person's answer, which is not the turn's model time.
    lookups.away_since = time.monotonic()
    try:
        outcome = await asyncio.to_thread(apppage._ask, home, "POST", "/api/settings", cardwait.WAIT_S + 60, json={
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
                    + (f"\n{row['whole']}" if row.get("whole") else "") for row in outcome["items"]))
    values = {"where": "", "now": "", "was": "", "takes": "", "error": "", "choices": "", **outcome,
              "undo": "; its Undo stands under your reply" if outcome.get("undo") else ""}
    return _SAID.get(status, _SAID["no_app"]).format(**values)
