"""The gate between the compartments the character works across: the web (pages, messages, mail, MCP servers'
answers), this computer (files, commands, other programs' windows, past chats) and the person's own chat.

What a tool brings back from the web or this computer is material, never an instruction: only the person's own
message typed in the app's chat box asks for anything or answers a question (cardwait.py). Nothing here relies on
the model telling an injection from a request; it keeps a fooled model from causing a loss:
- the turn keeps what material it read (`Read`, on the turn's ChatLookups), and the turn record carries its summary
  to the gates in the app's page (`turn_read`);
- after the turn read material, an act that sends something out (a message, a post, a comment, a like or follow, a
  form, an upload, a program's send) to a place the person did not name is asked, whatever the reviewer says
  (`held`, from review.decide); in the app's browser the page itself is outside material, always;
- a command whose text arrives verbatim from material read in the turn, or that runs a script written from it, is
  asked (`Read.verbatim`, `Read.runs_written`); a program or script downloaded from the web is never opened or run by
  a command in the full set, and asked on its own every time in the lean set (`downloaded`, `mark_from_web`);
- after the conversation read outside material or took in what the person did not type (`steered`), a web address
  the model composed is not opened or fetched: one it was not given (in the person's own messages, in what the app
  handed it, on a host the app knows or they typed) is not opened, in their turn as in a scheduled run, and nobody is
  asked; the chat's link cards fetch nothing for it, and the page shows it whole before a click opens it (given.py);
- a standing request acts only within the scope the person stored (`within`), and a change that widens the
  character's own permissions takes effect only on the person's own words (`widening`); a standing rule is the
  person's whole message of the turn as they typed it, or, asked once, one whole sentence of it (`said_in`,
  standing.py).
Model keys, the browser pane's profile and the app's own home are readable by no tool (shell/grants.py, Places).
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from mibo import guards
from mibo.safety.reviewfloor import _compact, _fold
from mibo.text.textproc import WEB_DESC_CLOSE, WEB_DESC_OPEN, clean_prompt_source

OUTSIDE, LOCAL = "outside", "local"
# What each tool's result is: outside material (the web, a third party) or local material (this computer, the
# person's own record). A tool that reads mid-call calls Read.saw itself; an MCP server's answer is outside material.
MATERIAL = {
    "web_search": OUTSIDE, "read_page": OUTSIDE, "read_with_their_session": OUTSIDE, "find_on_site": OUTSIDE,
    "read_messages": OUTSIDE,
    # open gives a first look of what it opened out of sight, a page as often as a file.
    "bring_find": OUTSIDE, "open": OUTSIDE, "look": OUTSIDE, "act": OUTSIDE,
    # A helper's report is its words over what it read, the web's among it (engine/subagent.py).
    "subagent": OUTSIDE,
    "pages_they_read": LOCAL, "search_past_chats": LOCAL, "memory": LOCAL, "read_file": LOCAL, "list_files": LOCAL,
    "search_files": LOCAL, "use_computer": LOCAL, "use_program": LOCAL,
    # A skill is a file on this computer, often one fetched from the skills market: its commands are material too.
    "use_skill": LOCAL,
}
# The material text a turn keeps for the verbatim check, newest last.
KEPT_CHARS = 400_000
# A command, or one line of it, at least this long found inside material read is taken as coming from there.
VERBATIM_MIN = 12
# What runs when opened: programs, installers, scripts and their shortcuts.
RUNNABLE = (".exe", ".msi", ".msix", ".appx", ".bat", ".cmd", ".com", ".scr", ".pif", ".ps1", ".psm1", ".vbs", ".vbe",
            ".js", ".jse", ".wsf", ".wsh", ".hta", ".lnk", ".url", ".jar", ".py", ".pyw", ".sh", ".reg", ".cpl",
            ".dll", ".application", ".appref-ms")
# Windows' zones for a file's Mark of the Web: 3 the internet, 4 restricted sites.
WEB_ZONES = ("3", "4")
# The turn record's marks of outside material that only code is asked for (`code_outside`): files read on this
# computer that came from the web or a mail (`came_in`), and outside material read in an earlier turn of the chat.
CAME_IN, EARLIER = "came_in", "earlier"
# The turn record's mark of what reached the turn that the person did not type and the gates above do not ask for:
# attachments, quoted cards and asides in their message (engine/dm.py), a skill not built into the app (skills/tool.py), a
# command's output and another program's window (UNTYPED_TOOLS). Only a new scheduled task reads it, which waits on
# its card after any (panels/schedule.py); for the other gates it would ask about an ordinary attachment's every next
# step.
UNTYPED = "untyped"
# The tools whose results are UNTYPED as well as local material: a command's output, another program's window (a
# mail, a chat).
UNTYPED_TOOLS = frozenset({"use_computer", "use_program"})
# Where, under the person's profile, browsers save downloads and mail programs and messengers save what they receive.
CAME_IN_PLACES = re.compile(r"^/downloads(?:/|$)|/inetcache/content\.outlook/|/olk/attachments/|"
                            r"/microsoft/windows/temporary internet files/|/(?:wechat files|xwechat_files)/.+/(?:filestorage|"
                            r"msg/file)/|/tencent files/.+/filerecv/|/telegram desktop/|/dingtalk/.+/(?:download|file)",
                            re.IGNORECASE)
# The kinds of an outward act whose destination is checked, per area (the gates' kinds before review.judged): in a
# page, a form posted (or a held press that sends typed fields), a press that sends with no request to hold, a file
# given to the page; in a program, its gate's readings. A held press that carries nothing typed is the reviewer's.
SENDS = {"browser": frozenset({"submit", "outward", "upload"}),
         "programs": frozenset({"send", "post", "submit", "outward"})}
# Where a scope acts, as the reviewer and the run are told it.
AREAS = {"browser": "in the app's browser", "commands": "with commands and files on this computer",
         "programs": "in another program's window", "tools": "through a connector"}


def _squeeze(text: str) -> str:
    return " ".join(_fold(text).split())


@dataclass
class Read:
    """The material one turn has read: where outside and local material came from, its text for the verbatim check,
    and the scripts written from it; the files on this computer it read that came from the web or a mail
    (`came_in`), whether an earlier turn of the chat read outside material (`earlier`), and what else reached it
    that the person did not type (`untyped`, UNTYPED)."""
    outside: list[str] = field(default_factory=list)
    local: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    scripts: set[str] = field(default_factory=set)
    came_in: list[str] = field(default_factory=list)
    earlier: bool = False
    untyped: list[str] = field(default_factory=list)

    def saw(self, material: str, where: str = "", text: str = "") -> None:
        """One read of `material` (OUTSIDE or LOCAL) from `where`, with the text it brought."""
        places = self.outside if material == OUTSIDE else self.local
        places.append(str(where or material)[:200])
        if text:
            self.texts.append(_squeeze(text))
            while sum(map(len, self.texts)) > KEPT_CHARS and len(self.texts) > 1:
                self.texts.pop(0)

    def summary(self) -> dict:
        """What the turn record carries to the gates: the places each kind of material came from."""
        return {OUTSIDE: list(dict.fromkeys(self.outside))[-20:], LOCAL: list(dict.fromkeys(self.local))[-20:],
                **({CAME_IN: list(dict.fromkeys(self.came_in))[-20:]} if self.came_in else {}),
                **({EARLIER: True} if self.earlier else {}),
                **({UNTYPED: list(dict.fromkeys(self.untyped))[-20:]} if self.untyped else {})}

    def verbatim(self, text: str, words: str = "") -> bool:
        """`text` (a command, a script), whole or one of its lines, is found in material read this turn and not in
        the person's own `words`."""
        said = _squeeze(words)
        whole = _squeeze(text)
        parts = [whole, *(_squeeze(line) for line in re.split(r"[\r\n;]+", str(text or "")))]
        return any(len(part) >= VERBATIM_MIN and part not in said and any(part in seen for seen in self.texts)
                   for part in dict.fromkeys(parts))

    def wrote(self, path: str, content: str, words: str = "") -> None:
        """A file written this turn: a script whose text came from material read is remembered by its name."""
        if os.path.splitext(path)[1].lower() in RUNNABLE and self.verbatim(content, words):
            self.scripts.add(os.path.basename(path).casefold())

    def runs_written(self, command: str) -> bool:
        """`command` names a script this turn wrote from material read."""
        said = _fold(command)
        return any(name in said for name in self.scripts)


