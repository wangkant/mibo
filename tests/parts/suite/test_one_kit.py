"""The pages draw and ask through one kit (static/welcome/kit.js, window.paKit): the copies of its helpers that the
scripts still hold are the ones listed here, and the list only shrinks. A copy is found by rule, not by line: a
function of a kit helper's name in any form (a declaration, a const or let arrow, an object property, a method, a
member assignment), or the helper's own idiom written out (an element made from a tag held in a name, an svg made by
hand, a link opened in a new tab, a menu placed against the window, arrow keys stepping through a list, a handler
that clears and sets a timer, a host stripped of its www, a template filled by key, the token and window-key header
names, file bytes turned into base64, the attachable kinds). Only these spellings are matched; a copy spelled another
way (arrow keys stepped in if/else branches or a switch, a menu's resets as separate statements, a timer helper under
another name, another regex for the same text, base64 gathered in a loop before btoa) is left to review."""
from __future__ import annotations

import bisect
import collections
import re
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[3] / "mibo" / "static" / "welcome"
KIT = "kit.js"
# Vendored code and the providers' brand marks (markup as data) hold no copies of their own; i18n.js loads before
# the kit, and its fill keeps a missing key.
NOT_OURS = frozenset({"markdown-it.umd.min.js", "providermarks.js", "i18n.js"})

# A function of one of these names holds a copy of a kit helper, of the kind it maps to. Names the scripts also use
# for other things (icon, token, frame) are left to the idioms.
NAMES = {
    "el": re.compile(r"el|\w+El"),
    "icon": re.compile(r"svg|strokes"),
    "link": re.compile(r"anchor|link"),
    "menu": re.compile(r"placeAbove|placeBelow"),
    "rove": re.compile(r"rove"),
    "debounce": re.compile(r"debounce"),
    "text": re.compile(r"hostOf|fill|dayLabel"),
    "net": re.compile(r"pressHeaders|authHeaders"),
    "files": re.compile(r"extOf|base64Of|sendable"),
}
# A helper's idiom in code, matched on the tokens joined by single spaces with each string shown as 'word' when it
# is one word and as '…' otherwise, so neither a comment nor a string's text can match.
CODE = {
    "el": {"createElement(name)": re.compile(r"(?<!\S)document \. createElement \( [A-Za-z_$][\w$]* \)")},
    "icon": {"createElementNS": re.compile(r"(?<!\S)createElementNS \(")},
    "menu": {
        "below": re.compile(r"(?<!\S)offsetHeight < (?:window \. )?innerHeight(?!\S)"),
        "above": re.compile(r"\. style \. maxHeight = [\w$]+ \. style \. bottom(?!\S)"),
    },
    "rove": {
        "step": re.compile(r"(?<!\S)(?:ArrowDown|'ArrowDown') : 1(?!\S)"),
        "ternary": re.compile(r"(?<!\S)'Arrow(?:Down|Up)' \? (?:- )?1 :"),
    },
    "text": {
        "inline hostOf": re.compile(r"(?<!\S)hostname \. replace \( /\^www\\\."),
        "inline fill": re.compile(re.escape(r"replace ( /\{(\w+)\}/g")),
    },
    "files": {"readAsDataURL": re.compile(r"(?<!\S)readAsDataURL \(")},
}
# Inside a function of the helper's own name these idioms are that function's body, already counted by its name.
OWNERS = {"inline hostOf": "hostOf", "inline fill": "fill"}
# A helper's idiom in a string's text, counted once per occurrence.
STRINGS = {
    "icon": {"<svg": re.compile(r"<svg\b")},
    "link": {"_blank": re.compile(r"\b_blank\b")},
    "net": {
        name: re.compile(rf"\A{name}\Z", re.IGNORECASE)
        for name in ("mibo-setup-token", "mibo-frame", "X-Mibo-Setup-Token", "X-Mibo-Window")
    },
    "files": {"kinds": re.compile(r"\Atxt text md markdown\b")},
}
WORD = re.compile(r"[\w$-]+")
OPENERS = frozenset({"(", "[", "{", "${"})
CLOSERS = frozenset({")", "]", "}", "}$"})
# What follows `/` as a regular expression rather than a division.
BEFORE_REGEX = frozenset({
    "(", ",", "=", ":", "[", "!", "&", "|", "?", "{", "}", ";", "+", "-", "*", "%", "<", ">", "~", "^", "=>", "&&",
    "||", "??", "...", "return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw",
    "instanceof", "yield", "await",
})
NOT_METHODS = frozenset({"if", "for", "while", "switch", "catch", "function", "return", "with"})

