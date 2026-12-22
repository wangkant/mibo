"""What a command will do, in plain written words made by the app from its reading: the step log line while it
runs and after, the question's lines before it runs, the reason it is refused. Never the model's own words."""
from __future__ import annotations

import os
import re
import shutil
import sys

from mibo.shell import office, scratch
from mibo.shell.acts import CODE_SIGNS, NEVER_KINDS, Act, Reading
from mibo.shell.grants import known_folders, norm
from mibo.shell.paths import names_share
from mibo.shell.read import Verdict
from mibo.system.spelling import one_path
from mibo.text import i18n

_NAMES: dict = {}
# Characters that turn text around or hide in it ("photo<RLO>gpj.exe" shows as "photoexe.jpg"): shown by code.
_HIDING = re.compile("[\u061c\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def visible(text: str) -> str:
    """Text for the card and the step log with its direction and invisible marks shown, not obeyed, and valid
    Unicode: a lone surrogate (a model's JSON can carry half an emoji, a file name half a pair) becomes U+FFFD."""
    whole = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return _HIDING.sub(lambda m: f"[U+{ord(m.group()):04X}]", whole)


# Control characters a page has no use for: all but tab, line feed and escape (which carries a program's colours).
_CONTROL = re.compile("[\x00-\x08\x0b-\x1a\x1c-\x1f\x7f]")


def printed(text: str) -> str:
    """Text a program printed as a console leaves it: a line its carriage returns wrote over keeps its last
    writing (a progress bar its last state), and no other control character."""
    lines = [next((part for part in reversed(line.split("\r")) if part), "") for line in text.split("\n")]
    return visible(_CONTROL.sub("", "\n".join(lines)))


def t(key: str, lang: str, **fill) -> str:
    """One of the step words (the locales' `steps`) in `lang`."""
    return i18n.t(f"steps.{key}", lang, **fill)


def each(make) -> dict:
    """{code: make(code)} for every interface language; the model's copy is "en"."""
    return {code: make(code) for code in i18n.CODES}


def in_each(key: str, **fill) -> dict:
    """One of the step words in every interface language."""
    return each(lambda lang: t(key, lang, **fill))


def folder_names(path: str) -> dict:
    return each(lambda lang: folder_name(path, lang))


def _known() -> dict:
    if not _NAMES:
        _NAMES.update({norm(row["path"]): row["key"] for row in known_folders()} or {"": ""})
    return _NAMES


def folder_name(path: str, lang: str) -> str:
    """A folder as the person knows it: the interface's name for Downloads or for a chat's scratch folder (scratch.py),
    else its own name. A share is named by its text alone."""
    place = one_path(os.path.normpath(path)) if names_share(path) else norm(path)
    key = _known().get(place)
    if key:
        return t(f"folders.{key}", lang)
    if os.path.dirname(os.path.dirname(place)) == norm(scratch.BASE):
        return t("scratch", lang)
    return os.path.basename(path.rstrip("\\/")) or path


def quote(text: str, lang: str) -> str:
    """`text` in the language's quotation marks (CLDR delimiters)."""
    return t("quote", lang, text=visible(text))


def shown(path: str, raw: str, lang: str) -> str:
    """One place, short: a pattern as the files it means, a folder by its name, a file by its name."""
    if raw and any(c in raw for c in "*?"):
        pattern = os.path.basename(raw.replace("/", "\\")) or raw
        if pattern.startswith("*.") and not any(c in pattern[2:] for c in "*?"):
            return t("allFiles", lang, ext=pattern[1:])
        return quote(pattern, lang)
    if os.path.isdir(path):
        return quote(folder_name(path, lang), lang)
    return quote(os.path.basename(path.rstrip("\\/")) or path, lang)


def _places(act: Act, lang: str) -> str:
    # Items from a listing before may be named by what it listed.
    places = act.listed or act.paths
    raws = act.raw or [""] * len(places)
    items = [shown(p, r, lang) for p, r in zip(places, raws + [""] * len(places))]
    items = list(dict.fromkeys(items))
    if not items:
        return t("theFiles", lang)
    if len(items) > 3:
        return t("andMore", lang, items=t("listSep", lang).join(items[:3]), count=len(items) - 3)
    return t("listSep", lang).join(items)


def _host(act: Act, lang: str) -> str:
    """The address an act reaches; one computed as it runs is said so, not shown as "?"."""
    return t("computedAddress", lang) if act.host == "?" else act.host


def program_file(act: Act) -> str:
    """The program or script file an act runs: its path when the command names one, else found on PATH."""
    if act.paths and act.name.startswith(act.paths[0]):
        return act.paths[0]
    first = act.name.split(" ")[0]
    return shutil.which(first) or "" if first else ""


def program_name(act: Act) -> str:
    """A program as people know it: the name in its file's version resource (as desk/grants.py names programs),
    else the file's own name."""
    path = program_file(act)
    return known_as(path) or os.path.basename(path or act.name.split(" ")[0])


def known_as(path: str) -> str:
    """The name in a program file's version resource, "" for a file with none."""
    if path and sys.platform == "win32" and os.path.isfile(path):
        from mibo.system.win32 import file_facts  # noqa: PLC0415 platform
        facts = file_facts(path)
        return facts.get("FileDescription") or facts.get("ProductName") or ""
    return ""


def phrase(act: Act, lang: str, form: str) -> str:
    """An act in words (`steps.acts`): "ed" once done, else while doing; "" for an act with no words of its own."""
    if act.what not in i18n.catalog("en")["steps"]["acts"]:
        return ""
    if form == "ed" and act.what == "code" and act.host == "?":
        # Read from code that names no address: whether it connected was never seen, so it is not said it did.
        return ""
    dest = ""
    if act.dest:
        dest = quote(os.path.basename(act.dest.rstrip("\\/")), lang) if act.what == "rename" else (
            quote(folder_name(act.dest, lang), lang))
    if act.what in ("net", "share", "browse", "code"):
        name = _host(act, lang) or os.path.basename(act.name.split(" ")[0])
    else:
        name = program_name(act) if act.name else ""
    return t(f"acts.{act.what}.{'ed' if form == 'ed' else 'ing'}", lang, places=_places(act, lang), dest=dest,
             name=visible(name) or t("network", lang))


def summary(reading: Reading, lang: str, form: str) -> str:
    """The step log line: what the command does, its first two acts; "Working on…" while it runs."""
    def said(acts) -> list[str]:
        return list(dict.fromkeys(p for p in (phrase(a, lang, form) for a in acts) if p))

    parts = said([a for a in reading.acts if a.what != "look" or len(reading.acts) == 1]) or said(reading.acts)
    if not parts:
        return t({"ing": "running", "ed": "ran"}.get(form, "unknown"), lang)
    # A part that cannot be read leads, so a card's title never makes a delete look like a lookup.
    if any(a.kind == "unknown" and a.what not in CODE_SIGNS and not phrase(a, lang, form) for a in reading.acts):
        parts.insert(0, t(f"unreadable.{'ed' if form == 'ed' else 'ing'}", lang))
    text = parts[0]
    if len(parts) > 1:
        # Whether the second act starts in lower case after the first is the language's (`steps.thenCase`).
        second = parts[1][:1].lower() + parts[1][1:] if t("thenCase", lang) == "lower" else parts[1]
        text = t("then", lang, first=text, next=second)
    if len(parts) > 2:
        text = t("thenMore", lang, what=text)
    return t("doing", lang, what=text) if form == "ing" else text


def size(n: int, lang: str) -> str:
    """A size in 1024 steps as Explorer shows it, with the language's unit symbols and decimal mark (`steps.units`)."""
    for unit, step in (("gb", 1 << 30), ("mb", 1 << 20), ("kb", 1 << 10)):
        if n >= step:
            return t(f"units.{unit}", lang, n=f"{n / step:.1f}".replace(".", t("units.decimal", lang)))
    return t("bytes", lang, count=n)


# What a system change points at, which its question names: a link's or a junction's target, a scheduled task's
# action, a Run key's command, a hard link's file.
POINTS = re.compile(r"""(?:-Target|-Execute|-Argument|/tr|/d)\s+("[^"]*"|'[^']*'|[^\s)]+)|"""
                    r"""\bhardlink\s+create\s+\S+\s+("[^"]*"|\S+)|\bmklink\b.*?\s("[^"]*"|\S+)\s*$|"""
                    r"""\\run(?:once)?\b.*?-Value\s+("[^"]*"|'[^']*'|[^\s)]+)""", re.I)


def points_to(command: str) -> list[str]:
    """What a command's system change points at (POINTS), as written."""
    return list(dict.fromkeys(next(g for g in m.groups() if g).strip("'\"") for m in POINTS.finditer(command)))


def card_lines(reading: Reading, verdict: Verdict, lang: str) -> list[tuple[str, str]]:
    """The question's lines, each (kind, text): each reason the command needs the person's yes, said plainly, with the
    real list of what a delete moves to the Recycle Bin and what an overwrite replaces. The kind is "delete",
    "overwrite", "undo" or the reason's own kind."""
    def card(key: str, **fill) -> str:
        return t(f"card.{key}", lang, **fill)

    def listed(names: list[str], more) -> str:
        joined = t("listSep", lang).join(names)
        return card("namesMore", names=joined) if more else joined

    lines: list[tuple[str, str]] = []

    def said() -> list[str]:
        return [text for _, text in lines]

    # A program's own file is outside the granted folders by nature; the line that runs it says enough.
    programs = {norm(program_file(a)) for a in reading.acts if a.kind == "program" and program_file(a)}
    many = len(verdict.deletes) > 3
    # Up to ten names, as VS Code's delete question lists (MAX_CONFIRM_FILES); a count the listing stopped short of
    # is said as at least that many.
    if many:
        # Many items, from a wildcard or a listing: one line with the count, the total and the first names.
        count, total = sum(d["files"] for d in verdict.deletes), sum(d["bytes"] for d in verdict.deletes)
        least = any(d.get("more") for d in verdict.deletes)
        names = [os.path.basename(d["path"].rstrip("\\/")) for d in verdict.deletes[:10]]
        lines.append(("delete", card("binManyLeast" if least else "binMany", items=len(verdict.deletes), count=count,
                                     size=size(total, lang), names=listed(names, len(verdict.deletes) > 10))))
    for item in verdict.deletes:
        name = quote(os.path.basename(item["path"].rstrip("\\/")), lang)
        more = item["files"] > len(item["names"][:10]) or item.get("more")
        if not many and os.path.isdir(item["path"]) and not os.path.islink(item["path"]):
            if item["files"] == 0 and item["folders"] == 0 and not item.get("more"):
                lines.append(("delete", card("binEmptyFolder", name=name)))
            else:
                lines.append(("delete", card("binFolderLeast" if item.get("more") else "binFolder", name=name,
                                             count=item["files"], size=size(item["bytes"], lang),
                                             names=listed(item["names"][:10], more))))
        elif not many:
            lines.append(("delete", card("binItem", name=name, size=size(item["bytes"], lang))))
        if item.get("links"):
            lines.append(("delete", card("links", count=len(item["links"]))))
    if verdict.deletes and any(a.bounded for a in verdict.reasons):
        # A delete that takes some of what is listed (a filter, -Include): the list is all it could take.
        lines.append(("delete", card("filtered")))
    if verdict.overwrites:
        lines.append(("overwrite", card("replaces", names=t("listSep", lang).join(
            os.path.basename(p) for p in verdict.overwrites[:6]))))
    for act in verdict.reasons:
        line, kind = "", act.kind
        if act.kind == "delete" and not verdict.deletes:
            line = card("binUnlisted", places=_places(act, lang))
        elif act.kind == "overwrite" and not verdict.overwrites:
            line = card("replacesOne", places=_places(act, lang))
        elif act.kind == "outside":
            where = act.paths[0] if act.paths else (act.host or "")
            if act.paths and norm(where) in programs:
                continue
            if act.what == "clipboard":
                line = card("clipboard")
            else:
                line = card("outsideWrite" if act.write else "outsideRead", where=where)
        elif act.kind == "move_out":
            line = card("moveOut", name=quote(folder_name(act.dest, lang), lang))
        elif act.kind == "network":
            host = _host(act, lang) or t("network", lang)
            line = card("browse" if act.what == "browse" else "codeNet" if act.what == "code" else
                        "sends" if act.sends else "fetches", host=host)
            if act.paths:
                line = card("savedAs", line=line, places=_places(act, lang))
        elif act.kind == "install":
            line = card("install", name=act.name)
        elif act.what == "runs_later":
            line = card("runsLater", places=_places(act, lang))
        elif act.what == "system":
            line = card("system", name=act.name or act.why)
            aims = points_to(reading.command)
            if aims and line not in said():
                lines.append((kind, line))
                line = card("pointsTo", aims=t("listSep", lang).join(aims))
        elif act.kind == "program":
            line = card({"new_runnable": "newRunnable", "inline": "inline", "project_file": "projectFile",
                         "written": "written", "env": "env", "stop": "stop", "script": "script"}.get(act.what, "program"),
                        name=act.name)
        elif act.what == "setting":
            line = card("setting", name=act.name)
        elif act.what == "unresolved":
            line = card("unresolved")
        elif act.what == "unread_run":
            line = card("unreadRun")
        elif act.what == "pieces":
            line = card("pieces")
        elif act.what == "read_outside":
            line = card("readOutside")
        elif act.what == "git_code":
            line = card("gitCode", name=act.name)
        elif act.what == "started":
            line = card("started")
        elif act.what == "unparsed":
            line = card("unparsed")
        elif act.what == "from_outside":
            line = card("fromOutside")
        elif act.kind == "unknown":
            line = card("unknown")
        if line and line not in said():
            lines.append((kind, line))
    if any(a.kind in ("program", "install") or (a.kind == "unknown" and a.what != "from_outside")
           for a in verdict.reasons):
        # As with Claude Code's checkpoints: undo puts files back, not what a program the command runs does.
        lines.append(("undo", card("undoFilesOnly")))
    return lines


# The kinds of step that are never run, each with its reason (`steps.refused`) and its label when the refused part has
# no phrase of its own (`steps.refusedPart`).
REFUSED = ("elevate", "system", "secrets", "app", "hidden", "shutdown", "downloaded")
# Refusals named by what they are rather than by their kind.
REFUSED_WHAT = ("app", "downloaded")


def refused_said(reading: Reading, verdict: Verdict, lang: str) -> str:
    """The step's label for a refused command: the part that was refused, not the harmless part beside it."""
    touched = {norm(p) for a in verdict.reasons for p in a.paths}
    parts = []
    for act in reading.acts:
        if act.kind in NEVER_KINDS:
            parts.append(phrase(act, lang, "card") or t(f"refusedPart.{act.kind}", lang))
        elif touched & {norm(p) for p in act.paths + ([act.dest] if act.dest else [])}:
            parts.append(phrase(act, lang, "card"))
    parts += [t(f"refusedPart.{a.what if a.what in REFUSED_WHAT else a.kind}", lang)
              for a in verdict.reasons if not parts and (a.kind in REFUSED or a.what in REFUSED_WHAT)]
    parts = list(dict.fromkeys(p for p in parts if p))
    return t("partSep", lang).join(parts[:2]) or summary(reading, lang, "card")


def refused(verdict: Verdict, lang: str) -> str:
    """Why a command is never run, in a sentence: a Never allow row of the person's (safety/rules.py) in the locales' words."""
    if any(a.kind == "rule" for a in verdict.reasons):
        return i18n.t("setup_rules.refused", lang)
    keys = list(dict.fromkeys(a.what if a.what in REFUSED_WHAT else a.kind for a in verdict.reasons
                              if a.kind in REFUSED or a.what in REFUSED_WHAT))
    said = [t(f"refused.{k}", lang) for k in keys if k in REFUSED] or [t("refusedOutside", lang)]
    return t("refusedSentence", lang, why=t("refusedJoin", lang).join(said))


def file_doing(op: str, args: dict, lang: str, done: bool = False) -> str:
    """The waiting row's words for a file tool before it is judged (and the step's words when nothing better
    came back): Reading “a.txt”."""
    form = "ed" if done else "ing"
    if op in ("move", "delete"):
        return t(f"file.{'copy' if op == 'move' and args.get('copy') else op}.{form}", lang,
                 count=len(args.get("moves") or args.get("paths") or []))
    if op == "write" and os.path.splitext(str(args.get("path") or "").strip())[1].lower() in office.KINDS:
        # A Word, Excel or PowerPoint file is made from the model's text, not written as it is.
        op = "make"
    if op not in ("read", "list", "search", "write", "make", "edit", "open"):
        return t(f"file.other.{form}", lang)
    raw = str(args.get("path") or "").strip().rstrip("\\/")
    name = quote(os.path.basename(raw) or raw, lang) if raw else (
        quote(folder_name(str(args["folder"]), lang), lang) if args.get("folder") else t("file.here", lang))
    return t(f"file.{op}.{form}", lang, name=name, text=quote(str(args.get("text") or ""), lang))


def away_title(shares: list[str], op: str, args: dict, lang: str) -> str:
    """The question's title before a call reaches another computer's share: each share, then what is done there."""
    hosts = dict.fromkeys(re.split(r"[\\/]+", share.strip("\\/"))[0] for share in shares)
    first = t("listSep", lang).join(t("acts.share.ing", lang, name=visible(host)) for host in hosts)
    then = file_doing(op, args, lang)
    return t("then", lang, first=first, next=then[:1].lower() + then[1:] if t("thenCase", lang) == "lower" else then)


def move_said(moves: list[dict], copy: bool, lang: str) -> str:
    """The step's words for a move: Renamed “a.txt” to “b.txt”, Moved 3 items to “Pictures”, “Documents”."""
    first = moves[0]
    if len(moves) == 1 and not copy and os.path.dirname(first["from"]).lower() == os.path.dirname(first["to"]).lower():
        return t("renamed", lang, old=quote(os.path.basename(first["from"]), lang),
                 new=quote(os.path.basename(first["to"]), lang))
    places = t("listSep", lang).join(dict.fromkeys(quote(os.path.basename(os.path.dirname(m["to"])), lang) for m in moves))
    return t("copiedTo" if copy else "movedTo", lang, count=len(moves), places=places)


def move_told(moves: list[dict], copy: bool) -> str:
    """A move for the later turns' model, with what "put them back" needs: the folders it was from and to and, for up to
    three items, their names: Renamed “a.txt” to “b.txt” in “Trip”; Moved 40 items from “Trip” to “Lake”, renamed."""
    def named(path: str) -> str:
        return quote(os.path.basename(path) or path, "en")

    def folders(key: str) -> str:
        return ", ".join(dict.fromkeys(named(os.path.dirname(m[key])) for m in moves))
    stays = all(os.path.dirname(m["from"]).lower() == os.path.dirname(m["to"]).lower() for m in moves)
    new = [os.path.basename(m["from"]) != os.path.basename(m["to"]) for m in moves]
    what, few = "Copied" if copy else "Renamed" if stays else "Moved", len(moves) <= 3
    items = ", ".join(named(m["from"]) + (f" {'to' if what == 'Renamed' else 'as'} {named(m['to'])}" if other else "")
                      for m, other in zip(moves, new)) if few else f"{len(moves)} items"
    return (f"{what} {items} " + (f"in {folders('to')}" if stays else f"from {folders('from')} to {folders('to')}")
            + (", renamed" if any(new) and not few and what != "Renamed" else ""))


def folder_card(folder: str, lang: str, write: bool, turn_on: bool) -> dict:
    """The question that grants a folder, to read only or, when the step changes something there, to change in;
    with `turn_on` the same yes also turns on commands and files, the first time. No folder: it only turns them
    on."""
    if not folder:
        title = t("folderCard.turnOn" if sys.platform == "win32" else "folderCard.turnOnFiles", lang)
    else:
        title = t(f"folderCard.{'write' if write else 'read'}", lang, name=quote(folder_name(folder, lang), lang))
    lines = [t("folderCard.note", lang, settings=i18n.t("setup.title", lang), page=i18n.t("setup.names.privacy", lang))]
    if turn_on:
        lines.append(t("folderCard.mode", lang, setting=i18n.t("setup_privacy.modeName", lang),
                       value=i18n.t("setup_privacy.modes.auto", lang)))
    return {"title": title, "lines": lines}