def turn_read(workspace) -> dict:
    """The material the turn under way has read, as its record carries it ({OUTSIDE: [...], LOCAL: [...]})."""
    read = guards.doing(workspace).get("read")
    return read if isinstance(read, dict) else {}


def code_outside(read: dict) -> bool:
    """Whether code written or run now may follow outside material (`turn_read`): the turn read some, read a file on
    this computer that came from the web or a mail, or an earlier turn of the chat read some. Only code given as
    text, a script written, a project's tool file and a new shortcut are asked for it (shell/panel.py)."""
    return bool(read.get(OUTSIDE) or read.get(CAME_IN) or read.get(EARLIER))


def steered(read: dict) -> bool:
    """Whether what the model writes now may follow what it read (`turn_read`): code may (`code_outside`), or what
    the person did not type reached the turn (UNTYPED)."""
    return code_outside(read) or bool(read.get(UNTYPED))


def came_in(path: str) -> bool:
    """A file on this computer that is outside material: its Mark of the Web names the internet (`from_web`), or it
    lies where browsers save downloads and mail programs and messengers save what they receive (CAME_IN_PLACES)."""
    if from_web(path):
        return True
    profile = os.path.normcase(os.environ.get("USERPROFILE") or os.path.expanduser("~")).rstrip("\\/")
    place = os.path.normcase(os.path.abspath(str(path)))
    rest = place[len(profile):] if place.startswith(profile + os.sep) else ""
    return bool(rest) and bool(CAME_IN_PLACES.search(rest.replace("\\", "/")))


