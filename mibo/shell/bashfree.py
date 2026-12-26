"""The commands that may run with no question on macOS and Linux: read strictly, and rebuilt word by word for bash.

`plain` knows about seventy programs that only read, their harmless options, and the joiners | && || and ;. It expands
~, $HOME, $PWD, * and ? itself, finds each program itself, and gives back a script in which every word is quoted, so
bash is left with nothing to interpret. Whatever it does not know whole raises `Asks`: the person is asked.
Nothing here is to be grown for loops, variables or $(...): a command with one asks."""
from __future__ import annotations

import fnmatch
import os
import posixpath
import re
import sys
import unicodedata
from dataclasses import dataclass, field

from mibo.shell.acts import COMMAND_MAX, Act, Reading
from mibo.shell.bashtables import FACTS
from mibo.shell.paths import _some, _walk

SYSTEM = sys.platform
# The systems whose rows hold (tools/xplat/bash_fuzz.py, run on each): taken out of here, a system asks for every command.
SYSTEMS = ("linux", "darwin")
# Where programs are found, never by PATH: /usr/local/bin and Homebrew's folders may be the person's own to write.
SYSTEM_DIRS = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
# One file for every tool, whose options are not the rows' (BusyBox, Toybox).
MANY_IN_ONE = ("busybox", "toybox")
MATCHES_MOST = 500
# What a file's name may not hold: bash 3.2, macOS' own, mishandles the bytes 0x01 and 0x7F, and a name that is no text
# reads as surrogates. Between quotes any other is a character like the rest: the space macOS writes in a screenshot's
# name (U+202F), the carriage return in a folder's Icon file.
UNQUOTABLE = re.compile("[\x01\x7f\ud800-\udfff]")
# The shape of an option's value: a count, sort's key, a list of columns, one to three characters, any text.
VALUES = {"n": re.compile(r"[+-]?\d+[kKmMgGbBcw]?"), "k": re.compile(r"[\d.,bdfgiMhnRrV]+"),
          "l": re.compile(r"[\d,\-]+"), "c": re.compile(r".{1,3}", re.DOTALL), "t": re.compile(r".*", re.DOTALL),
          "?": re.compile(r"[a-z\d]*")}


class Asks(Exception):
    """Not a command this reads: the person is asked. Its text is what was met."""


@dataclass(frozen=True)
class Row:
    """One program: its short options without a value (`flags`), those with one (`values`: letter to VALUES), its long
    options (`longs`: name to VALUES, "" for none, "?" for one only after =), and its operands."""
    flags: str = ""
    values: dict[str, str] = field(default_factory=dict)
    longs: dict[str, str] = field(default_factory=dict)
    # What it does to its operands (acts.Act.what); "": they are text.
    what: str = "read"
    least: int = 0
    most: int = 999
    # With no operand it reads the folder it runs in.
    bare: bool = False
    # The flags that make it go down folders; "*": it always does.
    deep: str = ""
    # The flags that make it, going down folders, go where the links in them lead; "*": it always does.
    follows: str = ""
    # The options that make it tell a folder's size and nothing in it.
    totals: tuple[str, ...] = ()
    # So many operands first are text, unless -e gave it.
    first: int = 0
    # -20 for -n 20.
    dash_number: bool = False
    # Its only operands, where they are not files (+FORMAT).
    forms: str = ""


def _longs(names: str, **valued: str) -> dict[str, str]:
    """Long options by name: those with no value, and those with one (`max_depth="n"`)."""
    return {**{f"--{name}": "" for name in names.split()},
            **{f"--{name.replace('_', '-')}": kind for name, kind in valued.items()}}


# ROWS holds an option only when both systems take it, with a value on both or on neither: macOS' by the option strings
# in Apple's sources (github.com/apple-oss-distributions: text_cmds, file_cmds, shell_cmds, adv_cmds, file; diff and cmp
# by FreeBSD's), read 2026-12-22; Linux' by GNU's own tools, procps, util-linux and tree. No row holds one that writes,
# starts a program or reads a list of files (--files0-from, file -f).
SUMS = Row("bt", longs=_longs("tag binary text"))
GREP = Row("ivnclLowxqshHrREFGabI", {"A": "n", "B": "n", "C": "n", "m": "n", "e": "t"},
           _longs("line-number ignore-case recursive count files-with-matches only-matching invert-match word-regexp "
                  "fixed-strings extended-regexp no-messages with-filename no-filename", include="t", exclude="t",
                  exclude_dir="t", color="?", max_count="n", context="n", after_context="n", before_context="n"),
           what="search", first=1, least=1, deep="rR", follows="R")