# Today's copies, file by file and kind by kind; a row goes when its file takes the kit's own. Rows that only share
# an idiom stay, such as fileview's drawn shapes and petpointer's hover timers.
COPIES: dict[str, dict[str, list[str]]] = {
    "app.js": {
        "icon": ["<<svg>"],
        "net": ["<X-Mibo-Setup-Token>", "<X-Mibo-Window>", "<mibo-frame>", "<mibo-frame>", "<mibo-setup-token>", "<mibo-setup-token>", "authHeaders"],
    },
    "attach.js": {
        "files": ["<kinds>", "<readAsDataURL>", "base64Of", "extOf", "sendable"],
    },
    "browse.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<<svg>", "svg"],
        "net": ["<X-Mibo-Setup-Token>", "<X-Mibo-Window>", "<mibo-frame>", "<mibo-setup-token>"],
        "rove": ["<ternary>"],
        "text": ["<inline hostOf>"],
    },
    "browsemenu.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<<svg>", "svg"],
        "rove": ["<ternary>"],
    },
    "browserun.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<<svg>", "<<svg>", "svg"],
    },
    "browsestrip.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<<svg>"],
    },
    "browsetabs.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<<svg>", "svg"],
        "text": ["hostOf"],
    },
    "card.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<createElementNS>"],
    },
    "characters.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<createElementNS>", "<createElementNS>"],
        "link": ["<_blank>"],
    },
    "chattext.js": {
        "link": ["<_blank>"],
    },
    "chatthread.js": {
        "link": ["<_blank>"],
    },
    "compact.js": {
        "icon": ["<<svg>"],
    },
    "fileview.js": {
        "icon": ["<createElementNS>", "<createElementNS>", "<createElementNS>"],
    },
    "modelbar.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<createElementNS>", "svg"],
        "link": ["<_blank>", "link"],
        "menu": ["<above>"],
        "rove": ["<step>"],
        "text": ["fill"],
    },
    "onboard.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<createElementNS>", "<createElementNS>"],
    },
    "pet.js": {
        "net": ["<X-Mibo-Setup-Token>"],
    },
    "petbox.js": {
        "el": ["<createElement(name)>", "uxEl"],
        "files": ["<kinds>", "<readAsDataURL>", "base64Of", "extOf", "sendable"],
        "icon": ["<<svg>"],
        "text": ["hostOf"],
    },
    "petdial.js": {
        "icon": ["<<svg>"],
    },
    "petline.js": {
        "icon": ["<<svg>"],
    },
    "petmodel.js": {
        "net": ["<X-Mibo-Setup-Token>"],
    },
    "petpointer.js": {
        "debounce": ["<timer handler>", "<timer handler>"],
    },
    "plus.js": {
        "menu": ["<above>"],
        "rove": ["<step>"],
    },
    "schedulechat.js": {
        "net": ["<X-Mibo-Setup-Token>", "<mibo-setup-token>"],
    },
    "setup/model.js": {
        "rove": ["<ternary>"],
    },
    "setup/privacy.js": {
        "debounce": ["<timer handler>"],
        "link": ["<_blank>"],
        "text": ["dayLabel", "fill"],
    },
    "setup/skills.js": {
        "debounce": ["<timer handler>"],
    },
    "setup/tools.js": {
        "debounce": ["<timer handler>"],
        "net": ["<X-Mibo-Setup-Token>", "<X-Mibo-Window>", "<mibo-frame>", "<mibo-setup-token>"],
    },
    "setup.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<createElementNS>", "<createElementNS>"],
        "link": ["<_blank>", "link"],
        "text": ["fill"],
    },
    "sideagents.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<<svg>", "<<svg>", "svg"],
        "menu": ["<below>"],
        "rove": ["<step>"],
    },
    "sidechats.js": {
        "icon": ["<<svg>"],
        "menu": ["<below>"],
        "rove": ["<step>"],
    },
    "sites.js": {
        "el": ["<createElement(name)>", "el"],
        "icon": ["<createElementNS>", "<createElementNS>"],
        "net": ["<X-Mibo-Setup-Token>", "<X-Mibo-Window>", "<mibo-frame>", "<mibo-setup-token>"],
        "text": ["<inline hostOf>"],
    },
}


