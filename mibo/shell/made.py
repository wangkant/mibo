"""The files a turn gave the person (present_files, shell/library.py), shown in the app before they go anywhere
(madefiles.js): a card under the reply for each, and a panel beside the chat that shows one. Either puts it into the
Downloads folder; the panel also opens it, saves a copy elsewhere, or puts it on the clipboard to be pasted into a mail or
another chat.

Files are reached by turn and row number, never by a path from the page; one gone, linked or blocked is "gone"."""
from __future__ import annotations

import filecmp
import io
import logging
import os
import re
import shutil
import struct
import sys
import zipfile

from mibo.shell import files, office, pictures
from mibo.shell.bashtables import open_risky
from mibo.shell.grants import KNOWN, known_folder, norm
from mibo.system import shown as shown_to_them
from mibo.text import secretwords

logger = logging.getLogger("agent")

# The most of a file's text the panel shows: its first lines, within this many characters [own choice].
SHOWN_LINES = 400
SHOWN_CHARS = 200_000
# The parts of a document that surely hold its first page [own choice].
FIRST_BLOCKS = 60
# How the panel draws a kind of file as it looks (fileview.js), by its extension: a deck's slides, a document's pages,
# a sheet's or a CSV file's table, Markdown rendered. Any other text is shown as its text.
SHOWS = {".pptx": "deck", ".docx": "pages", ".xlsx": "sheets", ".csv": "sheets", ".tsv": "sheets",
         ".md": "markdown", ".markdown": "markdown"}
# How files.pdf_lines ends the text of a PDF it did not read to its last page, and how it tells, after the file's name,
# of one whose pages it read hold no words: also said of a longer PDF whose first pages alone were read.
UNREAD = re.compile(r"\[\d+ more pages not read\]")
PICTURES = re.compile(r" is a PDF of (\d+) pages? with no text in it: ")
# The clipboard's list of files (CF_HDROP), and the copy Explorer marks it as ("Preferred DropEffect").
CF_HDROP = 15
DROPEFFECT_COPY = 1


def opens(name: str) -> bool:
    """Whether “Open” may start the file's own program: never for a file that runs code, installs or changes settings
    when opened (bashtables.open_risky), nor for one with no extension, which Windows runs or asks a program for."""
    ext = os.path.splitext(name)[1].lower()
    return bool(ext) and ext not in open_risky()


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
    """What the panel draws a file as: a deck's slides (from its own bytes, `deck`), a document's pages, a sheet's tables (a CSV file's from its
    `text`); {} for a kind drawn from its lines, and for a file that cannot be read as its kind, which is then shown
    as its words."""
    if shows not in ("deck", "pages", "sheets"):
        return {}
    # The preview libraries cost half a second to import: loaded only for a file drawn as it looks.
    from mibo.shell.office import preview_doc, preview_sheet  # noqa: PLC0415 start
    try:
        if shows == "sheets" and not real.lower().endswith(".xlsx"):
            return {"preview": _masked(preview_sheet.table(text))}
        with open(real, "rb") as f:
            data = f.read()
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            if office.bulky(package) or not office.main_part(package):
                return {}
        if shows == "deck":
            # Its slides are drawn from the file itself (`deck`).
            return {"preview": {}}
        read = {"pages": preview_doc.document, "sheets": preview_sheet.workbook}[shows]
        return {"preview": _masked(read(data))}
    except Exception as error:  # a file of any make: one that cannot be drawn is shown as its words
        logger.warning("preview of %s failed: %s", os.path.basename(real), error)
    return {}


def first(real: str, name: str) -> dict:
    """{"shows", "preview"} of the first page of a document, "cut" where not all of it is given, so that its pages are not
    counted, or of a deck, whose first slide its own bytes draw (`deck`); {} for any other file."""
    shows = SHOWS.get(os.path.splitext(name)[1].lower(), "")
    if shows not in ("deck", "pages") or os.path.getsize(real) > files.TEXT_MAX:
        return {}
    drawn = _preview(shows, real)
    if shows == "pages" and drawn and len(drawn["preview"]["blocks"]) > FIRST_BLOCKS:
        drawn["preview"] |= {"blocks": drawn["preview"]["blocks"][:FIRST_BLOCKS], "cut": True}
    return {"shows": shows, **drawn} if drawn else {}


def deck(real: str) -> bytes | None:
    """A deck's own bytes for the frame that draws it (deckview.js), what the chat masks masked in every paragraph and every
    value of its slides, layouts, masters and charts; None for any other file."""
    if os.path.splitext(real)[1].lower() != ".pptx" or os.path.getsize(real) > files.TEXT_MAX:
        return None
    from lxml import etree  # noqa: PLC0415 start
    with open(real, "rb") as f:
        data = f.read()
    parts = {}
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if office.bulky(package):
            return None
        for name in package.namelist():
            if not re.fullmatch(r"ppt/(?:slides|slideLayouts|slideMasters|charts|diagrams)/[^/]+\.xml", name):
                continue
            tree = etree.fromstring(package.read(name))
            hidden = False
            for holder in tree.iter("{*}p", "{*}pt", "{*}tx"):
                words = [one for one in holder.iter("{*}t", "{*}v") if one.text]
                masked, found = secretwords.mask("".join(one.text for one in words))
                if found:
                    hidden = True
                    for n, one in enumerate(words):
                        one.text = "" if n else masked
            if hidden:
                parts[name] = etree.tostring(tree, xml_declaration=True, encoding="UTF-8", standalone=True)
    return office.patched(data, parts) if parts else data