NONE = Row(what="", most=0)
LS = "aAlhrtSRd1isFpngGocuLHkmxCqB"
DU = "shackmxHP"
ROWS = {
    "ls": Row(LS, longs=_longs("", color="?"), what="list", bare=True, deep="R", follows="L"),
    "cat": Row("nbsve"),
    "head": Row("", {"n": "n", "c": "n"}, _longs("", lines="n", bytes="n"), dash_number=True),
    "tail": Row("qv", {"n": "n", "c": "n"}, _longs("quiet", lines="n", bytes="n"), dash_number=True),
    "wc": Row("lwcmL"),
    "sort": Row("nrufbdghiMVsc", {"k": "k", "t": "c"},
                _longs("numeric-sort reverse unique human-numeric-sort version-sort ignore-case stable", key="k",
                       field_separator="c")),
    # A second file is written.
    "uniq": Row("cdui", {"f": "n", "s": "n"}, _longs("count repeated unique"), most=1),
    "cut": Row("s", {"d": "c", "f": "l", "c": "l", "b": "l"}),
    "tr": Row("dscC", what="", least=1, most=2),
    "grep": GREP, "egrep": GREP, "fgrep": GREP,
    "du": Row(DU, {"d": "n"}, what="list", bare=True, deep="*", totals=("-s",)),
    # Always deep: given a folder and a file, it reads a file of the folder that nobody named.
    "diff": Row("ucyqrsiwbBaN", {"U": "n", "C": "n", "W": "n"},
                _longs("brief side-by-side recursive ignore-all-space ignore-case", unified="?", color="?"),
                least=2, most=2, deep="*", follows="*"),
    "cmp": Row("ls", least=2, most=2),
    "comm": Row("123", least=2, most=2),
    "paste": Row("s", {"d": "t"}),
    "nl": Row("", {"b": "t", "n": "t", "w": "n", "s": "t"}, most=1),
    "column": Row("t", {"s": "t"}), "rev": Row(), "fold": Row("s", {"w": "n"}),
    "od": Row("cxbdov", {"A": "t", "t": "t", "N": "n", "j": "n"}), "hexdump": Row("Cv", {"n": "n", "s": "n"}),
    "md5sum": SUMS, "sha1sum": SUMS, "sha256sum": SUMS, "sha512sum": SUMS, "cksum": Row(),
    "shasum": Row("b", {"a": "n"}),
    "file": Row("bihL", longs=_longs("brief mime mime-type"), least=1),
    "basename": Row("a", {"s": "t"}, what="", least=1), "dirname": Row(what="", least=1),
    "realpath": Row(what="look", least=1), "readlink": Row("fn", what="look", least=1),
    # hostname with a word sets the name.
    "whoami": NONE, "uptime": NONE, "arch": NONE, "hostname": NONE, "groups": NONE,
    "uname": Row("asnrvmp", what="", most=0), "id": Row("ugnGr", what="", most=1), "pwd": Row("PL", what="", most=0),
    "seq": Row("w", {"s": "t"}, what="", least=1, most=3),
    # NAME=VALUE sets one.
    "sysctl": Row("n", what="", least=1, forms=r"[A-Za-z][A-Za-z0-9_.]*"),
    "which": Row("a", what="", least=1),
}
LINUX = {
    "ls": Row(LS, longs=_longs("all almost-all human-readable recursive directory reverse size full-time "
                               "group-directories-first", color="?", sort="t", time="t", time_style="t"),
              what="list", bare=True, deep="R", follows="L"),
    "cat": Row("nbsveA"),
    "head": Row("qv", {"n": "n", "c": "n"}, _longs("quiet", lines="n", bytes="n"), dash_number=True),
    "wc": Row("lwcmL", longs=_longs("lines words bytes chars")),
    "cut": Row("s", {"d": "c", "f": "l", "c": "l", "b": "l"}, _longs("", delimiter="c", fields="l")),
    "cmp": Row("ls", {"n": "n"}, least=2, most=2),
    "du": Row(DU, {"d": "n"}, _longs("summarize human-readable apparent-size total all", max_depth="n"), what="list",
              bare=True, deep="*", totals=("-s", "--summarize")),
    "df": Row("hkiTHPalm", longs=_longs("human-readable print-type total"), what="look"),
    "stat": Row("ftL", {"c": "t"}, _longs("", format="t", printf="t"), what="look", least=1),
    # A word with no + sets the clock.
    "date": Row("uRI", {"d": "t"}, _longs("utc", date="t", iso_8601="?"), what="", most=1, forms=r"(?s)\+.*"),
    "tac": Row(), "b2sum": SUMS, "nproc": Row(longs=_longs("all"), what="", most=0),
    "free": Row("hmgkbtw", what="", most=0), "lscpu": NONE, "lsblk": Row("faplStm", {"o": "t"}, what="", most=0),
    "tree": Row("adfshCFpugi", {"L": "n", "I": "t", "P": "t"}, _longs("dirsfirst du noreport"), what="list", bare=True,
                deep="*"),
}
DARWIN = {
    "tail": Row("qvr", {"n": "n", "c": "n"}, _longs("quiet", lines="n", bytes="n"), dash_number=True),
    "df": Row("hkigHPalm", what="look"),
    "stat": Row("xLlnrs", {"f": "t", "t": "t"}, what="look", least=1),
    "date": Row("u", what="", most=1, forms=r"(?s)\+.*"),
    "md5": Row("qr"), "vm_stat": NONE,
    "sw_vers": Row(what="", most=1, forms=r"-productVersion|-productName|-buildVersion"),
}
# Without the letters that show programs' environment: -E on macOS, a bare e on Linux. Linux' ps reads its words again
# without their - when they do not fit together (ps -ef -o args; procps, parser.c, arg_parse), so -e is run as -A.
PS_WORDS = re.compile(r"-[AaefjlwxT]+|a?x?u?x?w{0,2}")
PS_LINUX = re.compile(r"--sort=-?[%a-z]+|--no-headers")
PS_COLUMNS = {"pid", "ppid", "user", "uid", "comm", "args", "cmd", "command", "%cpu", "pcpu", "%mem", "pmem", "rss",
              "vsz", "etime", "time", "stat", "state", "start", "lstart", "tty", "tt", "pgid", "ni", "nice", "pri"}
