"""The files a turn gave the person (present_files, shell/library.py), shown in the app before they go anywhere
(madefiles.js): a card under the reply for each, and a panel beside the chat that shows one and saves a copy, opens
it, or puts it on the clipboard to be pasted into a mail or another chat.

Only what the turn's list in the library holds is reached, by the turn's name and the row's number: no path ever
comes from the page. Each file is looked at again at every call (library.place); one that is gone, one that is a
link, or one whose real place is never touched (grants.Places.blocked) is "gone", and nothing more is said. Text goes
out as JSON strings, a page's markup as its text, with what the chat masks masked (secretwords.mask).
"""
from __future__ import annotations

import logging
import os
import shutil
import struct
import sys

from mibo.shell import files, office
from mibo.shell.grants import norm
from mibo.shell.pstables import OPEN_RISKY
from mibo.store import media
from mibo.text import secretwords

logger = logging.getLogger("agent")

# The most of a file's text the panel shows: its first lines, within this many characters [own choice].
SHOWN_LINES = 400
SHOWN_CHARS = 200_000
# How the panel draws a kind of file as it looks (fileview.js), by its extension: a deck's slides, a document's pages,
# a sheet's or a CSV file's table, Markdown rendered. Any other text is shown as its text.
SHOWS = {".pptx": "deck", ".docx": "pages", ".xlsx": "sheets", ".csv": "sheets", ".tsv": "sheets",
         ".md": "markdown", ".markdown": "markdown"}
# The clipboard's list of files (CF_HDROP), and the copy Explorer marks it as ("Preferred DropEffect").
CF_HDROP = 15
DROPEFFECT_COPY = 1


def opens(name: str) -> bool:
    """Whether “Open” may start the file's own program: never for a file that runs code, installs or changes settings
    when opened (pstables.OPEN_RISKY), nor for one with no extension, which Windows runs or asks a program for."""
    ext = os.path.splitext(name)[1].lower()
    return bool(ext) and ext not in OPEN_RISKY


def _text(lines: list[str] | None, cut: bool = False) -> dict:
    """The first lines of a file's text for the panel, masked as the chat masks, and whether it goes on past them."""
    if lines is None:
        return {}
    whole = "\n".join(lines[:SHOWN_LINES])
    cut = cut or len(lines) > SHOWN_LINES or len(whole) > SHOWN_CHARS
    return {"lines": secretwords.mask(whole[:SHOWN_CHARS])[0].split("\n"), **({"cut": True} if cut else {})}


def _masked_runs(runs: list[dict]) -> list[dict]:
    """A paragraph's runs with what the chat masks masked: where a secret shows in its words, the paragraph's words
    are given as one run in its first run's look, masked."""
    words = "".join(run.get("t", "") for run in runs)
    hidden, found = secretwords.mask(words)
    if not found:
        return runs
    first = next((run for run in runs if "t" in run), {})
    return [{**first, "t": hidden}]


def _masked(value):
    """Every paragraph and cell of a preview masked as the chat masks text (secretwords.mask)."""
    if isinstance(value, list):
        return [_masked(item) for item in value]
    if not isinstance(value, dict):
        return value
    out = {key: _masked(item) for key, item in value.items()}
    if isinstance(value.get("runs"), list):
        out["runs"] = _masked_runs(out["runs"])
    if isinstance(value.get("v"), str):
        out["v"] = secretwords.mask(value["v"])[0]
    # A chart's categories and series names.
    if isinstance(value.get("cats"), list):
        out["cats"] = [secretwords.mask(str(c))[0] for c in value["cats"]]
    if isinstance(value.get("name"), str) and "series" not in value:
        out["name"] = secretwords.mask(value["name"])[0]
    return out


def _preview(shows: str, real: str, text: str = "") -> dict:
    """What the panel draws a file as: a deck's slides, a document's pages, a sheet's tables (a CSV file's from its
    `text`); {} for a kind drawn from its lines, and for a file that cannot be read as its kind, which is then shown
    as its words."""
    if shows not in ("deck", "pages", "sheets"):
        return {}
    # The preview libraries cost half a second to import: loaded only for a file drawn as it looks.
    from mibo.shell.office import preview_deck, preview_doc, preview_sheet  # noqa: PLC0415 start
    try:
        if shows == "sheets" and not real.lower().endswith(".xlsx"):
            return {"preview": _masked(preview_sheet.table(text))}
        with open(real, "rb") as f:
            data = f.read()
        read = {"deck": preview_deck.deck, "pages": preview_doc.document, "sheets": preview_sheet.workbook}[shows]
        return {"preview": _masked(read(data))}
    except Exception as error:  # a file of any make: one that cannot be drawn is shown as its words
        logger.warning("preview of %s failed: %s", os.path.basename(real), error)
    return {}