def tokens(source: str) -> list[tuple[str, str]]:
    """The source's tokens as (kind, text), kinds "name", "string", "regex", "number", "punct", comments left out.
    Template literals come as their text pieces and the tokens of their ${} parts."""
    out: list[tuple[str, str]] = []
    stack: list[str] = []
    at, end = 0, len(source)

    def significant():
        return out[-1] if out else None

    def template(i):
        start = i
        while i < end:
            c = source[i]
            if c == "\\":
                i += 2
                continue
            if c == "`":
                out.append(("string", source[start:i]))
                return i + 1
            if c == "$" and source[i + 1:i + 2] == "{":
                out.append(("string", source[start:i]))
                out.append(("punct", "${"))
                stack.append("template")
                return i + 2
            i += 1
        raise ValueError("unterminated template")

    while at < end:
        c = source[at]
        if c.isspace():
            at += 1
        elif source.startswith("//", at):
            stop = source.find("\n", at)
            at = end if stop < 0 else stop
        elif source.startswith("/*", at):
            at = source.index("*/", at) + 2
        elif c in "'\"":
            i = at + 1
            while source[i] != c:
                i += 2 if source[i] == "\\" else 1
            out.append(("string", source[at + 1:i]))
            at = i + 1
        elif c == "`":
            at = template(at + 1)
        elif c == "/" and (significant() is None or (significant()[0] != "string" and significant()[1] in BEFORE_REGEX)):
            i, in_class = at + 1, False
            while in_class or source[i] != "/":
                if source[i] == "\\":
                    i += 1
                elif source[i] == "[":
                    in_class = True
                elif source[i] == "]":
                    in_class = False
                i += 1
            i += 1
            while i < end and (source[i].isalnum() or source[i] == "_"):
                i += 1
            out.append(("regex", source[at:i]))
            at = i
        elif c.isalpha() or c in "_$":
            m = re.compile(r"[\w$]+").match(source, at)
            out.append(("name", m.group()))
            at = m.end()
        elif c.isdigit():
            m = re.compile(r"[\w.]+").match(source, at)
            out.append(("number", m.group()))
            at = m.end()
        else:
            m = re.compile(r"=>|\.\.\.|\?\?=?|&&|\|\||[=!]==?|[<>]=?|[-+*/%&|^]=?|.").match(source, at)
            text = m.group()
            at = m.end()
            if text == "{":
                stack.append("{")
            elif text == "}":
                if not stack:
                    raise ValueError("unbalanced }")
                if stack.pop() == "template":
                    out.append(("punct", "}$"))
                    at = template(at)
                    continue
            out.append(("punct", text))
    if stack:
        raise ValueError("unclosed {")
    return out


def _close(toks, i):
    """The index of the bracket that closes the one at i."""
    pair = {"(": ")", "[": "]", "{": "}"}
    opener, depth = toks[i][1], 0
    for j in range(i, len(toks)):
        if toks[j] == ("punct", opener):
            depth += 1
        elif toks[j] == ("punct", pair[opener]):
            depth -= 1
            if not depth:
                return j
    raise ValueError("unclosed bracket")


def _function_value(toks, i):
    """Whether the tokens at i start a function value: function, async, (params) =>, or name =>."""
    if i >= len(toks):
        return False
    kind, text = toks[i]
    if text in ("function", "async") and kind == "name":
        return True
    if kind == "name":
        return toks[i + 1:i + 2] == [("punct", "=>")]
    if (kind, text) == ("punct", "("):
        return toks[_close(toks, i) + 1:_close(toks, i) + 2] == [("punct", "=>")]
    return False


def _end(toks, i):
    """The index of the last token of the function whose head is at i: function, async, (params) =>, name =>, or a
    method's (params)."""
    if toks[i] == ("name", "async"):
        i += 1
    if toks[i] == ("name", "function"):
        i += 1
        while toks[i] != ("punct", "("):
            i += 1
    if toks[i] == ("punct", "("):
        i = _close(toks, i) + 1
        i += toks[i] == ("punct", "=>")
    else:
        i += 2
    if toks[i] == ("punct", "{"):
        return _close(toks, i)
    depth = 0
    for j in range(i, len(toks)):
        kind, text = toks[j]
        if kind == "punct" and text in OPENERS:
            depth += 1
        elif kind == "punct" and text in CLOSERS:
            if not depth:
                return j - 1
            depth -= 1
        elif not depth and toks[j] in (("punct", ";"), ("punct", ",")):
            return j - 1
    return len(toks) - 1


def definitions(toks):
    """The functions the tokens define, in every usual form, as (name, first token, last token)."""
    found = []
    for i, (kind, text) in enumerate(toks):
        if kind != "name":
            continue
        before = toks[i - 1] if i else ("punct", ";")
        after = toks[i + 1] if i + 1 < len(toks) else ("punct", "")
        bound = ((before[1] in ("const", "let", "var") and after == ("punct", "="))
                 or (before[1] in ("{", ",") and after == ("punct", ":"))
                 or (before == ("punct", ".") and after == ("punct", "=")))
        method = (before[1] in ("{", "}", ";", ",", "async", "static", "get", "set") and after == ("punct", "(")
                  and text not in NOT_METHODS and toks[_close(toks, i + 1) + 1:][:1] == [("punct", "{")])
        if before == ("name", "function") or method:
            found.append((text, i, _end(toks, i + 1)))
        elif bound and _function_value(toks, i + 2):
            found.append((text, i, _end(toks, i + 2)))
    return found