FIND_VALUED = {"-name", "-iname", "-path", "-ipath", "-wholename", "-type", "-maxdepth", "-mindepth", "-mtime", "-mmin",
               "-atime", "-ctime", "-size", "-perm", "-user", "-group", "-regex", "-iregex"}
FIND_BARE = {"-empty", "-print", "-print0", "-ls", "-not", "!", "-o", "-or", "-a", "-and", "(", ")", "-prune", "-xdev",
             "-mount", "-true", "-false", "-quit"}
FIND_LINUX = {"-readable", "-writable", "-executable"}
TEST_FILE = {"-e", "-f", "-d", "-r", "-w", "-x", "-s", "-L", "-h"}
TEST_COMPARES = {"=", "!=", "-eq", "-ne", "-lt", "-le", "-gt", "-ge"}

# ---------------------------------------------------------------- words


class Word(str):
    """A word after quotes: its text, and which of its characters were an unquoted * or ?."""
    globs: frozenset = frozenset()


BLANK = " \t"
# What ends a word, where ~, [, ] or ! must stand alone.
ENDS = re.compile(r"[\s;|&]|$")
PLAIN = re.compile(r"[A-Za-z0-9_\-./,:=+@%^]")
VARIABLE = re.compile(r"\$(?:(HOME|PWD)(?![A-Za-z0-9_])|\{(HOME|PWD)\})")
# After a $ inside double quotes, what makes it an expansion.
EXPANDS = re.compile(r"[A-Za-z0-9_{(\['@*#?$!-]")
REDIRECTION = re.compile(r"(2>&1|[12]?> ?/dev/null)(?=[\s|;&]|$)|<(?![<>&(])(?=.)", re.DOTALL)
SPLITS = re.compile(r"[\s*?\[]")


def lex(text: str, home: str, cwd: str) -> list:
    """The command's words (Word), its joiners as (joiner,), "< FILE" as ("<",) before its word, and the other
    redirections as ("to", written)."""
    out: list = []
    said, globs, started, i = "", set(), False, 0

    def end() -> None:
        nonlocal said, globs, started
        if started:
            word = Word(said)
            word.globs = frozenset(globs)
            out.append(word)
        said, globs, started = "", set(), False

    def variable(at: int) -> tuple[str, int]:
        found = VARIABLE.match(text, at)
        if not found:
            raise Asks("an expansion")
        return (home if "HOME" in found[0] else cwd), found.end()

    while i < len(text):
        c, after = text[i], text[i + 1:i + 2]
        if c in BLANK:
            end()
            i += 1
        elif c in "|&;\n":
            end()
            joiner = c + after if c + after in ("&&", "||") else c
            if joiner == "&" or c + after in ("|&", ";;"):
                raise Asks("a command left in the background, or a case")
            out.append((joiner,))
            i += len(joiner)
        elif c in "<>" or (c == "2" and after == ">" and not started):
            found = REDIRECTION.match(text, i)
            if started or not found:
                raise Asks("a redirection")
            out.append(("to", found[1].replace(" ", "")) if found[1] else ("<",))
            i = found.end()
        elif c == "'":
            close = text.find("'", i + 1)
            if close < 0:
                raise Asks("an open quote")
            said, started, i = said + text[i + 1:close], True, close + 1
        elif c == '"':
            got, i = _quoted(text, i + 1, variable)
            said, started = said + got, True
        elif c == "\\" and after == "\n" and not started:
            i += 2
        elif c == "\\":
            if not after or not after.isprintable():
                raise Asks("an escape")
            said, started, i = said + after, True, i + 2
        elif c == "$":
            value, i = variable(i)
            if SPLITS.search(value):
                raise Asks("a folder whose name splits into words")
            said, started = said + value, True
        elif c == "~" and not started and (after == "/" or ENDS.match(after)):
            said, started, i = home, True, i + 1
        elif c in "[]!" and not started and ENDS.match(after):
            said, started, i = c, True, i + 1
        elif c in "*?":
            globs.add(len(said))
            said, started, i = said + c, True, i + 1
        elif PLAIN.match(c) or (ord(c) > 127 and c.isprintable()):
            said, started, i = said + c, True, i + 1
        else:
            raise Asks(f"the character {c!r}")
    end()
    return out


