"""Finding a change's old text when the exact match fails, as Codex's apply_patch seeks lines (codex-rs/apply-patch/src/
seek_sequence.rs, ported by dsh's fs-patch apply.ts): with trailing spaces left out, then outer spaces, then typographic
punctuation and spaces read as ASCII (data/punctuation.json). edit_file takes a loose match only where it is the one
there, so it is as safe as the exact one."""
from __future__ import annotations

import functools
import json

from mibo.home import PACKAGE_DIR


@functools.cache
def _table() -> dict[int, str]:
    data = json.loads((PACKAGE_DIR / "data" / "punctuation.json").read_text(encoding="utf-8"))
    return {ord(char): ascii_ for ascii_, chars in data["map"].items() for char in chars}


def plain(text: str) -> str:
    """`text` with its typographic punctuation and spaces as ASCII, one character for one."""
    return text.translate(_table())


# Codex's passes over a line, from the strictest; each is searched through before the next.
PASSES = (lambda s: s, str.rstrip, str.strip, lambda s: plain(s.strip()))


def seek(lines: list[str], pattern: list[str], start: int, eof: bool) -> int | None:
    """Where `pattern` first stands in `lines` at or after `start` by the strictest pass that finds it (Codex's
    seek_sequence); a hunk that ends the file is looked for at the end alone, even before `start`."""
    if not pattern:
        return start
    if len(pattern) > len(lines):
        return None
    last = len(lines) - len(pattern)
    first = last if eof else start
    for norm in PASSES:
        wanted = [norm(line) for line in pattern]
        for at in range(first, last + 1):
            if all(norm(lines[at + n]) == line for n, line in enumerate(wanted)):
                return at
    return None


def _lead(line: str) -> str:
    return line[:len(line) - len(line.lstrip())]


def _shift(rows: list[str], wanted: list[str]) -> str | None:
    """The indentation the file's lines have beyond the ones given, the same on every line that holds text; None where it
    differs, or the file's lines have less. The new text gets it too, so lines given without their indentation keep it."""
    shifts = {_lead(row)[:len(_lead(row)) - len(_lead(line))] if _lead(row).endswith(_lead(line)) else None
              for row, line in zip(rows, wanted) if line.strip()}
    return shifts.pop() if len(shifts) == 1 else None


def spans(text: str, old: str) -> tuple[list[tuple[int, int, str]], bool]:
    """Where `old`, not in `text` as written, stands in it by the first loose pass that finds it: whole lines with their
    trailing, then outer, spaces left out; any stretch with its punctuation read as ASCII; whole lines both ways. Each
    place with the indentation the new text's lines take on (`_shift`), and whether punctuation was read loosely
    (`styled`). ([], False) when no pass finds it."""
    rows = text.split("\n")
    starts, at = [], 0
    for row in rows:
        starts.append(at)
        at += len(row) + 1
    core = old.replace("\r\n", "\n")
    wanted = core.strip("\n").split("\n")

    def lined(norm) -> list[tuple[int, int, str]]:
        if not core.strip("\n"):
            return []
        found = []
        for first in range(len(rows) - len(wanted) + 1):
            held = [row.removesuffix("\r") for row in rows[first:first + len(wanted)]]
            if all(norm(row) == norm(line) for row, line in zip(held, wanted)) and (
                    shift := _shift(held, wanted)) is not None:
                last = first + len(wanted) - 1
                begin = starts[first] - (1 if core.startswith("\n") and first else 0)
                end = starts[last] + len(held[-1])
                if core.endswith("\n") and last + 1 < len(rows):
                    end = starts[last + 1]
                found.append((begin, end, shift))
        return found

    for norm in PASSES[1:3]:
        if found := lined(norm):
            return found, False
    flat, sought, found, at = plain(text), plain(old), [], 0
    while sought and (at := flat.find(sought, at)) >= 0:
        found.append((at, at + len(sought), ""))
        at += len(sought)
    return (found, True) if found else (lined(PASSES[3]), True)


def indented(new: str, shift: str) -> str:
    """`new` with `shift` before each of its lines that holds text."""
    return "\n".join(shift + line if line.strip() else line for line in new.split("\n")) if shift else new


# What may stand before an opening quote.
_OPENS = " \t\r\n([{\u2014\u2013"


def _curled(text: str, straight: str, left: str, right: str) -> str:
    out = []
    for n, char in enumerate(text):
        before, after = text[n - 1] if n else "", text[n + 1:n + 2]
        if char != straight:
            out.append(char)
        elif straight == "'" and before.isalpha() and after.isalpha():
            # An apostrophe.
            out.append(right)
        else:
            out.append(left if not before or before in _OPENS else right)
    return "".join(out)


def styled(new: str, found: str) -> str:
    """`new` with straight quotes made curly where the text it replaces has curly ones, as Claude Code's Edit keeps a
    file's quotes when it matched them loosely (its behaviour; the tools reference documents only the strict rule)."""
    if any(char in found for char in "\u201c\u201d"):
        new = _curled(new, '"', "\u201c", "\u201d")
    if any(char in found for char in "\u2018\u2019"):
        new = _curled(new, "'", "\u2018", "\u2019")
    return new


def respelled(lines: list[str], old: str) -> str:
    """`old` as a document's text (its read_file lines) spells it, where only its punctuation differs and it stands there
    once; "" otherwise. A Word document's AutoFormat puts curly quotes, dashes and non-breaking spaces in most of them."""
    text = "\n".join(lines)
    if old in text:
        return ""
    flat, sought = plain(text), plain(old)
    at = flat.find(sought)
    return text[at:at + len(old)] if sought and at >= 0 and flat.count(sought) == 1 else ""
