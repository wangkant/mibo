"""What a scheduled task did in the run its person watched, which is all its later runs may do: each act by its place, what
it was and to whom, made by code from what the gates were given and never by a model, and whether an act of a later run is
one of them. What it writes may differ, a quantity and a date in a name. An act that is asked every time (`asks`: a
payment, a deletion for good, an account, access, an Ask every time row or a limit of theirs) is told and never kept."""
from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata

from mibo.safety import crossing
from mibo.safety.reviewfloor import _fold
from mibo.system.spelling import one_path
from mibo.text import i18n

# The changes to files a place tells whole, by what the reader calls them (shell/files.py, pssort.py, bashfiles.py): the
# undo under the reply gives each back.
_FILES = frozenset({"write", "append", "mkdir", "newfile", "empty", "overwrite", "move", "copy", "rename", "delete"})
# Those that act on what is there, which a pattern may name.
_TAKES = frozenset({"move", "copy", "rename", "delete"})
# A year, a day or a day and its time, as names of files and folders write it.
_DATE = re.compile(r"(?<!\d)(?:19|20)\d\d(?:[-_. /\\年](?:1[0-2]|0?[1-9])(?:[-_. /\\月](?:3[01]|[12]\d|0?[1-9]))?|"
                   r"(?:1[0-2]|0[1-9])(?:3[01]|[12]\d|0[1-9])|[-_. ]?W[0-5]\d)?[月日]?"
                   r"(?:[-_ T][0-2]\d[-_.:]?[0-5]\d(?:[-_.:]?[0-5]\d)?(?:Z|[-+]\d\d:?\d\d)?)?(?!\d)")
# A time of day, or a quantity as a field writes one; and a number as a sentence writes it.
_TIME = r"\d{1,2}:\d\d(?::\d\d)?"
_AMOUNT = re.compile(rf"{_TIME}|[-+]?\d{{1,4}}(?:[.,]\d+)?%?")
_NUMBER = re.compile(r"(?<![0-9a-z_.,])\d+(?:[.,]\d+)?%?(?![0-9a-z_])")
# One token of the marks an id, an enum, a path or an address is written in, and a list of them.
_NAMING = re.compile(r"[\w.:/\\@#+=~%&?-]+(?:\s*[,;]\s*[\w.:/\\@#+=~%&?-]+)*", re.ASCII)
# A field that names a thing by its number (chat_id, issue_number).
_IDS = re.compile(r"(?:^|_)(?:ids?|numbers?)$|[a-z](?:I[Dd]s?|Numbers?)$")
# A few words with no mark of a sentence, as a person's, a list's or a title's name is written [own choice].
_NAME = re.compile(r"[^\W\d_]+(?:[ .'’·-]{1,2}[^\W\d_]+){0,4}")
# A number from here on is taken for an id or a telephone number, not a quantity [own choice].
_LONG = 100_000
SHOWN = 60


def _dated(text: str) -> str:
    return _DATE.sub("{date}", text)


def _button(text: str) -> str:
    """A control's name, its counts aside ("Post (3)")."""
    return " ".join(re.sub(r"\d+", "#", _fold(text)).split())


def _plain(text: str) -> str:
    """On one line, without the characters that do not show."""
    return "".join(c for c in " ".join(str(text or "").split()) if unicodedata.category(c) != "Cf")


def _clip(text: str) -> str:
    return text if len(text) <= SHOWN else text[:SHOWN - 1] + "…"


# ---- the acts, one builder a gate

def page(does: str, host: str, button: str, to: str, fields, request: str, url: str = "") -> dict:
    """One act on a page: a "press" that sends, a file given to it ("upload"), its own question answered ("dialog"); with the
    form's `fields` it sends, (name, value) each, sorted as a tool's arguments are. Where anyone makes pages the one at `url`
    goes with it (`adds`)."""
    return {"area": "browser", "does": does, "place": host.lower(), "act": _plain(button),
            "to": [_plain(to)] if to.strip() else [], **_sorted(list(fields), request),
            **({"adds": [f"page: {crossing.place_of(url)}"]} if crossing.others_pages(host.lower()) else {})}


def tool(server: str, name: str, fp: str, arguments: dict, request: str, reads: bool) -> dict:
    """One call of a connector's tool."""
    deed = {"area": "tools", "does": "read" if reads else "tool", "place": server, "act": name, "to": []}
    return deed if reads else {**deed, "fp": fp, **_sorted(_leaves(arguments), request)}


def _own(key: str, text: str) -> bool:
    """A quantity, a day or a time, by how it is written: each run's own."""
    return not _IDS.search(key) and bool(_dated(text) == "{date}" or _AMOUNT.fullmatch(text))


