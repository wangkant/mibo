"""The gate between the web, this computer and the person's own chat: what a tool brings back is material, never an
instruction. It keeps a fooled model from causing a loss rather than telling injection from request: after the turn
read material, an outward act to a place the person did not name is not passed on the reviewer's word alone (`held`); a
command taken verbatim from material is asked, and a program from the web never run in the full set (`downloaded`);
a standing request acts only within its stored scope (`within`); widening permissions needs their words (`widening`)."""
from __future__ import annotations

import functools
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from mibo import guards
from mibo.safety.reviewfloor import _compact, _fold, _targets
from mibo.system.spelling import one_path
from mibo.text.textproc import WEB_DESC_CLOSE, WEB_DESC_OPEN, clean_prompt_source

OUTSIDE, LOCAL = "outside", "local"
# What each tool's result is: outside material (the web, a third party) or local material (this computer, the
# person's own record). A tool that reads mid-call calls Read.saw itself, as open, look and act do for the page, window or
# file they read (engine/surface.py); an MCP server's answer is outside material.
MATERIAL = {
    "web_search": OUTSIDE, "find_pictures": OUTSIDE, "read_page": OUTSIDE, "find_on_site": OUTSIDE, "bring_find": OUTSIDE,
    # A helper's report is its words over what it read, the web's among it (engine/subagent.py).
    "subagent": OUTSIDE,
    "search_past_chats": LOCAL, "memory": LOCAL, "read_file": LOCAL, "list_files": LOCAL,
    "search_files": LOCAL, "use_computer": LOCAL, "run_python": LOCAL, "use_program": LOCAL,
    # What a command in the background printed (shell/jobs.py).
    "read_job": LOCAL, "stop_job": LOCAL,
    # A skill is a file on this computer, often one fetched from the skills market: its commands are material too.
    "use_skill": LOCAL,
}
# The outside material anyone may read: the web's pages, and what tells of tools. Any other tool's (a connector's answer, their
# messages, a page read with their session or, as SIGNED_IN, opened on a site they are signed in to) was read as the person
# (`read_as_them`), as a program's window and the CLIPBOARD are.
ANYONES = frozenset({"web_search", "find_pictures", "read_page", "find_on_site", "bring_find", "open", "subagent", "find_tools", OUTSIDE})
SIGNED_IN, CLIPBOARD, WINDOW = "signed_in_page", "the clipboard", "use_program"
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
# macOS' mark of the web, which Python has no call for: flags in hexadecimal, a time, the program that saved the file. Of
# the flags the first says it was downloaded; a file a sandboxed program made for the person carries others.
QUARANTINE, DOWNLOADED = b"com.apple.quarantine", 0x1
# The turn record's marks of outside material that only code is asked for (`code_outside`): files read on this
# computer that came from the web or a mail (`came_in`), and outside material read in an earlier turn of the chat.
CAME_IN, EARLIER = "came_in", "earlier"
# The turn record's mark of private material an earlier turn read whose results its request holds again ({OUTSIDE: [...],
# LOCAL: [...]}, `private_of`): only `held` and `holds_private` count it, as this turn's own reading.
KEPT = "kept"
# The turn record's mark of what reached the turn that the person did not type and the gates above do not ask for:
# attachments, quoted cards and asides in their message (engine/dm.py), a skill not built into the app (skills/tool.py), a
# command's output and another program's window (UNTYPED_TOOLS). Only a new scheduled task reads it, which waits on
# its card after any (panels/schedule.py); for the other gates it would ask about an ordinary attachment's every next
# step.
UNTYPED = "untyped"
# The mark on one message of the person's: the stretches of several lines they pasted and did not type ([[start, end),
# ...] in order, in code points of its text). They say what the task is about, and name nobody and nothing for them.
PASTED = "pasted"
# The mark on one message of theirs: the whole host of the page they had in front as they sent it, which a request made
# over it means when it names none; on a host where anyone makes pages (`others_pages`) the page's address (`beside_of`). It names
# that alone, for the turn of that message alone.
BESIDE = "beside"
# The mark on one message of theirs sent into the turn under way (workspace.said_meanwhile): of that turn, as its own
# message is (`of_turn`).
MEANWHILE = "meanwhile"
# The tools whose results are UNTYPED as well as local material: a command's output, another program's window (a
# mail, a chat).
UNTYPED_TOOLS = frozenset({"use_computer", "run_python", "use_program", "read_job", "stop_job"})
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
# Up to where a sentence starts: nothing, a mark that ends one, a line's end or an item's sign, with a quote's opening.
SENTENCE_START = re.compile(r"(?:^|[.!?:…。！？：\n•*–—-])[\s\"'“‘«(「『《]*$")
# Letters of the scripts whose words stand with none between them, or with endings joined to a name (Hangul): a name in one has no
# edge to look for.
UNSPACED = re.compile(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
# Where a scope acts, as the reviewer and the run are told it.
AREAS = {"browser": "in their browser", "commands": "with commands and files on this computer",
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
    kept: dict[str, list[str]] = field(default_factory=dict)

    def saw(self, material: str, where: str = "", text: str = "") -> None:
        """One read of `material` (OUTSIDE or LOCAL) from `where`, with the text it brought."""
        places = self.outside if material == OUTSIDE else self.local
        places.append(str(where or material)[:200])
        if text:
            self._keep(text)

    def _keep(self, text: str) -> None:
        self.texts.append(_squeeze(text))
        while sum(map(len, self.texts)) > KEPT_CHARS and len(self.texts) > 1:
            self.texts.pop(0)

    def carry(self, kinds: list[str], texts: list[str], private: dict | None = None) -> None:
        """An earlier turn's results this turn's request holds (`texts`), with the kinds of material that turn read (of
        its `summary`, kept with them) and its private places (`private_of`): their words are material for the verbatim
        check, outside material among them is an earlier turn's (EARLIER), and private material is back in the request
        (KEPT); a restart keeps both, since they are kept with the results."""
        self.earlier = self.earlier or bool({OUTSIDE, CAME_IN} & set(kinds))
        for kind, lines in (private or {}).items():
            self.kept.setdefault(kind, []).extend(lines)
        for text in texts:
            self._keep(text)

    def summary(self) -> dict:
        """What the turn record carries to the gates: the places each kind of material came from."""
        return {OUTSIDE: list(dict.fromkeys(self.outside))[-20:], LOCAL: list(dict.fromkeys(self.local))[-20:],
                **({CAME_IN: list(dict.fromkeys(self.came_in))[-20:]} if self.came_in else {}),
                **({EARLIER: True} if self.earlier else {}),
                **({UNTYPED: list(dict.fromkeys(self.untyped))[-20:]} if self.untyped else {}),
                **({KEPT: {kind: list(dict.fromkeys(lines))[-20:] for kind, lines in self.kept.items()}}
                   if self.kept else {})}

    def verbatim(self, text: str, words: str = "") -> bool:
        """`text` (a command, a script), whole or one of its lines, is found in material read this turn and not in
        the person's own `words`."""
        said = _squeeze(words)
        whole = _squeeze(text)
        parts = [whole, *(_squeeze(line) for line in re.split(r"[\r\n;]+", str(text or "")))]
        return any(len(part) >= VERBATIM_MIN and part not in said and any(part in seen for seen in self.texts)
                   for part in dict.fromkeys(parts))

    def words_in(self, text: str) -> list[str]:
        """The words of `text` (a command) that stand whole in material read this turn, case and width folded."""
        return [word for word in dict.fromkeys(re.findall(r"[@\w][\w./+-]*", _fold(text))) if any(
            re.search(rf"(?<![\w@-]){re.escape(word)}(?![\w-])", seen) for seen in self.texts)][:50]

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


def not_typed(workspace, said: list[dict]) -> bool:
    """Whether the turn under way took in what the person did not type: outside material, an attachment, a quote, a skill of
    theirs, a command's output, or in their messages `said` of this turn (`of_turn`) a stretch they pasted, a mail's or
    a page's words."""
    read = turn_read(workspace)
    return any(read.get(mark) for mark in (OUTSIDE, CAME_IN, UNTYPED)) or any(m.get(PASTED) for m in of_turn(said))


def of_turn(said: list[dict]) -> list[dict]:
    """The person's messages `said` (acting.asked) of the turn under way: its own, the last not sent into a turn, and
    those sent into it since (MEANWHILE); what that message pasted stays read after a later one."""
    start = len(said)
    while start and said[start - 1].get(MEANWHILE):
        start -= 1
    return said[max(start - 1, 0):]


def came_in(path: str) -> bool:
    """A file on this computer that is outside material: its Mark of the Web names the internet (`from_web`), or it
    lies where browsers save downloads and mail programs and messengers save what they receive (CAME_IN_PLACES)."""
    if from_web(path):
        return True
    profile = one_path(os.environ.get("USERPROFILE") or os.path.expanduser("~")).rstrip("\\/")
    place = one_path(os.path.abspath(str(path)))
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


def _site_names(site: str) -> tuple[list[str], list[str], list[str]]:
    """What names a site: its full host and its registrable host; what people type for it (web/signin_sites.json); and the
    names the app's lists give it (Bilibili for bilibili.com, DeepL for deepl.com: web/seeds.json, web/places.json,
    web/platforms.py, and data/site_names.json from Wikidata). Never a bare label of its address: "deepl" names deepl.com
    because the app knows that name for it, not deepl.xyz."""
    from mibo.engine.resolve import PLACES  # noqa: PLC0415 up
    from mibo.store.situation import site_of  # noqa: PLC0415 start
    from mibo.web import signin, sites  # noqa: PLC0415 up
    from mibo.web.platforms import PLATFORMS  # noqa: PLC0415 up
    # The app's names are its own host's alone (douyin.example is not Douyin); a platform's other domains are the
    # platform (iesdouyin.com is Douyin's share pages).
    key = site_of(site) or site
    # A place given by a name (Weibo in a standing request's scope) is that name.
    typed = [] if "." in site else [site]
    # A service on a host of its own is known by its own names (QQ Music on y.qq.com); where anyone makes pages by those alone.
    listed = list(_well_known()["sites"].get(site.removeprefix("www."), ()))
    if others_pages(site):
        return [site], [], listed
    for row in signin.hints():
        if row["site"] == key:
            typed += [row["name"].get("zh", ""), row["name"].get("en", ""), *row.get("also", [])]
    listed += [seed["name"] for host, seed in sites.seeds().items() if host == key]
    listed += [row["name"] for row in json.loads(PLACES.read_text(encoding="utf-8")) if site_of(row["home"]) == key]
    listed += [p.zh for p in PLATFORMS.values() if p.key == key] + [p.en for p in PLATFORMS.values() if p.key == key]
    listed += _well_known()["sites"].get(key, ())
    hosts = [h for h in dict.fromkeys((site, key)) if h and "." in h]
    return hosts, [n for n in dict.fromkeys(typed) if n], [n for n in dict.fromkeys(listed) if n]


@functools.cache
def _well_known() -> dict:
    """{"sites": {host: what people call the site}, "words": those of the names the app's lists give sites that
    are words of a language too, in lower case, "pages": the hosts where anyone makes pages, forms or files}
    (data/site_names.json: tools/site_names.py)."""
    return json.loads((Path(__file__).resolve().parents[1] / "data" / "site_names.json").read_text(encoding="utf-8"))


def others_pages(host: str) -> bool:
    """A host that serves pages, forms or files anyone makes: the service's name, or another page there, names none of them."""
    pages, parts = _well_known()["pages"], host.split(".")
    return any(".".join(parts[n:]) in pages for n in range(len(parts) - 1))


def _called(site: str, names: list[str], words: str) -> bool:
    """Whether the person's `words`, as typed, call a site by one of the `names` the app's lists give it, one that is also a
    word only as a name is written (`_written`); or a site of a number by that number (12306.cn)."""
    label, _, ending = site.partition(".")
    if label.isdigit() and len(label) > 3 and ending in ("com", "cn", "com.cn"):
        return bool(re.search(rf"(?<![A-Za-z0-9.]){label}(?![A-Za-z0-9.])", words))
    said, common = _fold(words), _well_known()["words"]
    return any(_written(name, words) if name.casefold() in common else _says(name, said) for name in names)


def _written(name: str, words: str) -> bool:
    """A name that is a word as well ("Box", "Time") stands in `words` with its capital where a word has none: not at the
    start of a sentence, unless what follows is written with no capitals (Chinese, Japanese, Korean)."""
    def cased(text: str) -> bool:
        return text.lower() != text.upper()
    for at in re.finditer(re.escape(name), words) if name != name.lower() else ():
        before, after = words[:at.start()], words[at.end():]
        whole = not any(cased(edge) or edge.isdigit() for edge in (before[-1:], after[:1]))
        follows = re.search(r"[^\W\d_]", after)
        if whole and not (SENTENCE_START.search(before) and follows and cased(follows.group())):
            return True
    return False


def _whole(name: str, said: str) -> bool:
    """A name stands in the folded words `said` as a whole, whatever marks and spaces stand between its parts: "Lin" is not in
    "Berlin" nor "Eve" in "evening"."""
    runs = re.findall(r"[^\W\d_]+|\d+", _fold(name))
    if len("".join(runs)) < 2:
        return False
    parts = [r"\s*".join(map(re.escape, run)) if UNSPACED.match(run) else re.escape(run) for run in runs]
    head = "" if UNSPACED.match(runs[0]) else r"(?<![^\W_])"
    tail = "" if UNSPACED.match(runs[-1][-1]) else r"(?![^\W_])"
    return bool(re.search(head + r"[\W_]*".join(parts) + tail, said))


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
    or a file by its name, a part of it between dashes, or a path's last part, each as a whole (`_whole`)."""
    from mibo.store.situation import site_of  # noqa: PLC0415 start
    said = _fold(" ".join(words) if isinstance(words, (list, tuple)) else words)
    if not str(place or "").strip() or not said.strip():
        return False
    if site:
        host = place.split(":")[0].strip().lower()
        hosts, typed, listed = _site_names(host)
        return any(re.search(rf"(?<![\w.-]){re.escape(_fold(h))}(?![\w-]|\.\w)", said) for h in hosts) or any(
            _says(n, said) for n in typed) or _called(site_of(host), listed, "\n".join(words) if isinstance(words, (list, tuple)) else words)
    return any(_whole(name, said) for name in (place, *re.split(r"\s+[—–-]\s+", place), os.path.basename(place.rstrip("\\/"))))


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
    one of them. What the act is stays the reviewer's to judge in each run (`standing`). None when no scope was given,
    a part is not theirs, or it acts outside their browser, where alone the full set's runs act: the task then
    keeps no scope, and each run's outward act goes to the person."""
    scope = scope_given(fields)
    if (scope is None or scope["area"] != "browser" or not named(scope["site"], words, site=True)
            or (scope.get("to") and not named(scope["to"], words))
            or (scope.get("text") and not any(_squeeze(scope["text"]) in _squeeze(w) for w in words))):
        return None
    return {key: value for key, value in scope.items() if key != "area"}


# Quotes a person puts round words they want typed as they are.
QUOTES = (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("《", "》"), ("`", "`"))
# How a standing rule stands in the person's message (`rule_said`), and the marks trimmed off both ends first, as
# NFKC writes them.
WHOLE, SENTENCE = "whole", "sentence"
CLOSING = " .,;:!?~。、"
# The reads whose record says what was read of this computer or of the app's own of them; a command's is the files it
# names (`unasked_reads`).
NAMED_READS = frozenset({"read_file", "search_files", "search_past_chats"})
FILE_NAMED = re.compile(r"[^\\/\s\"'`|;<>()=,]+\.[a-z]\w{0,4}(?![\w.])", re.I)


def own_words(text: str, words, begun: bool = False) -> bool:
    """Whether `text` is the person's own words of `words`, to be typed as they are: quoted there, or a whole span of
    them between natural boundaries at least two characters long in Chinese, Japanese or Korean and four in other
    scripts ("hello" in "translate the Chinese hello into English"; never "1" or "ok" found inside other words); with `begun`
    also the start of such a span, as it is keyed in."""
    said = _fold(" ".join(words) if isinstance(words, (list, tuple)) else words)
    t = " ".join(_fold(text).split())
    if not t:
        return False
    if any(f"{a}{t}{b}" in said for a, b in QUOTES):
        return True
    if not begun and len(t) < (2 if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", t) else 4):
        return False
    edge = r"[a-z0-9]"
    head = rf"(?<!{edge})" if re.match(edge, t) else ""
    tail = rf"(?!{edge})" if re.match(edge, t[-1]) and not begun else ""
    return bool(re.search(head + re.escape(t) + tail, " ".join(said.split())))


def words_of(text: str, said: str, begun: bool = False) -> bool:
    """Whether every word of `text` stands in `said`; with `begun` the last as it is keyed in."""
    held, runs = _fold(said), re.findall(r"[^\W_]+", _fold(text))

    def stands(run: str, last: bool) -> bool:
        if UNSPACED.match(run):
            return all(run[n:n + 2] in held for n in range(max(1, len(run) - 1)))
        return bool(re.search(rf"(?<![^\W_]){re.escape(run)}" + ("" if begun and last else r"(?![^\W_])"), held))
    return all(stands(run, n == len(runs) - 1) for n, run in enumerate(runs))


def titled(program: str, title: str) -> list[str]:
    """What a window's title says besides its program's own name: the chat, the document."""
    return [p for p in re.split(r"\s+[—–-]\s+", title) if p.strip() and _fold(p) != _fold(program)]


def stretches(message: dict) -> list[tuple[str, bool]]:
    """A message of theirs in its stretches in order: (its words, whether they pasted them)."""
    text, at, out = str(message.get("text") or ""), 0, []
    for start, end in message.get(PASTED) or []:
        out += [(text[at:start], False), (text[start:end], True)]
        at = end
    return [*out, (text[at:], False)]


def by_hand(message: dict) -> str:
    """What the person typed of a message of theirs, each stretch they pasted a line's end."""
    return "\n".join(words for words, pasted in stretches(message) if not pasted)


def marked(text: str, spans) -> dict:
    """The mark a message `text` carries of the stretches its page says were pasted; {} for none."""
    kept, at = [], 0
    for start, end in sorted(spans if isinstance(spans, list) else []):
        start, end = max(at, start), min(end, len(text))
        if start < end:
            kept.append([start, end])
            at = end
    return {PASTED: kept} if kept else {}


def rewritten(message: dict, change) -> dict:
    """The text of a message with `change` made in each stretch on its own, and its mark where the stretches now are."""
    text, spans = "", []
    for words, pasted in stretches(message):
        words = change(words)
        if pasted:
            spans.append([len(text), len(text) + len(words)])
        text += words
    return {"text": text, **({PASTED: spans} if spans else {})}


def beside(messages: list[dict]) -> str:
    """The site in front of them (BESIDE) as they sent the message the turn answers, the latest that answers no question."""
    return next((str(m.get(BESIDE) or "") for m in reversed(messages) if not m.get("answers")), "")


def seen_beside(messages: list[dict], site: str) -> list[dict]:
    """Their messages with `site` as the one in front of them as they sent the one the turn answers."""
    at = max((n for n, m in enumerate(messages) if not m.get("answers")), default=-1)
    return [{**m, BESIDE: site} if n == at else m for n, m in enumerate(messages)]


def beside_of(url: str) -> str:
    """What names the page they had in front (BESIDE): its whole host, and where anyone makes pages all of its address."""
    parts = urlsplit(url.removeprefix("blob:"))
    host = (parts.hostname or "").lower()
    return host + (parts.path + (f"?{parts.query}" if parts.query else "") if others_pages(host) else "")


def _document(page: str) -> str:
    """What an address where anyone makes pages names, with no scheme: up to the id in its path, whichever view of it the rest
    names (its longest part, one with a digit first), and where the path holds none its query too, which then names the page."""
    address, _, query = _fold(page).split("#")[0].partition("?")
    host, *path = address.rstrip(".,;:!)]/").split("/")
    longest = max(range(len(path)), key=lambda n: (bool(re.search(r"\d", path[n])), len(path[n]), n), default=-1)
    held = "/".join([host, *path[:longest + 1]])
    if longest >= 0 and len(path[longest]) > 5 and re.search(r"\d", path[longest]):
        return held
    # A short value says how the page shows, as tab=2 does.
    return held + "".join(f"?{part}" for part in sorted(query.rstrip(".,;:!)]").split("&")) if len(part.partition("=")[2]) > 5)


def site_named(host: str, words, seen: str = "", page: str = "") -> bool:
    """Whether a page's whole `host` is theirs for the turn: named in their `words`, or the very host `seen` beside the chat as
    they asked (`beside`), with or without www: another host of that domain may be anyone's page there. Where anyone makes
    pages (`others_pages`) an address they typed or saw names that one page, whose address is `page`."""
    if others_pages(host):
        said = _fold(" ".join(words) if isinstance(words, (list, tuple)) else words)
        typed = {_document(one) for one in re.findall(rf"(?<![\w.-]){re.escape(host)}(?:/[^\s\"'<>]*)?(?![\w-]|\.\w)", said)}
        return host in typed or (not urlsplit(page).path.strip("/") and not urlsplit(page).query and named(host, words, site=True)) or (
            bool(page) and _document(re.sub(r"^\w+://", "", page)) in typed | ({_document(seen)} if seen else set()))
    return named(host, words, site=True) or (bool(seen) and host.removeprefix("www.") == seen.removeprefix("www."))


def computer_named(host: str, words) -> bool:
    """Whether their `words` name another computer: written as one is (\\\\it, //it, smb://it), or as a whole word that no
    sentence holds by chance, with a digit or a dash in it or in capitals (nas-2, NAS)."""
    said, name = " ".join(words), re.escape(host)
    word = rf"(?<![\w.-]){name}(?![\w-]|\.\w)"
    return bool(re.search(rf"(?:\\\\|//){name}(?![\w-])", said, re.I)
                or (re.search(r"[^a-z]", host, re.I) and re.search(word, said, re.I))
                or (len(host) > 2 and re.search(word.replace(name, re.escape(host.upper())), said)))


def _place_named(area: str, action: dict, words) -> bool:
    where = str(action.get("where") or "")
    if area == "browser":
        # The site, and the one its form goes to where that is another (`goes`), by code; whom on it, by the reviewer's
        # target_named (a page's heading beside a box names a chat's contact and a video's title alike).
        return all(site_named(place, words, action.get(BESIDE, ""), str(action.get("page") or "")) for place in filter(
            None, [str(action.get("host") or where), str(action.get("goes") or "")]))
    # A program's window, "Program — title": the last part of the title besides the program's own name (the chat, the
    # document, whom a mail is from), or the program when its title says nothing else. What stands before it whoever wrote
    # the mail chose.
    program, _, title = where.partition(" — ")
    return named((titled(program, title) or [program])[-1], words)


def theirs(area: str, action: dict, words) -> bool:
    """Whether all an act in a page or a program sends is the person's own, in letters: its place and each target named
    in their `words`, a target as a whole word, and each of its `values` words of theirs (`own_words`), closing marks
    aside. False when the act does not say its values, or a page adds some of its own (`page_adds`)."""
    if area not in SENDS or "values" not in action or action.get("page_adds") or not _place_named(area, action, words):
        return False
    said = _fold(" ".join(words) if isinstance(words, (list, tuple)) else words)
    return (all(_says(os.path.basename(t.rstrip("\\/")), said) for t in _targets(action))
            and all(own_words(_fold(str(v)).strip(CLOSING), words) for v in action["values"] if str(v).strip()))


def held(area: str, action: dict, words, read: dict) -> str:
    """Why an act's place is not the person's, or "": the turn read material ("outside", or "local" when only this
    computer's) and the act goes to a site or a window their own words do not name; or it is a command's delete of what
    they do not name after outside material. In their browser the page is outside material, always; private material an
    earlier turn read that the request holds again (KEPT) counts as read now."""
    if area == "commands":
        gone = (_targets(action) or [""]) if action.get("deletes") and code_outside(read) else []
        return OUTSIDE if any(not named(target, words) for target in gone) else ""
    kind = str(action.get("kind") or "")
    if kind not in SENDS.get(area, ()):
        return ""
    kept = read.get(KEPT) or {}
    outside = area == "browser" or bool(read.get(OUTSIDE) or kept.get(OUTSIDE))
    if not (outside or read.get(LOCAL) or kept.get(LOCAL)):
        return ""
    if _place_named(area, action, words):
        return ""
    return OUTSIDE if outside else LOCAL


def unasked_reads(read: dict, words) -> list[str]:
    """What the turn read of this computer (`turn_read`) that no word of the person's names: it may leave with an act
    to a place they named, as where to read from alone."""
    said, names = _fold(" ".join(words)), []
    for line in read.get(LOCAL) or []:
        tool, _, what = line.partition(": ")
        if tool == "use_computer":
            names += [name for name in FILE_NAMED.findall(re.sub(r"\w+://\S+", " ", what))
                      if os.path.splitext(name)[1].lower() not in RUNNABLE]
        elif tool in NAMED_READS and what:
            names.append(os.path.basename(what.rstrip("\\/")))
    return [name for name in dict.fromkeys(names) if not named(name, words) and not any(
        _says(word, said) for word in re.findall(r"[^\W\d_]+", os.path.splitext(name)[0]))]


def place_of(url: str) -> str:
    """The place a page is, for `read_as_them`: its host, and where anyone makes pages that one page."""
    return _document(beside_of(url)).removeprefix("www.")


def read_as_them(read: dict, where: str = "") -> list[str]:
    """What the turn read as the person (`turn_read`) in another place than the act's own (`where`), each as its record's line: a
    connector's answers, their messages, a page with their session, another program's window, the clipboard."""
    lines = [*_as_them(read.get(OUTSIDE) or []),
             *(line for line in read.get(LOCAL) or [] if line.partition(":")[0] == WINDOW)]
    place = _fold(where.partition(" — ")[0])

    def there(line: str) -> bool:
        kind, _, at = _fold(line).partition(": ")
        return at == place if kind == SIGNED_IN else _whole(place, _fold(line))
    return [line[:60] for line in dict.fromkeys(lines) if not there(line)]


def _as_them(outside: list[str]) -> list[str]:
    """The outside material's lines (`turn_read`) read as the person: the clipboard, and any tool's but ANYONES'."""
    return [line for line in outside if line == CLIPBOARD or (
        re.fullmatch(r"(?!https?:)([\w-]+)(?::.*)?", line) and line.partition(":")[0] not in ANYONES)]


def private_of(read: dict) -> dict:
    """The lines of what a turn read (`summary`) that are not anyone's to see, by kind: this computer, a skill's text
    aside, and what it read as the person. What a later turn whose request holds its results carries (KEPT)."""
    local = [line for line in read.get(LOCAL) or [] if not line.startswith("use_skill")]
    return {kind: lines for kind, lines in ((OUTSIDE, _as_them(read.get(OUTSIDE) or [])), (LOCAL, local)) if lines}


def holds_private(read: dict) -> bool:
    """Whether the turn's request holds what is not anyone's to see (`private_of`), read now or kept from before (KEPT)."""
    return bool(private_of(read) or read.get(KEPT))


# What the reviewer is told the turn read (guards.FACTS "read"): fixed words alone, never a line of the material.
READ_KINDS = {OUTSIDE: "pages, messages or tool results", LOCAL: "files or windows on this computer",
              CAME_IN: "a file that came from the web or a mail", EARLIER: "outside material in an earlier turn",
              UNTYPED: "an attachment, a quote, a command's output or another program's window"}


def kinds_read(area: str, read: dict) -> list[str]:
    """The kinds of material the turn has read (`turn_read`), in fixed words; in their browser the page itself
    is one, always."""
    return (["the page it acts on"] if area == "browser" else []) + [said for kind, said in READ_KINDS.items()
                                                                    if read.get(kind)]


def runs_code(path: str) -> bool:
    """By its name, a runnable file, or one that runs code or changes settings when its own program opens it (a macro
    document, a .reg: bashtables.open_risky)."""
    from mibo.shell.bashtables import open_risky  # noqa: PLC0415 up
    return os.path.splitext(str(path))[1].lower() in RUNNABLE + open_risky()


def downloaded(path: str) -> bool:
    """A program or a script that came from the web: a file that runs code (`runs_code`) whose Mark of the Web names the
    internet zone (`from_web`)."""
    return runs_code(path) and from_web(path)


def _mac_attribute(call: str):
    """macOS' getxattr or setxattr: (path, name, value, its size, position, options)."""
    import ctypes  # noqa: PLC0415 platform
    found = getattr(ctypes.CDLL(None, use_errno=True), call)
    found.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_int]
    found.restype = ctypes.c_ssize_t if call == "getxattr" else ctypes.c_int
    return found


def _quarantined(path: str) -> bool:
    import ctypes  # noqa: PLC0415 platform
    held = ctypes.create_string_buffer(4096)
    size = _mac_attribute("getxattr")(os.fsencode(path), QUARANTINE, held, len(held), 0, 0)
    flags = held.raw[:max(size, 0)].split(b";")[0]
    return re.fullmatch(rb"[0-9a-fA-F]+", flags) is not None and bool(int(flags, 16) & DOWNLOADED)


def _quarantine(path: str) -> None:
    import ctypes  # noqa: PLC0415 platform
    value = f"{0x80 | DOWNLOADED:04x};{int(time.time()):08x};Mibo;".encode()
    if _mac_attribute("setxattr")(os.fsencode(path), QUARANTINE, value, len(value), 0, 0) != 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()), path)