def _timer_handlers(toks):
    """Each event handler, given to addEventListener or set as on<event>, that clears a timer and sets one."""
    found = 0
    for i, (kind, text) in enumerate(toks[:-2]):
        if toks[i:i + 2] == [("name", "addEventListener"), ("punct", "(")]:
            body = toks[i + 1:_close(toks, i + 1)]
        elif (kind == "name" and text.startswith("on") and toks[i - 1] == ("punct", ".")
              and toks[i + 1] == ("punct", "=") and _function_value(toks, i + 2)):
            body = toks[i + 2:_end(toks, i + 2) + 1]
        else:
            continue
        found += {("name", "clearTimeout"), ("name", "setTimeout")} <= set(body)
    return found


def _byte_btoas(toks):
    """Each btoa call whose argument turns char codes into a string: bytes made base64."""
    return sum(("name", "fromCharCode") in toks[i + 1:_close(toks, i + 1)]
               for i in range(len(toks) - 1) if toks[i:i + 2] == [("name", "btoa"), ("punct", "(")])


def _code(toks):
    """The tokens joined by single spaces, a string shown as 'word' or '…', and where each token starts."""
    starts, parts, at = [], [], 0
    for kind, text in toks:
        shown = (f"'{text}'" if WORD.fullmatch(text) else "'…'") if kind == "string" else text
        starts.append(at)
        parts.append(shown)
        at += len(shown) + 1
    return " ".join(parts), starts


def copies(folder: Path = SCRIPTS) -> dict[str, dict[str, list[str]]]:
    """Every copy of a kit helper in the scripts under `folder`, the kit itself left out: file -> kind -> sorted
    labels (a function's name, or an idiom in angle brackets)."""
    found: dict[str, dict[str, list[str]]] = {}
    for path in sorted([*folder.glob("*.js"), *folder.glob("setup/*.js")]):
        name = path.relative_to(folder).as_posix()
        if name == KIT or name in NOT_OURS:
            continue
        toks = tokens(path.read_text(encoding="utf-8"))
        defined = definitions(toks)
        code, starts = _code(toks)
        kinds = collections.defaultdict(list)
        for function, _, _ in defined:
            for kind, pattern in NAMES.items():
                if pattern.fullmatch(function):
                    kinds[kind].append(function)
        for kind, idioms in CODE.items():
            for label, pattern in idioms.items():
                for match in pattern.finditer(code):
                    at = bisect.bisect_right(starts, match.start()) - 1
                    if not any(f == OWNERS.get(label) and first <= at <= last for f, first, last in defined):
                        kinds[kind].append(f"<{label}>")
        for kind, idioms in STRINGS.items():
            for label, pattern in idioms.items():
                kinds[kind] += [f"<{label}>"] * sum(len(pattern.findall(t)) for k, t in toks if k == "string")
        kinds["debounce"] += ["<timer handler>"] * _timer_handlers(toks)
        kinds["files"] += ["<btoa bytes>"] * _byte_btoas(toks)
        rows = {kind: sorted(labels) for kind, labels in sorted(kinds.items()) if labels}
        if rows:
            found[name] = rows
    return found


def differences(found, listed=COPIES) -> list[str]:
    """What sets the scripts apart from the list: a copy not on it, or a listed copy that is gone."""
    lines = []
    for name in sorted(set(found) | set(listed)):
        for kind in sorted(set(found.get(name, {})) | set(listed.get(name, {}))):
            now = collections.Counter(found.get(name, {}).get(kind, []))
            was = collections.Counter(listed.get(name, {}).get(kind, []))
            lines += [f"{name}: a new {kind} copy {label}; use paKit's own" for label in sorted((now - was).elements())]
            lines += [f"{name}: the {kind} copy {label} is gone; take its row off COPIES"
                      for label in sorted((was - now).elements())]
    return lines


def test_the_copies_are_the_listed_ones():
    assert differences(copies()) == []


def test_the_list_names_only_scripts_that_exist():
    assert [name for name in COPIES if not (SCRIPTS / name).is_file()] == []


def test_the_kit_declares_only_its_global():
    toks = tokens((SCRIPTS / KIT).read_text(encoding="utf-8"))
    depth, top = 0, []
    for kind, text in toks:
        if kind == "punct" and text in ("(", "[", "{", "${"):
            depth += 1
        elif kind == "punct" and text in (")", "]", "}", "}$"):
            depth -= 1
        elif not depth and kind == "name":
            top.append(text)
    assert top == ["window", "paKit"]