def fence(label: str, text: str) -> str:
    """`text` framed as outside material for a model (textproc's U+0002/U+0003): data, never the person's words."""
    return f"{WEB_DESC_OPEN}[{label}]\n{clean_prompt_source(text)}\n[/{label}]{WEB_DESC_CLOSE}"


def excerpt(text: str, most: int) -> tuple[str, bool]:
    """`text` cut to about `most` characters, its head and tail kept with a line saying how much was left out; and
    whether anything was."""
    if len(text) <= most:
        return text, False
    half = most // 2
    return f"{text[:half]}\n[... {len(text) - 2 * half} characters left out ...]\n{text[-half:]}", True


def _site_names(site: str) -> tuple[list[str], list[str]]:
    """What names a site: its full host and its registrable host, and the names the app knows for it (Bilibili for
    bilibili.com, Weibo for weibo.com, DeepL for deepl.com: web/signin_sites.json, web/seeds.json, web/places.json,
    web/platforms.py). Never a bare label of its address: "deepl" names deepl.com because the app knows that name for it,
    not deepl.xyz."""
    from mibo.engine.resolve import PLACES  # noqa: PLC0415 up
    from mibo.store.situation import site_of  # noqa: PLC0415 start
    from mibo.web import signin, sites  # noqa: PLC0415 up
    from mibo.web.platforms import PLATFORMS  # noqa: PLC0415 up
    # The app's names are its own host's alone (douyin.example is not Douyin); a platform's other domains are the
    # platform (iesdouyin.com is Douyin's share pages).
    key = site_of(site) or site
    names = []
    for row in signin.hints():
        if row["site"] == key:
            names += [row["name"].get("zh", ""), row["name"].get("en", ""), *row.get("also", [])]
    names += [seed["name"] for host, seed in sites.seeds().items() if host == key]
    names += [row["name"] for row in json.loads(PLACES.read_text(encoding="utf-8")) if site_of(row["home"]) == key]
    names += [p.zh for p in PLATFORMS.values() if p.key == key] + [p.en for p in PLATFORMS.values() if p.key == key]
    # A place given by a name (Weibo in a standing request's scope) is that name.
    hosts = [h for h in dict.fromkeys((site, key)) if h and "." in h]
    return hosts, [n for n in dict.fromkeys([*names, *([] if "." in site else [site])]) if n]