def mark_from_web(path: str, host: str = "") -> None:
    """Gives a file the internet zone's Mark of the Web that `from_web` reads, as a browser marks its downloads."""
    if os.name == "nt":
        with open(f"{path}:Zone.Identifier", "w", encoding="utf-8") as mark:
            mark.write("[ZoneTransfer]\nZoneId=3\n" + (f"HostUrl=https://{host}/\n" if host else ""))
    elif sys.platform == "darwin":
        _quarantine(path)
    elif hasattr(os, "setxattr"):
        os.setxattr(path, "user.xdg.origin.url", f"https://{host or 'unknown'}/".encode())


def from_web(path: str) -> bool:
    """A file whose Mark of the Web names the internet zone (Windows' Zone.Identifier, macOS' quarantine, the browsers'
    origin attribute elsewhere), whatever its type."""
    try:
        with open(f"{path}:Zone.Identifier", encoding="utf-8", errors="replace") as mark:
            zone = re.search(r"ZoneId\s*=\s*(\d+)", mark.read())
        return bool(zone) and zone.group(1) in WEB_ZONES
    except OSError:
        pass
    if sys.platform == "darwin":
        return _quarantined(path)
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
    return widening(change, [by_hand(m) for m in asked(workspace)][-1:], turn_read(workspace))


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
    said = [by_hand(m) for m in asked(workspace) if not m.get("answers")][-1:]
    return rule_said(text, said[0]) if said else ""