def _quoted(text: str, i: int, variable) -> tuple[str, int]:
    """The text of a double-quoted string that begins at `i`, and where it ends."""
    said = ""
    while i < len(text):
        c, after = text[i], text[i + 1:i + 2]
        if c == '"':
            return said, i + 1
        if c == "`":
            raise Asks("a substitution")
        if c == "$" and EXPANDS.match(after):
            value, i = variable(i)
            said += value
        elif c == "\\" and after == "\n":
            raise Asks("a line joined inside quotes")
        elif c == "\\" and after in ("$", "`", '"', "\\"):
            said, i = said + after, i + 2
        else:
            said, i = said + c, i + 1
    raise Asks("an open quote")


def quote(word: str) -> str:
    return "'" + word.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------- patterns


def _names(folder: str) -> list[str]:
    try:
        return os.listdir(folder)
    except OSError:
        return []


def expand(word: Word, cwd: str, looked: list[str]) -> list[str]:
    """What bash would put for a pattern: the names in order, dot files left out; the word itself when nothing matches.
    `looked` gets each folder whose names it read, which is judged like any other."""
    if not word.globs:
        return [str(word)]
    found, at, pieces = [""], 0, word.split("/")
    for k, piece in enumerate(pieces):
        globs = {g - at for g in word.globs if at <= g < at + len(piece)}
        at += len(piece) + 1
        slash = "" if k == len(pieces) - 1 else "/"
        if not globs:
            found = [base + piece + slash for base in found
                     if not base or os.path.lexists(posixpath.join(cwd, base + piece))]
            continue
        # ** is bash's globstar; more than four in one name takes too long to match.
        if "**" in piece or len(globs) > 4:
            raise Asks("a double pattern")
        rule = re.compile(fnmatch.translate("".join(
            c if j in globs or c not in "*?[" else f"[{c}]" for j, c in enumerate(piece))))
        matched = []
        for base in found:
            folder = posixpath.join(cwd, base)
            looked.append(folder)
            for name in _names(folder):
                if not rule.match(name) or (name.startswith(".") and not piece.startswith(".")) or (
                        slash and not os.path.isdir(posixpath.join(folder, name))):
                    continue
                if UNQUOTABLE.search(name):
                    raise Asks("a file whose name bash cannot be given")
                matched.append(base + name + slash)
                if len(matched) > MATCHES_MOST:
                    raise Asks("a pattern that matches too many files")
        found = matched
    return sorted(found) or [str(word)]


# ---------------------------------------------------------------- options


@dataclass
class Given:
    """A program's words as getopt reads them."""
    opts: list[str] = field(default_factory=list)
    operands: list[str] = field(default_factory=list)
    deep: bool = False
    # What -e gave: grep's patterns, or sed's scripts.
    by_e: list[str] = field(default_factory=list)


def _valued(kind: str, value: str | None) -> str:
    if value is None or not VALUES[kind].fullmatch(value):
        raise Asks("an option's value")
    return value


def options(row: Row, words: list[str]) -> Given:
    """`words` sorted by the program's row; one the row does not hold, or a shortened one, asks."""
    got, rest = Given(deep=row.deep == "*"), iter(words)
    for word in rest:
        if word == "--":
            got.operands += rest
        elif not word.startswith("-") or word == "-" or (row.forms and re.fullmatch(row.forms, word)):
            got.operands.append(word)
        elif row.dash_number and re.fullmatch(r"-\d+", word):
            got.opts.append(word)
        elif word.startswith("--"):
            got.opts.append(_long(row, word, rest))
            got.deep = got.deep or word == "--recursive"
        else:
            _short(row, word, rest, got)
    return got