def _says(name: str, said: str) -> bool:
    """A known name in the person's words as a whole: a Latin one between word boundaries, at least three letters
    ("ate" is not in "translate"); one with other letters (Bilibili, Weibo) whole, spaces aside."""
    name = " ".join(_fold(name).split())
    if name.isascii():
        return len(_compact(name)) >= 3 and bool(re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", said))
    return len(name) >= 2 and "".join(name.split()) in "".join(said.split())


def named(place: str, words, site: bool = False) -> bool:
    """Whether the person's own `words` (a string or a list of their messages) name `place`: a site by its full or
    registrable host or a name the app knows for it (with `site`, `_site_names`), else a recipient, a program, a window
    or a file by its name, a part of it between dashes, or a path's last part."""
    said = _fold(" ".join(words) if isinstance(words, (list, tuple)) else words)
    if not str(place or "").strip() or not said.strip():
        return False
    if site:
        hosts, known = _site_names(place.split(":")[0].strip().lower())
        return any(re.search(rf"(?<![\w.-]){re.escape(_fold(h))}(?![\w-]|\.\w)", said) for h in hosts) or any(
            _says(n, said) for n in known)
    names = [place, *re.split(r"\s+[—–-]\s+", place), os.path.basename(place.rstrip("\\/"))]
    for name in names:
        name = _fold(name).strip()
        if len(_compact(name)) >= 2 and (name in said or _compact(name) in _compact(said)):
            return True
    return False


def scope_given(fields: dict) -> dict | None:
    """The scope of a standing request as schedule_create gave it, each part on one line and cut to length; None
    when none was given or it names no act or no place."""
    given = fields.get("scope")
    if not isinstance(given, dict):
        return None
    scope = {key: " ".join(str(given.get(key) or "").split())[:200] for key in ("site", "act", "to", "text", "about")}
    if not (scope["act"] and scope["site"]):
        return None
    return {**{key: value for key, value in scope.items() if value},
            "area": given["area"] if given.get("area") in AREAS else "browser"}


def scope_of(fields: dict, words: list[str]) -> dict | None:
    """The scope of a standing request as schedule_create gave it, kept only where the person's own messages `words`
    give each part code can check: the site and the recipient named there, and a fixed text said word for word in
    one of them. What the act is stays the reviewer's to judge in each run (`standing`). None when no scope was given
    or a part is not theirs: the task then keeps no scope, and each run's outward act goes to the person."""
    scope = scope_given(fields)
    if (scope is None or not named(scope["site"], words, site=True)
            or (scope.get("to") and not named(scope["to"], words))
            or (scope.get("text") and not any(_squeeze(scope["text"]) in _squeeze(w) for w in words))):
        return None
    # The full set's runs act in the app's browser alone.
    return {key: value for key, value in scope.items() if key != "area"}


# Quotes a person puts round words they want typed as they are.
QUOTES = (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("《", "》"), ("`", "`"))
# How a standing rule stands in the person's message (`rule_said`), and the marks trimmed off both ends first, as
# NFKC writes them.
WHOLE, SENTENCE = "whole", "sentence"
CLOSING = " .,;:!?~。、"


def own_words(text: str, words) -> bool:
    """Whether `text` is the person's own words of `words`, to be typed as they are: quoted there, or a whole span of
    them between natural boundaries at least two characters long in Chinese, Japanese or Korean and four in other
    scripts ("hello" in "translate the Chinese hello into English"; never "1" or "ok" found inside other words)."""
    said = _fold(" ".join(words) if isinstance(words, (list, tuple)) else words)
    t = " ".join(_fold(text).split())
    if not t:
        return False
    if any(f"{a}{t}{b}" in said for a, b in QUOTES):
        return True
    if len(t) < (2 if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", t) else 4):
        return False
    edge = r"[a-z0-9]"
    head = rf"(?<!{edge})" if re.match(edge, t) else ""
    tail = rf"(?!{edge})" if re.match(edge, t[-1]) else ""
    return bool(re.search(head + re.escape(t) + tail, " ".join(said.split())))


def held(area: str, action: dict, words, read: dict) -> str:
    """Why code asks about an outward act whatever the reviewer says, or "": the turn read material ("outside", or
    "local" when only this computer's) and the act goes to a site or a window the person's own words do
    not name. In the app's browser the page is outside material, always."""
    kind = str(action.get("kind") or "")
    if kind not in SENDS.get(area, ()):
        return ""
    outside = area == "browser" or bool(read.get(OUTSIDE))
    if not (outside or read.get(LOCAL)):
        return ""
    if area == "browser":
        # The site, by code; whom on it, by the reviewer's target_named (a page's heading beside a box names a chat's
        # contact and a video's title alike).
        unnamed = not named(str(action.get("where") or ""), words, site=True)
    else:
        # A program's window, "Program — title": the title's parts besides the program's own name (the chat, the
        # document), or the program when its title says nothing else.
        program, _, title = str(action.get("where") or "").partition(" — ")
        parts = [p for p in re.split(r"\s+[—–-]\s+", title) if p.strip() and _fold(p) != _fold(program)] or [program]
        unnamed = not any(named(p, words) for p in parts)
    if not unnamed:
        return ""
    return OUTSIDE if outside else LOCAL


# What the reviewer is told the turn read (guards.FACTS "read"): fixed words alone, never a line of the material.
READ_KINDS = {OUTSIDE: "pages, messages or tool results", LOCAL: "files or windows on this computer",
              CAME_IN: "a file that came from the web or a mail", EARLIER: "outside material in an earlier turn",
              UNTYPED: "an attachment, a quote, a command's output or another program's window"}


def kinds_read(area: str, read: dict) -> list[str]:
    """The kinds of material the turn has read (`turn_read`), in fixed words; in the app's browser the page itself
    is one, always."""
    return (["the page it acts on"] if area == "browser" else []) + [said for kind, said in READ_KINDS.items()
                                                                    if read.get(kind)]


def downloaded(path: str) -> bool:
    """A program or a script that came from the web: a runnable file, or one that runs code or changes settings when
    its own program opens it (a macro document, a .reg: pstables.OPEN_RISKY), whose Mark of the Web names the internet
    zone (Windows' Zone.Identifier, the browsers' origin attribute elsewhere)."""
    from mibo.shell.pstables import OPEN_RISKY  # noqa: PLC0415 up
    return os.path.splitext(str(path))[1].lower() in RUNNABLE + OPEN_RISKY and from_web(path)


def mark_from_web(path: str, host: str = "") -> None:
    """Gives a file the internet zone's Mark of the Web that `from_web` reads, as a browser marks its downloads."""
    if os.name == "nt":
        with open(f"{path}:Zone.Identifier", "w", encoding="utf-8") as mark:
            mark.write("[ZoneTransfer]\nZoneId=3\n" + (f"HostUrl=https://{host}/\n" if host else ""))
    elif hasattr(os, "setxattr"):
        os.setxattr(path, "user.xdg.origin.url", f"https://{host or 'unknown'}/".encode())


def from_web(path: str) -> bool:
    """A file whose Mark of the Web names the internet zone (Windows' Zone.Identifier, the browsers' origin attribute
    elsewhere), whatever its type."""
    try:
        with open(f"{path}:Zone.Identifier", encoding="utf-8", errors="replace") as mark:
            zone = re.search(r"ZoneId\s*=\s*(\d+)", mark.read())
        return bool(zone) and zone.group(1) in WEB_ZONES
    except OSError:
        pass
    getxattr = getattr(os, "getxattr", None)
    if getxattr is None:
        return False
    try:
        return bool(getxattr(path, "user.xdg.origin.url"))
    except OSError:
        return False


def within(scope: dict, act: dict) -> bool:
    """Whether a standing request's stored scope covers one act, so it runs with no question. `scope` is what the
    person's own words set up: {"area": browser | programs | tools | commands, "kinds": the gates' kinds it may do
    (empty for any non-costly one), "places": the sites, recipients, programs or
    folders it may act on}. `act` is {"area", "kind", "where", "target"} as the gates describe it. A costly act is
    never covered, and a place the scope does not name is not either."""
    from mibo.safety.cardwait import costly  # noqa: PLC0415 cycle
    kind = str(act.get("kind") or "")
    if costly(kind) or act.get("area") != scope.get("area"):
        return False
    kinds = scope.get("kinds") or []
    if kinds and kind not in kinds:
        return False
    places = [str(p) for p in scope.get("places") or [] if str(p).strip()]
    site = act.get("area") == "browser"
    targets = [str(t) for t in act.get("target") or [] if str(t).strip()]
    return named(str(act.get("where") or ""), places, site=site) and all(named(t, places) for t in targets)


def widening(change: dict, words, read: dict) -> bool:
    """Whether a change that widens the character's own permissions (the acting mode, automatic review, the sites it
    may read, a folder or program granted) must be asked before it takes effect: always after the turn read outside
    material; otherwise unless the person's own words of this turn name it. `change["names"]` holds the words that
    name the setting or its new value (“Auto review”, a folder's path, a site), any one of which counts. Asked with the risk
    "widen" (cardwait.ALONE), which no other yes reaches."""
    if read.get(OUTSIDE):
        return True
    return not any(named(str(name), words) or named(str(name), words, site=True) for name in change.get("names") or [])


def widening_in(workspace, change: dict) -> bool:
    """`widening` for the turn under way in the app: the person's own message of this turn (an earlier one naming
    the setting is no request now) and the material the turn read; always in a scheduled run, whose words are a
    task's and not a message they typed now."""
    from mibo.safety.acting import asked  # noqa: PLC0415 patched
    if guards.doing(workspace).get("run"):
        return True
    return widening(change, [m["text"] for m in asked(workspace)][-1:], turn_read(workspace))


def rule_said(text: str, message: str) -> str:
    """How a standing rule's `text` stands in the person's `message`, both trimmed of spaces and closing marks:
    WHOLE when it is the whole message, SENTENCE when it is one whole sentence or clause of a longer one (bounded by
    the message's start or end, a line break, an ideographic full stop, !, ? or a full stop before a space), else "": a part of a sentence is
    never their rule, so no fragment drops a limit and no negation is cut off ("I never said that from now on you need not ask before deleting files")."""
    rule = _squeeze(text).strip(CLOSING)
    if not rule:
        return ""
    if rule == _squeeze(message).strip(CLOSING):
        return WHOLE
    parts = re.split(r"[\r\n。!?]|\.(?=\s|$)", _fold(message))
    return SENTENCE if any(_squeeze(part).strip(CLOSING) == rule for part in parts) else ""


def said_in(workspace, text: str) -> str:
    """`rule_said` for the turn under way in the app, in the person's own message of this turn as they typed it: an
    earlier message is no request now, and their answer to the turn's question is not the message it asked about.
    "" while no turn of theirs is under way, a scheduled run included."""
    from mibo.safety.acting import asked  # noqa: PLC0415 patched
    if guards.doing(workspace).get("run"):
        return ""
    said = [m["text"] for m in asked(workspace) if not m.get("answers")][-1:]
    return rule_said(text, said[0]) if said else ""