def _sorted(given: list[tuple[str, object]], request: str) -> dict:
    """What an act is given, by name (`given`, in the run alone: `kept`): what says where it goes or how (`set`: an id, an
    address, a name or a number they said in `request`, a name beside longer words, a choice), and the names of the fields
    that hold its words (`free`)."""
    said, held, free = " ".join(_fold(request).split()), {}, {}
    # The numbers they said, days and times aside: "post it to chat 4711".
    numbers = set(_NUMBER.findall(re.sub(_TIME, " ", _dated(said))))
    for key, value in given:
        text = " ".join(str(value).split())
        number = isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < _LONG and not _IDS.search(key)
        if value is None or not text or ((number or _own(key, text)) and text not in numbers):
            continue
        # A page's text box, which has no name here, holds words unless they are an address alone.
        names = _NAMING.fullmatch(text) and (key or "@" in text or "://" in text)
        if not isinstance(value, str) or names or " ".join(_fold(text).split()) in said:
            held.setdefault(key, []).append(text)
        else:
            free.setdefault(key, []).append(text)
    every = {**held, **{key: held.get(key, []) + texts for key, texts in free.items()}}
    size = {key: sum(map(len, texts)) for key, texts in free.items()}
    for key, texts in list(free.items()):
        # Whom it goes to, by a name nobody typed: the longest of its fields is what it says.
        if key and len(free) > 1 and (size[key] < max(size.values()) or list(size.values()).count(size[key]) > 1) and all(
                map(_NAME.fullmatch, texts)):
            held[key] = held.get(key, []) + texts
            del free[key]
    return {"set": held, "free": sorted(free), "given": every}


def _leaves(value, key: str = "") -> list[tuple[str, object]]:
    """Every value of a call's arguments with the names that lead to it."""
    if isinstance(value, dict):
        return [leaf for name, inner in value.items() for leaf in _leaves(inner, f"{key}.{name}".lstrip("."))]
    if isinstance(value, list):
        return [leaf for inner in value for leaf in _leaves(inner, key)]
    return [(key, value)]


def command(read_, cwd: str, code: str) -> list[dict]:
    """What a command or a file tool changes (`read_`, a shell Reading): files by the folder they are in, one that was there
    and is written, and a folder made, by its name too, a folder moved, copied or deleted by itself; anything else a command
    does by the whole command, its folder and the `code` it runs. [] for one that only reads."""
    acts = [a for a in read_.acts if a.kind != "read" or a.write or a.what == "open"]
    files = [a for a in acts if a.kind != "command"]
    if not acts:
        return []
    if not files or any(a.kind not in ("change", "overwrite", "delete") or a.what not in _FILES or a.unresolved
                        or a.dest_unresolved or not a.paths or (a.wild and a.what not in _TAKES) for a in files):
        return [{"area": "commands", "does": "run", "place": cwd, "act": " ".join(read_.command.split()), "to": [], "code": code}]
    out = []
    for act in files:
        does = act.what if act.what in ("move", "copy", "rename", "mkdir") else "recycle" if act.kind == "delete" else (
            "replace" if act.kind == "overwrite" else "create")
        to = [_landed(act)] if does in ("move", "copy") else []
        for path in act.paths:
            # A pattern's path is the folder it looks in.
            folder, name = (path, "") if act.wild else os.path.split(path.rstrip("\\/"))
            there, takes = act.what == "append" and os.path.exists(path), does in ("move", "copy", "recycle")
            out.append({"area": "commands", "does": "replace" if there else does, "place": folder,
                        "act": name if does in ("create", "replace", "mkdir") or (takes and os.path.isdir(path)) else "", "to": to})
    return out


def _landed(act) -> str:
    """The folder a move or a copy puts its files in: its destination, or the folder of one that is a file's new name."""
    dest = act.dest.rstrip("\\/")
    named = len(act.paths) == 1 and not os.path.isdir(dest) and os.path.splitext(dest)[1] and os.path.splitext(act.paths[0])[1]
    return os.path.dirname(dest) if named else dest


def window(where: str, control: str, fields, request: str, chat: str = "") -> dict:
    """One act in another program's window ("Program — title"): the `chat` or the document its title names is whom it is for, or
    the one named over its message box where the title names none."""
    program, _, title = where.partition(" — ")
    return {"area": "programs", "does": "window", "place": program, "act": _plain(control), "to": [_plain(chat or title)] if chat or title else [],
            **_sorted(list(fields), request)}


def started(program: str) -> dict:
    """A program opened that was not."""
    return {"area": "programs", "does": "open", "place": program, "act": "", "to": []}


# ---- one of them, or not

def _path(text: str) -> str:
    return _dated(one_path(text))


def _same(deed: dict) -> str:
    """The act as two of them are compared: a control's counts and the dates in names aside."""
    does, act = deed["does"], deed["act"]
    if deed["area"] == "commands":
        # One folder itself is not the files in it.
        itself = bool(act) and does not in ("create", "run")
        parts = [_named(deed) if itself else _path(deed["place"]), itself, _dated(act) if does == "run" else "",
                 sorted(map(_path, deed["to"])), deed.get("code", "")]
    elif deed["area"] == "tools":
        parts = [deed["place"], act, deed.get("fp", "")]
    else:
        parts = [_fold(deed["place"]), _button(act), sorted(_dated(_fold(one)) for one in deed["to"]),
                 sorted(map(_path, deed.get("files", [])))]
    return json.dumps([deed["area"], does, *parts], ensure_ascii=False)