def view(real: str, name: str, kept: bool = False) -> dict:
    """What the panel shows of a file: {"name", "kind", "size", "opens", "copies", "folder", "modified"}, with "lines"
    (and "cut") for text, a document's or a PDF's words, or "picture" for a picture the page can draw; and with
    "shows" and "preview" for a kind the page draws as it looks (SHOWS). A kind with nothing to show has neither. The
    library's copy (`kept`) has no folder of theirs: "folder" is empty."""
    info = os.stat(real)
    size = info.st_size
    ext = os.path.splitext(name)[1].lower()
    shown = {"name": name, "size": size, "opens": opens(name), "copies": sys.platform == "win32",
             "folder": "" if kept else os.path.dirname(real), "modified": int(info.st_mtime)}
    with open(real, "rb") as f:
        head = f.read(16)
    # A picture by what its bytes are, never by its name.
    if media.picture_kind(head):
        return {**shown, "kind": "picture", **({"picture": True} if size <= media.MAX_PICTURE else {})}
    # A PDF or a document is read whole to find its words: past files.TEXT_MAX its kind is shown and nothing of it.
    if ext == ".pdf":
        lines = files.pdf_lines(real) if size <= files.TEXT_MAX else None
        return {**shown, "kind": "pdf", **_text(lines if isinstance(lines, list) else None)}
    if ext in office.KINDS:
        if size > files.TEXT_MAX:
            return {**shown, "kind": "document"}
        lines = files.document_lines(real)
        drawn = _preview(SHOWS[ext], real) if lines is not None else {}
        return {**shown, "kind": "document", **_text(lines), **({"shows": SHOWS[ext], **drawn} if drawn else {})}
    with open(real, "rb") as f:
        data = f.read(files.TEXT_MAX + 1)
    # A file cut at TEXT_MAX is cut at its last line break, so no character is cut in two and read in another encoding.
    decoded = files.decode(data[:data.rfind(b"\n", 0, files.TEXT_MAX) + 1 or files.TEXT_MAX] if len(data) > files.TEXT_MAX else data)
    if decoded is None:
        return {**shown, "kind": "other"}
    text = _text(decoded[0].splitlines(), len(data) > files.TEXT_MAX)
    shows = SHOWS.get(ext, "")
    drawn = _preview(shows, real, decoded[0]) if shows == "sheets" else {}
    return {**shown, "kind": "text", **text, **({"shows": shows, **drawn} if shows == "markdown" or drawn else {})}


def picture(real: str) -> tuple[bytes, str] | None:
    """A picture's bytes and media type, told by its bytes; None for anything else or one past MAX_PICTURE."""
    with open(real, "rb") as f:
        data = f.read(media.MAX_PICTURE + 1)
    kind = media.picture_kind(data)
    if not kind or len(data) > media.MAX_PICTURE:
        return None
    return data, media.PICTURE_TYPES[kind]


def save_copy(real: str, target: str) -> None:
    """A copy of the file where the person chose in the Save As dialog; the file itself chosen copies nothing."""
    if norm(target) != norm(real):
        shutil.copy2(real, target)


def file_drop(path: str) -> bytes:
    """`path` as the clipboard's list of files, as Explorer's Copy puts one there: a DROPFILES header (where the
    names start, no point, wide names), then the name and two nulls."""
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + (path + "\0\0").encode("utf-16-le")


def to_clipboard(path: str) -> None:
    """The file on the clipboard, to be pasted as a file: into a mail, a chat or a folder, which copies it there."""
    from mibo.system import win32  # noqa: PLC0415 platform
    effect = win32.user32.RegisterClipboardFormatW("Preferred DropEffect")
    win32.clipboard_put([(CF_HDROP, file_drop(path)), (effect, struct.pack("<I", DROPEFFECT_COPY))])