def _long(row: Row, word: str, rest) -> str:
    name, given, value = word.partition("=")
    kind = row.longs.get(name)
    if kind is None or (kind == "" and given):
        raise Asks(f"the option {name}")
    if kind == "" or (kind == "?" and not given):
        return name
    return f"{name}={_valued(kind, value if given else next(rest, None))}"


def _short(row: Row, word: str, rest, got: Given) -> None:
    """One word of short options, the last of which may take the rest of the word or the next one."""
    for at, letter in enumerate(word[1:], 2):
        if letter in row.values:
            value = _valued(row.values[letter], word[at:] or next(rest, None))
            got.opts += [f"-{letter}", value]
            if letter == "e":
                got.by_e.append(value)
            return
        if letter not in row.flags:
            raise Asks(f"the option -{letter}")
        got.deep = got.deep or letter in row.deep
        got.opts.append(f"-{letter}")


# ---------------------------------------------------------------- sed's and awk's programs

# A pattern between two /, for sed and awk. A set in brackets has no / in it, which ends the pattern in some of them, no ]
# first, which does not end the set, and no [ but a class's, since gawk waits for one more ] after any [: it meets.
_SET = r"\[(?!\^?\])\^?(?:\[:[a-z]+:\]|\\[nrt]|[^\]/\\\[\n])+\]"
_PATTERN = rf"(?:[^/\\\[\n]|\\[^\n]|{_SET})"
SED_ADDRESS = re.compile(rf"\d+|\$|/{_PATTERN}+/")
SED_COMMAND = re.compile(rf"[pdqDPhHgGxnN=]|s/{_PATTERN}+/{_PATTERN}*/[gpiI\d]*")
SPACE = re.compile(r"[ \t]*")


def sed_reads(code: str) -> bool:
    """A script of plain sed commands: an address or two, one command, a semicolon. One pass, left to right, so no
    line takes long."""
    at = 0
    while at < len(code):
        at = SPACE.match(code, at).end()
        first = SED_ADDRESS.match(code, at)
        if first:
            at = first.end()
            if code[at:at + 1] == ",":
                second = SED_ADDRESS.match(code, at + 1)
                if not second:
                    return False
                at = second.end()
        at = SPACE.match(code, at).end()
        if code[at:at + 1] == "!":
            at = SPACE.match(code, at + 1).end()
        command = SED_COMMAND.match(code, at)
        if not command:
            return False
        at = SPACE.match(code, command.end()).end()
        if code[at:at + 1] not in ("", ";"):
            return False
        at += 1
    return bool(code)


AWK_VALUES = {"NR", "NF", "FNR", "FS", "OFS", "RS", "ORS", "FILENAME"}
AWK_KEYWORDS = {"BEGIN", "END", "print", "printf", "if", "else", "for", "in", "while", "next", "exit", "delete"}
# What may stand before a parenthesis: a function that only computes, or a keyword.
AWK_CALLS = {"length", "substr", "split", "index", "toupper", "tolower", "sprintf", "int", "gsub", "sub", "match",
             "sqrt", "log", "exp"}
AWK_BEFORE_PAREN = AWK_CALLS | {"if", "for", "while", "print", "printf", "in", "exit"}
AWK_NEVER = {"getline", "function", "func", "system", "close", "fflush", "nextfile", "switch", "do"}
AWK_TOKEN = re.compile(r"""\s+|"(?:[^"\\\n]|\\[^\n])*"|\d+(?:\.\d+)?|[A-Za-z_]\w*|&&|\|\||[-+*%^!=<>]=|\+\+|--|"""
                       r"""[-+*/%^=!<>~?:;,$(){}\[\]]""")
AWK_REGEX = re.compile(rf"/{_PATTERN}+/")
# After one of these a / begins a pattern, after a value it divides, and after anything else it asks: gawk goes by the
# grammar there and mawk by the word before (scan.c, can_precede_div), so after if (x) one hides what the other runs. A /=
# asks too: after a value that takes no other, as in 1/=")/, it begins a pattern in gawk.
AWK_STARTS = ("", "{", "}", "(", ";", ",", "~", "!", "&&", "||")
AWK_CONTROL = {"if", "for", "while"}