def _named(deed: dict) -> str:
    return _path(os.path.join(deed["place"], deed["act"]))


def _covers(kept: dict, deed: dict) -> bool:
    if deed["does"] == "replace" and kept["does"] == "create":
        # The file it made then is the one it writes again.
        return _named(kept) == _named(deed)
    if deed["does"] == "mkdir" and kept["does"] in ("create", "move", "copy"):
        # The folder it put files in then, made for another day.
        return _named(deed) in map(_path, kept["to"] or [kept["place"]])
    if _same(kept) != _same(deed):
        return False
    given = deed.get("given", {})

    def holds(key: str, values: list[str]) -> bool:
        if key in kept["set"]:
            return set(map(_dated, values)) <= set(map(_dated, kept["set"][key]))
        # Words again, never an address alone; a field it had none of then says something they did not see, but for a quantity
        # that happens to stand in their request too.
        return all(_own(key, v) for v in values) or (
            key in kept["free"] and not any(_NAMING.fullmatch(v) and ("@" in v or "://" in v) for v in values))
    # One left out may stand for anything.
    return set(kept.get("set", {})) <= set(given) and all(holds(key, values) for key, values in given.items())


def covers(kept: list[dict], deeds: list[dict]) -> bool:
    """Whether each of `deeds` is one of the acts `kept`."""
    return all(any(_covers(one, deed) for one in kept) for deed in deeds)


def adds_as_then(kept: list[dict], deed: dict) -> bool:
    """Whether what goes with an act that stands and is on no card (`adds`: a name the page's script gives, the page itself where
    anyone makes pages) went with it in the run they watched. An act that differs in that alone is judged as any other."""
    then = {_dated(one) for act in kept if _covers(act, deed) for one in act.get("adds", ())}
    return then.issuperset(map(_dated, deed.get("adds", ())))


def beyond(kept: list[dict], deeds: list[dict], lang: str) -> list[str]:
    """Those of `deeds` that are none of the acts `kept`, in words: one whose script or tool is another since says so."""
    def bare(deed: dict) -> dict:
        return {key: value for key, value in deed.items() if key not in ("code", "fp")}
    return [i18n.t("schedulechat.altered", lang, act=said(deed, lang)) if covers(list(map(bare, kept)), [bare(deed)])
            else said(deed, lang) for deed in deeds if not covers(kept, [deed])]


def kept(deeds: list[dict]) -> list[dict]:
    """The acts of a run as they are kept, each once and without what it wrote; one asked every time apart from the same act
    let through."""
    deeds = [{key: value for key, value in deed.items() if key != "given"} for deed in deeds]
    return list({(_same(d), d["act"] if d["does"] == "create" else "", json.dumps([d.get("set"), d.get("adds")], sort_keys=True,
                                                                                  ensure_ascii=False), bool(d.get("asks"))): d for d in deeds}.values())


def seal(*parts) -> str:
    """What a card showed, in short, so that a press on it stands for that and nothing else."""
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode("utf-8", "surrogatepass")).hexdigest()[:16]


# ---- in words

def said(deed: dict, lang: str) -> str:
    """The act for the person, in the app's words."""
    join, clip = i18n.t("panels.listJoin", lang).join, str if deed["area"] == "commands" else _clip
    to = join(map(clip, whom(deed)))
    act = join(map(os.path.basename, deed["files"])) if deed.get("files") else clip(deed["act"])
    key = deed["does"] + ("To" if to and deed["area"] != "commands" else "")
    place = os.path.join(deed["place"], act) if act and deed["does"] in ("move", "copy", "recycle") else deed["place"]
    return i18n.t(f"schedulechat.deeds.{key}", lang, place=place, act=act, to=to)


def told(deed: dict) -> str:
    """The act for a model, in English."""
    return said(deed, "en") + "".join(f", {key or 'the text'} in your words" for key in deed.get("free", []))


def lines(deeds: list[dict], lang: str) -> list[dict]:
    """The acts of a run for the page: {"text", "asks"}, each line once."""
    return [{"text": text, "asks": asks} for text, asks in dict.fromkeys((said(d, lang), bool(d.get("asks"))) for d in deeds)]


def whom(deed: dict) -> list[str]:
    """What the act says of where it goes: in one they watched, given by them."""
    return [*deed["to"], *(value for values in deed.get("set", {}).values() for value in values)]


def asked_each(deeds: list[dict]) -> list[dict]:
    """The acts, marked as ones that are asked every time."""
    return [{**deed, "asks": True} for deed in deeds]