def _pdf_read(real: str, size: int) -> tuple[list[str] | None, bool]:
    """A PDF's lines (None where it has no words to give) and whether its pages may be drawn from its own bytes by the
    webview's PDF viewer (madefiles.js): not past TEXT_MAX, nor where its words hold what the chat masks, which only its
    text can hide, or were not all read."""
    if size > files.TEXT_MAX:
        return None, False
    lines = files._document_text(real, os.stat(real))
    if not isinstance(lines, list):
        # Only a scan read to its last page: a damaged or locked file was not read at all.
        scan = PICTURES.match(lines, len(os.path.basename(real)))
        return None, bool(scan) and int(scan[1]) <= files.PDF_PAGES
    return lines, not (UNREAD.fullmatch(lines[-1]) or secretwords.mask("\n".join(lines))[1])


def pdf(real: str) -> bytes | None:
    """A PDF's own bytes for the panel's frame, where its pages may be drawn (_pdf_read); None otherwise."""
    if os.path.splitext(real)[1].lower() != ".pdf" or not _pdf_read(real, os.path.getsize(real))[1]:
        return None
    with open(real, "rb") as f:
        return f.read()


def view(real: str, name: str, kept: bool = False) -> dict:
    """What the panel shows of a file: {"name", "kind", "size", "opens", "program", "copies", "folder", "modified"}, with
    "lines" (and "cut") for text, a document's or a PDF's words, or "picture" (pictures.measured) for a picture the page
    can draw, an SVG's with its "lines" too; and with
    "shows" and "preview" for a kind the page draws as it looks (SHOWS), "shows": "pdf" for a PDF drawn as its pages. A
    kind with nothing to show has neither. The library's copy (`kept`) has no folder of theirs: "folder" is empty."""
    info = os.stat(real)
    size = info.st_size
    ext = os.path.splitext(name)[1].lower()
    shown = {"name": name, "size": size, "opens": opens(name), "copies": sys.platform == "win32",
             "program": shown_to_them.program_for(real) if opens(name) else "",
             "folder": "" if kept else os.path.dirname(real), "modified": int(info.st_mtime)}
    # A picture by what its bytes are, never by its name; an SVG's text is given beside it, as its source.
    seen = pictures.seen(real, name)
    if "picture" in seen or seen.get("unseen") == "large":
        if ext != ".svg":
            return {**shown, "kind": "picture", **seen}
        shown |= seen
    # A PDF or a document is read whole to find its words: past files.TEXT_MAX its kind is shown and nothing of it.
    if ext == ".pdf":
        lines, pages = _pdf_read(real, size)
        return {**shown, "kind": "pdf", **_text(lines), **({"shows": "pdf"} if pages else {})}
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
    return {**shown, "kind": "picture" if "picture" in seen else "text", **text, **({"shows": shows, **drawn} if shows == "markdown" or drawn else {})}


def save_copy(real: str, target: str) -> None:
    """A copy of the file where the person chose in the Save As dialog; the file itself chosen copies nothing."""
    if norm(target) != norm(real):
        shutil.copy2(real, target)


def to_downloads(real: str) -> str:
    """The file in the Downloads folder, under its own name or the next free one, as a browser saves a download; one there
    already, unchanged, is not saved twice. Where it is."""
    # Windows names no Downloads folder that was deleted: it is made again where it stands by default.
    folder = known_folder(dict(KNOWN)["downloads"]) or os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(folder, exist_ok=True)
    name = os.path.basename(real)
    stem, ext = os.path.splitext(name)
    target, n = os.path.join(folder, name), 1
    while os.path.lexists(target):
        if os.path.isfile(target) and filecmp.cmp(real, target):
            return target
        n += 1
        target = os.path.join(folder, f"{stem} ({n}){ext}")
    try:
        shutil.copy2(real, target)
    except OSError:
        # Never a part of a file under its name: a full disk.
        if os.path.exists(target):
            os.unlink(target)
        raise
    return target


def file_drop(path: str) -> bytes:
    """`path` as the clipboard's list of files, as Explorer's Copy puts one there: a DROPFILES header (where the
    names start, no point, wide names), then the name and two nulls."""
    return struct.pack("<IiiII", 20, 0, 0, 0, 1) + (path + "\0\0").encode("utf-16-le")


def to_clipboard(path: str) -> None:
    """The file on the clipboard, to be pasted as a file: into a mail, a chat or a folder, which copies it there."""
    from mibo.system import win32  # noqa: PLC0415 platform
    effect = win32.user32.RegisterClipboardFormatW("Preferred DropEffect")
    win32.clipboard_put([(CF_HDROP, file_drop(path)), (effect, struct.pack("<I", DROPEFFECT_COPY))])