def awk_reads(code: str) -> bool:
    """An awk program that only computes and prints: no output to a file or a pipe, no command, no other file read."""
    at, last = 0, ""
    # Each open { or (, with the word before a (: "(if" for an if's.
    opened: list[str] = []
    while at < len(code):
        if code[at] == "/" and last in AWK_STARTS:
            found = AWK_REGEX.match(code, at)
            if found and '"' in found[0]:
                return False
        elif code[at] == "/" and (last in AWK_KEYWORDS | AWK_CALLS or code[at + 1:at + 2] == "="
                                  or not re.match(r"[\w)\]]", last[-1:])):
            return False
        else:
            found = AWK_TOKEN.match(code, at)
        if not found:
            return False
        token, at = found[0], found.end()
        if token.isspace():
            last = ";" if "\n" in token and last not in AWK_CONTROL else last
            continue
        inside = opened[-1][0] if opened else ""
        if re.match(r"[A-Za-z_]", token):
            called = code[at:at + 1] == "(" or (
                token not in AWK_KEYWORDS | AWK_VALUES and code[at:].lstrip(BLANK).startswith("("))
            if (called and token not in AWK_BEFORE_PAREN) or token in AWK_NEVER or (
                    token.isupper() and len(token) > 1 and token not in AWK_KEYWORDS | AWK_VALUES):
                return False
            # for (;; print 1 > "x") writes: only a comparison's > is let through in parentheses.
            if token in ("print", "printf") and inside == "(":
                return False
        elif token == ">" and inside == "{":
            return False
        elif token in ("(", "{"):
            opened.append("{" if token == "{" else f"({last}")
        elif token in (")", "}"):
            if inside + token not in ("()", "{}"):
                return False
            before = opened.pop()[1:]
            # After if (x) comes a statement, not a value.
            last = before if before in AWK_CONTROL else token
            continue
        last = "/" if token[0] == "/" else token
    return not opened


# What of jq reads a module, the environment or a file's name.
JQ_REACHES = re.compile(r"\b(import|include|modulemeta|get_search_list|input_filename|env|ENV)\b|\$\s*__")

# ---------------------------------------------------------------- one program

# What a command does to places: (Act.what, the words that name them, whether it goes down folders).
Taken = list[tuple[str, list[str], bool]]


def _sed(args: list[str]) -> tuple[list[str], Taken]:
    got = options(Row("nE", {"e": "t"}), args)
    codes = got.by_e or got.operands[:1]
    if not codes or not all(map(sed_reads, codes)):
        raise Asks("a sed script")
    return [*got.opts, "--", *got.operands], [("read", got.operands[0 if got.by_e else 1:], False)]


def _awk(args: list[str]) -> tuple[list[str], Taken]:
    got = options(Row("", {"F": "t", "v": "t"}), args)
    code, files = got.operands[:1], got.operands[1:]
    if not code or not awk_reads(code[0]) or any("=" in file for file in files):
        raise Asks("an awk program")
    return [*got.opts, "--", *got.operands], [("read", files, False)]


def _jq(args: list[str]) -> tuple[list[str], Taken]:
    got = options(Row("rcnsSMj"), args)
    # jq takes an option anywhere among its words.
    if not got.operands or JQ_REACHES.search(got.operands[0]) or any(w.startswith("-") for w in got.operands):
        raise Asks("a jq program")
    return [*got.opts, *got.operands], [("read", got.operands[1:], False)]


def _ps(args: list[str]) -> tuple[list[str], Taken]:
    rest = iter(args)
    for word in rest:
        if word == "-p":
            if not re.fullmatch(r"\d+(,\d+)*", next(rest, "")):
                raise Asks("a process of ps")
        elif word in ("-o", "-eo", "-Ao"):
            if not all(column.rstrip("=") in PS_COLUMNS for column in next(rest, "").split(",")):
                raise Asks("a column of ps")
        elif not (word and PS_WORDS.fullmatch(word)) and not (SYSTEM == "linux" and PS_LINUX.fullmatch(word)):
            raise Asks("an option of ps")
    return [word.replace("e", "A") if re.fullmatch(r"-[a-zA-Z]+", word) else word for word in args], []


def _find(args: list[str]) -> tuple[list[str], Taken]:
    at = next((i for i, word in enumerate(args) if word.startswith(("-", "(", "!", ")", ","))), len(args))
    roots, rest = args[:at] or ["."], iter(args[at:])
    linux = SYSTEM == "linux"
    for word in rest:
        if word in FIND_VALUED or (linux and word == "-printf"):
            if next(rest, None) is None:
                raise Asks("an unfinished find")
        elif word not in FIND_BARE and not (linux and word in FIND_LINUX):
            raise Asks(f"find with {word}")
    return [*roots, *args[at:]], [("list", roots, True)]


def _printf(args: list[str]) -> tuple[list[str], Taken]:
    if not args or args[0].startswith("-"):
        raise Asks("an option of printf")
    return args, []


