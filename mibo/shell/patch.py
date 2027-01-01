"""Codex's apply_patch format, parsed and applied to text as Codex rust-v0.158.0 does (codex-rs/apply-patch: parser.rs,
seek_sequence.rs, file_update.rs), ported from dsh's fs-patch (src/parse.ts, src/apply.ts), which pins those semantics:
MIT License, Copyright (c) 2026 DeepSeek, its Codex parts Apache License 2.0, Copyright 2025 OpenAI (see NOTICE).
Every hunk is found in the original text before a result is made, so one that does not match changes nothing."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from mibo.shell import loose

BEGIN, END, EOF = "*** Begin Patch", "*** End Patch", "*** End of File"
MOVE, ADD, DELETE, UPDATE = "*** Move to: ", "*** Add File: ", "*** Delete File: ", "*** Update File: "
_WRAPS = ("<<EOF", "<<'EOF'", '<<"EOF"')


class PatchError(ValueError):
    """A patch that is not written in the format, at a line of the text as given."""

    def __init__(self, line: int, reason: str):
        super().__init__(f"Invalid patch at line {line}: {reason}")


@dataclass
class Hunk:
    line: int
    old: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    context: str | None = None
    eof: bool = False


@dataclass
class Op:
    kind: str
    path: str
    line: int
    content: str = ""
    hunks: list[Hunk] = field(default_factory=list)
    move_to: str = ""


def _lines(patch: str) -> list[tuple[str, int]]:
    """The patch's lines with their numbers in the text as given, a heredoc around it taken off."""
    offset = patch[:len(patch) - len(patch.lstrip())].count("\n")
    lines = [(text, offset + n + 1) for n, text in enumerate(re.split(r"\r?\n", patch.strip()))]
    if lines[0][0] in _WRAPS and lines[-1][0].endswith("EOF") and len(lines) >= 4:
        lines = lines[1:-1]
    if lines[0][0].strip() != BEGIN:
        raise PatchError(lines[0][1], f"Expected '{BEGIN}'")
    if lines[-1][0].strip() != END:
        raise PatchError(lines[-1][1], f"Expected '{END}'")
    return [(text.removesuffix("\r") if n < len(lines) - 1 else text, number) for n, (text, number) in enumerate(lines)]


def _empty(hunk: Hunk) -> bool:
    return not hunk.old and not hunk.new


def _ensure(op: Op | None, line: int) -> None:
    if op is None or op.kind != "update":
        return
    if not op.hunks:
        raise PatchError(op.line, f"Update for '{op.path}' requires at least one hunk")
    if _empty(op.hunks[-1]):
        raise PatchError(line, "Update hunk must contain context, added, or removed lines")


def _update(op: Op, raw: str, number: int) -> None:
    text = raw.rstrip()
    previous = op.hunks[-1] if op.hunks else None
    marker = text == "@@" or text.startswith("@@ ")
    if previous and previous.eof:
        if not text:
            return
        if not marker:
            raise PatchError(number, f"Expected '@@' after '{EOF}'")
    if previous is None and not op.move_to and text.startswith(MOVE):
        op.move_to = text[len(MOVE):]
        return
    if marker:
        if previous is not None and _empty(previous):
            raise PatchError(number, "Update hunk must contain context, added, or removed lines")
        op.hunks.append(Hunk(number, context=text[3:] if text.startswith("@@ ") else None))
        return
    if text == EOF:
        if previous is not None:
            if _empty(previous):
                raise PatchError(number, "Update hunk must contain context, added, or removed lines")
            previous.eof = True
        return
    prefix = raw[:1]
    if raw and prefix not in (" ", "+", "-"):
        raise PatchError(number, "Expected a context (' '), added ('+'), removed ('-') line, or '@@'")
    if previous is None:
        previous = Hunk(number)
        op.hunks.append(previous)
    content = raw[1:]
    if prefix != "+":
        previous.old.append(content)
    if prefix != "-":
        previous.new.append(content)


def parse(patch: str) -> list[Op]:
    """The patch's file operations in order; PatchError where it is not written in the format."""
    lines = _lines(patch)
    ops: list[Op] = []
    ended = False
    for n, (raw, number) in enumerate(lines[1:], 1):
        op = ops[-1] if ops else None
        final = n == len(lines) - 1
        header = raw.rstrip() if op is not None and op.kind == "update" and not final else raw.strip()
        if ended and not final:
            if raw.strip():
                raise PatchError(number, f"Unexpected content after '{END}'")
            continue
        if header == END:
            _ensure(op, number)
            ended = True
        elif header.startswith(ADD):
            _ensure(op, number)
            ops.append(Op("add", header[len(ADD):], number))
        elif header.startswith(DELETE):
            _ensure(op, number)
            ops.append(Op("delete", header[len(DELETE):], number))
        elif header.startswith(UPDATE):
            _ensure(op, number)
            ops.append(Op("update", header[len(UPDATE):], number))
        elif op is not None and op.kind == "add" and raw.startswith("+"):
            op.content += raw[1:] + "\n"
        elif op is not None and op.kind == "update":
            _update(op, raw, number)
        else:
            raise PatchError(number, "Expected an Add File, Delete File, or Update File header; added content must "
                                     "start with +")
    return ops


def paths(patch: str) -> list[str]:
    """Every path the patch names, a move's destination too; [] for one that cannot be parsed."""
    try:
        return [path for op in parse(patch) for path in (op.path, op.move_to) if path]
    except PatchError:
        return []


class Miss(ValueError):
    """A hunk whose lines are not in the file."""

    def __init__(self, hunk: Hunk, stage: str, pattern: list[str]):
        self.pattern = pattern
        what = f"the line '{pattern[0]}' after @@ is" if stage == "context" else "its - and ' ' lines are"
        super().__init__(f"the hunk at line {hunk.line} of the patch does not match: {what} not in the file as it is "
                         "(read it again)")


def applied(before: str, hunks: list[Hunk]) -> str:
    """`before`, with \\n line ends, changed by `hunks` (Codex's NormalizeToLf): each found from where the last ended,
    all against the original; a changed text ends with a line end. Miss for the first that is not found."""
    original = before.split("\n")
    if original[-1] == "":
        original.pop()
    swaps: list[tuple[int, int, list[str]]] = []
    at = 0
    for hunk in hunks:
        if hunk.context is not None:
            found = loose.seek(original, [hunk.context], at, False)
            if found is None:
                raise Miss(hunk, "context", [hunk.context])
            at = found + 1
        if not hunk.old:
            swaps.append((len(original) - 1 if original and original[-1] == "" else len(original), 0, hunk.new))
            continue
        pattern, new = hunk.old, hunk.new
        found = loose.seek(original, pattern, at, hunk.eof)
        if found is None and pattern[-1] == "":
            pattern = pattern[:-1]
            new = new[:-1] if new and new[-1] == "" else new
            found = loose.seek(original, pattern, at, hunk.eof)
        if found is None:
            raise Miss(hunk, "lines", hunk.old)
        swaps.append((found, len(pattern), new))
        at = found + len(pattern)
    lines = original
    # Reversed after a stable sort, so that insertions at one place keep the patch's order.
    for start, length, new in sorted(swaps, key=lambda swap: swap[0])[::-1]:
        lines = [*lines[:start], *new, *lines[start + length:]]
    if not lines or lines[-1] != "":
        lines.append("")
    return "\n".join(lines)