def _test(args: list[str]) -> tuple[list[str], Taken]:
    core = args[1:] if args[:1] == ["!"] else args
    if len(core) == 2 and core[0] in TEST_FILE:
        return args, [("look", core[1:], False)]
    if len(core) == 2 and core[0] in ("-z", "-n") and not core[1].startswith("-"):
        return args, []
    if len(core) == 3 and core[1] in TEST_COMPARES and not any(w.startswith(("-", "(", "!")) for w in core[::2]):
        return args, []
    raise Asks("a test")


def _bracket(args: list[str]) -> tuple[list[str], Taken]:
    if args[-1:] != ["]"]:
        raise Asks("a [ with no ]")
    return [*_test(args[:-1])[0], "]"], _test(args[:-1])[1]


# Programs whose words are no plain list of options and files.
OWN_RULES = {"sed": _sed, "awk": _awk, "jq": _jq, "ps": _ps, "find": _find, "printf": _printf, "test": _test,
             "[": _bracket}
# Those that run a program written in their words, which only a proven wall lets go without a question (read._bash).
LANGUAGES = ("awk", "sed", "jq")
SAME_AS = {"egrep": ("grep", ["-E"]), "fgrep": ("grep", ["-F"])}


def rows() -> dict[str, Row]:
    """This system's programs with a row."""
    return {**ROWS, **(LINUX if SYSTEM == "linux" else DARWIN)}


def names() -> list[str]:
    """The programs whose plain commands go without a question on this system, for the tool's own description."""
    return sorted({*rows(), *OWN_RULES, "echo"} - {"[", *LANGUAGES})


def _no_links(folders: list[str], cwd: str) -> None:
    """Asks when a folder holds a link, or more than can be looked through: what follows it reads a place nobody named,
    and all that place holds."""
    for folder in folders:
        found = _walk(posixpath.join(cwd, folder))
        if found is None or any(map(os.path.islink, found)):
            raise Asks("a folder whose links it would follow")


def _by_row(row: Row, args: list[str], cwd: str) -> tuple[list[str], Taken]:
    got = options(row, args)
    first = 0 if got.by_e else row.first
    if not row.least - row.first + first <= len(got.operands) <= row.most:
        raise Asks("too few or too many words")
    if row.forms and not all(re.fullmatch(row.forms, word) for word in got.operands):
        raise Asks("a word that is no format")
    taken: Taken = []
    if row.what:
        files = got.operands[first:]
        if any(file.startswith("+") for file in files):
            # sort +1, tail +1: an option's old form.
            raise Asks("a word that begins with +")
        named = [file for file in files if file != "-"]
        if named or row.bare or (got.deep and row.what == "search"):
            taken.append(("look" if set(row.totals) & set(got.opts) else row.what, named or ["."], got.deep))
        if got.deep and (row.follows == "*" or any(opt[1:] in row.follows for opt in got.opts if re.fullmatch("-.", opt))):
            _no_links(named or ["."], cwd)
    return [*got.opts, *(["--"] if got.operands and not row.forms else []), *got.operands], taken


def program(name: str) -> str:
    """The system's own program of this name, by its full path; "" when there is none, when anyone but root could have
    put it there, or when it is one of MANY_IN_ONE."""
    for folder in SYSTEM_DIRS:
        path = f"{folder}/{name}"
        if not os.path.isfile(path):
            continue
        real = os.path.realpath(path)
        held = [os.stat(place) for place in (folder, real, os.path.dirname(real))]
        safe = all(info.st_uid == 0 and not info.st_mode & 0o022 for info in held)
        return path if safe and not _many_in_one(real) else ""
    return ""


def _many_in_one(real: str) -> bool:
    """A name of BusyBox (busybox.suid too) or Toybox, or a second name of its file, as `busybox --install` makes."""
    ones = [f"{folder}/{one}" for folder in SYSTEM_DIRS for one in MANY_IN_ONE]
    return os.path.basename(real).startswith(MANY_IN_ONE) or any(
        os.path.isfile(one) and os.path.samefile(real, one) for one in ones)


def _one(words: list[Word], cwd: str) -> tuple[str, list[Act]]:
    """One command's text rebuilt, and its acts."""
    name = str(words[0])
    if words[0].globs:
        raise Asks("a program named by a pattern")
    if "/" in name:
        folder, _, name = name.rpartition("/")
        if folder not in SYSTEM_DIRS:
            raise Asks("a program outside the system's folders")
    given = words[1:]
    if name == "command" and given[:1] == ["-v"]:
        # Answered by a program, not by the shell's own names.
        name, given = "which", given[1:]
    looked: list[str] = []
    if name == "echo":
        said = [w for word in given for w in expand(word, cwd, looked)]
        return " ".join(map(quote, [name, *said])), _acts([("list", looked, False)], cwd, name)
    row = rows().get(name)
    if row is None and name not in OWN_RULES:
        raise Asks(f"the program {name[:40]}")
    called, extra = SAME_AS.get(name, (name, []))
    path = program(called)
    if not path:
        raise Asks(f"{called}, which is not among the system's own programs")
    args = [w for word in given for w in expand(word, cwd, looked)]
    args, taken = OWN_RULES[name](args) if row is None else _by_row(row, args, cwd)
    acts = _acts([*taken, ("list", looked, False)], cwd, path)
    # Always one act that names the program, for the person's own rules about programs.
    return " ".join(map(quote, [path, *extra, *args])), acts or [
        Act("read", FACTS.get(name, "text"), f"runs {name}", program=path)]


# ---------------------------------------------------------------- places

# Paths that are something else to the app than to the command, or no file of the path's own: the command's own folder and
# files (/proc/self/cwd), bash's and gawk's connections; and macOS' name for a part of a file, which hides the file's.
ELSEWHERE = re.compile(r"/(?:dev/(?:fd|std(?:in|out|err)|tcp|udp)|proc/(?:thread-)?self|inet[46]?)(?:/|$)")
FORKS = "/..namedfork/"
VERBS = {"read": "reads", "search": "searches", "list": "lists", "look": "looks at"}


def _acts(taken: Taken, cwd: str, by: str = "") -> list[Act]:
    acts = []
    for what, words, deep in taken:
        places = [_place(word, cwd) for word in words if word != "-"]
        if places:
            acts.append(Act("read", what, f"{VERBS[what]} {_some(places)}", paths=places, recurse=deep,
                            globs=list(places), program=by))
    return acts


def _place(word: str, cwd: str) -> str:
    """The place a word names, as the system will open it: a .. after a link goes where the link does."""
    raw = posixpath.join(cwd, word)
    place = "/" + posixpath.normpath(raw).lstrip("/")
    if ELSEWHERE.match(place) or FORKS in raw.casefold():
        raise Asks("a path that is no file of its own")
    if ".." in raw.split("/") and os.path.realpath(raw) != os.path.realpath(place):
        raise Asks("a path that goes up through a link")
    return place


# ---------------------------------------------------------------- the whole command


def _started_in(command: str, tokens: list, cwd: str) -> tuple[list, str, list[Act]]:
    """`cd FOLDER &&` at the start of `command` taken off: what is left, the folder it runs in, and the act of going there."""
    if not tokens or tokens[0] != "cd":
        return tokens, cwd, []
    if len(tokens) < 4 or not isinstance(tokens[1], Word) or tokens[2] != ("&&",) or tokens[1].globs or (
            not tokens[1] or tokens[1].startswith("-") or ".." in tokens[1].split("/")):
        raise Asks("a change of folder other than one cd FOLDER && at the start")
    folder = _place(tokens[1], cwd)
    if "PWD" in command:
        raise Asks("$PWD after a change of folder")
    if not os.path.isdir(folder):
        raise Asks("a folder that is not there")
    return tokens[3:], folder, _acts([("list", [folder], False)], cwd)


def plain(command: str, cwd: str, home: str) -> Reading:
    """Reads one bash command to be run in `cwd`, or raises `Asks`. The reading's `script` is what is run, in the
    reading's own `cwd`."""
    if SYSTEM not in SYSTEMS:
        raise Asks("this system, whose programs are not known")
    if len(command) > COMMAND_MAX:
        raise Asks(f"more than {COMMAND_MAX} characters")
    if any(not c.isprintable() and c not in "\n\t" and unicodedata.category(c) != "Zs" for c in command):
        raise Asks("a character that does not show")
    tokens, cwd, acts = _started_in(command, lex(command.strip(" \t\n"), home, cwd), cwd)
    out: list[str] = []
    words: list[Word] = []
    redirections: list[str] = []

    def close() -> None:
        if not words:
            raise Asks("an empty command")
        text, did = _one(words, cwd)
        acts.extend(did)
        out.append(" ".join([text, *redirections]))
        words.clear()
        redirections.clear()

    rest = iter(tokens)
    for token in rest:
        if isinstance(token, Word):
            words.append(token)
        elif token == ("<",):
            file = next(rest, None)
            if not isinstance(file, Word) or file.globs or not file:
                raise Asks("a redirection")
            acts += _acts([("read", [f"./{file}" if file == "-" else str(file)], False)], cwd)
            redirections.append("< " + quote(file))
        elif token[0] == "to":
            redirections.append(token[1])
        else:
            close()
            out.append(token[0].replace("\n", ";"))
    if words or redirections:
        close()
    elif not out or out[-1] != ";":
        raise Asks("an unfinished command")
    return Reading(command, cwd, acts, [], script=" ".join(out))
