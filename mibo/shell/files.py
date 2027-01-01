"""The file tools' own work, done in the page server after the gate let it through (panel.Shell.file).

A file tool's paths become the acts a command doing the same would be (`acts`), judged by read.judge alone. The work
is Python, not PowerShell 5.1: it reads any encoding, never follows links, and deletes to the Recycle Bin (trash.py off
Windows)."""
from __future__ import annotations

import base64
import codecs
import contextlib
import difflib
import errno
import fnmatch
import functools
import io
import json
import locale
import mimetypes
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import BinaryIO
from urllib.parse import urlsplit
from xml.etree import ElementTree

from mibo import guards
from mibo.home import PACKAGE_DIR
from mibo.model import context
from mibo.shell import answers, loose, office, trash
from mibo.shell.acts import LOADER, Act
from mibo.shell.bashtables import PACKAGES, open_risky
from mibo.shell.grants import key_file, norm
from mibo.shell.office import design, word_text
from mibo.shell.paths import Named, _copy_overwrites, _local_host
from mibo.shell.pssort import Sorter
from mibo.shell.pstables import EXE_NEVER, EXE_OPEN, INSTALLERS, LOADERS, POWERSHELL_FILES, VERBED
from mibo.shell.run import _junction
from mibo.store import situation
from mibo.store.media import ATTACH_MAX, OUTSIDE_FORMATS
from mibo.store.storage import remove
from mibo.system.spelling import composed, one_name, one_path, online_only
from mibo.text import i18n, langs

# Lines a read returns when no limit is given, and the most it may ask for; characters kept of one line (dsh's read:
# 2000 lines, 2000 characters a line); tokens of one read by context.text_tokens' estimate (Claude Code's tools
# reference: "By default one call returns at most 25,000 tokens"). The reply loop holds the answer to its share of a
# smaller window (context.Fit).
READ_LINES = 2000
READ_MAX = 2000
LINE_CHARS = 2000
ANSWER_TOKENS = 25_000
# A picture file is shown to the model at most this long on its long edge: past it the API scales a picture down
# itself and the larger one only costs time (platform.claude.com/docs/en/build-with-claude/vision: 1,568 px, the
# long edge of its standard tier, which all but its newest models have).
PICTURE_EDGE = 1568
PICTURE_KINDS = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".gif", ".bmp", ".tif", ".tiff")
# What such a file may be read as, whatever its name says: none that Pillow has another program draw (an EPS).
PICTURE_FORMATS = (*OUTSIDE_FORMATS, "TIFF")
# A video file goes as a video attached in the chat goes (static/welcome/attach.js): a picture for each second, at
# most VIDEO_FRAMES, each at most VIDEO_EDGE on its long edge, taken by ffmpeg when this computer has it.
VIDEO_KINDS = (".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".3gp")
VIDEO_FRAMES, VIDEO_EDGE = 20, 768
# What ffmpeg may read a video file as and from (its format_whitelist and protocol_whitelist): the containers of the
# kinds above and this one file, so a playlist under a video's name leads it to no other file and no address.
_FFMPEG_READS = ("-format_whitelist", "mov,matroska,avi,asf,flv,mpeg,mpegts", "-protocol_whitelist", "file")
# Seconds one ffmpeg or ffprobe call may take.
_FFMPEG_S = 30
# Rows of a listing, matches of a search (dsh's grep: 250), entries walked at most.
LIST_ROWS = 300
SEARCH_ROWS = 250
WALK_MOST = 50000
# Characters of a capped listing or search kept whole in the spill folder for read_file (dsh's fs-search
# RAW_OUTPUT_MAX_BYTES, 20,000,000).
SPILL_MOST = 20_000_000
# How search_files matches: every word in any order, any of them, or a regular expression (Claude Code's Grep takes
# ripgrep's); and what it gives back (Grep's output modes content, files_with_matches and count).
MATCHES = ("words", "any", "regex")
OUTPUTS = ("lines", "files", "count")
# Pages of a PDF or an Office file drawn as pictures by one read (Claude Code's Read: "up to 20 pages at a time"), and
# what the read says of them.
PAGES_MOST = 20
PAGES_DRAWN = "\n[Pictures of the pages asked for follow, in order]"
PAGES_UNDRAWN = "\n[The pages asked for could not be drawn as pictures here; their text is above]"
# Seconds a search may take, and seconds a listing may spend on its subfolders' totals: past them the answer says
# so, and the model narrows the call [own choice: a search the person waits on; a listing is a quick look].
SEARCH_S = 20
TOTALS_S = 2.0
# Documents whose extracted text is kept between the parts of one long read, and the most characters of one kept
# [own choice: the few a chat reads at a time; a larger one is extracted again].
DOCS_KEPT = 4
DOC_KEPT_CHARS = 4_000_000
# How a read, a listing and a search say they found nothing (`nothing` reads them back).
MISSING, EMPTY, NO_HITS = "There is no ", "(empty)", ": 0 files hold it"
# Files larger than this are not searched, nor read whole for an edit.
TEXT_MAX = 10 * 1024 * 1024
# A document larger than this is not changed: what undo keeps a copy of (checkpoint.KEEP_MAX).
DOCUMENT_MAX = 20 * 1024 * 1024
# Bytes of a text file its encoding is found by when none of the usual ones holds it [own choice: a page or more].
GUESS_FROM = 1 << 16
# Characters beyond ASCII that must be whole UTF-8 for each damaged one [own choice: about one in five pairs of GB 18030's
# bytes happen to be valid UTF-8, so a short text in it reads as half damaged].
WHOLE_PER_DAMAGED = 8
# Lines of a difference shown on a card and in the list of a turn's changes.
DIFF_LINES = 1500
# Kinds Windows opens with a program that cannot run code of its own.
DOC_KINDS = {".docx": "Word", ".xlsx": "Excel", ".pptx": "PowerPoint", ".pdf": "PDF"}


# ---------------------------------------------------------------- what the gate holds a file tool to

TOOL_NAMES = {"read": "read_file", "list": "list_files", "search": "search_files", "open": "open",
              "move": "move_files", "delete": "delete_files"}


def call(job: dict) -> str:
    """A file tool's call as its card and the log show it: the tool and the full paths it works on."""
    op = job["op"]
    if job.get("changes"):
        return "apply_patch " + "; ".join(c["path"] + (f" -> {c['to']}" if c["to"] else "") + (
            " (delete)" if c["bytes"] is None else "") for c in job["changes"])
    if op == "write":
        return f"{job['kind']}_file {job['path']}"
    if op == "move":
        return "move_files " + "; ".join(f"{m['from']} -> {m['to']}" for m in job["moves"]) + (" (copy)" if job["copy"] else "")
    if op == "delete":
        return "delete_files " + "; ".join(job["paths"])
    return f"{TOOL_NAMES[op]} {job['path']}" + (f" “{job['text']}”" if op == "search" else "")


def _marked_to_run(path: str) -> bool:
    """A file marked as a program and of no known kind: macOS runs one in Terminal. A document keeps its own program
    whatever its marks, which every file of an exFAT or a network disk has."""
    return os.path.isfile(path) and os.access(path, os.X_OK) and os.path.splitext(path)[1].lower() not in DOC_KINDS \
        and mimetypes.guess_type(path)[0] is None


def acts(job: dict, cwd: str) -> list[Act]:
    """What a file tool does, as the acts the judge holds against the grants: the kinds, places and flags a command
    doing the same is sorted into (pssort.Sorter), found from the tool's full paths."""
    sorter = Sorter({"nodes": []}, cwd)

    def places(raws: list[str], write: bool) -> list[str]:
        """The paths as the judge takes them, each a name whatever it holds; a share or a device path is an act of its
        own."""
        out, given = [], []
        for raw in raws:
            provider, place = sorter.paths.place(raw)
            if provider != "file":
                sorter.provider(provider, place, write, {})
                continue
            out.append(place)
            given.append(raw)
        # One with a * that nothing there has for a name is held as the pattern it would be to a command.
        sorter.last_raw, sorter.last_globs = given, [
            place if re.search(r"[*?]", place) and not os.path.lexists(place) else Named(place) for place in out]
        return out

    def made(folder: str) -> None:
        paths = places([folder], True)
        sorter.add("change", "mkdir", f"creates {', '.join(paths)}", paths=paths, write=True)

    op = job["op"]
    if job.get("away"):
        # Judged before anything there is looked up (filejob.away): the shares it reaches, and a delete there.
        for raw in job["away"]:
            provider, place = sorter.paths.place(raw)
            sorter.provider(provider if provider == "unc" else "device", place, True, {})
        if op == "delete":
            sorter.add("delete", "delete", f"deletes {', '.join(job['away'])}", write=True)
    elif op in ("read", "list", "search"):
        paths = places([job["path"]], False)
        # A search is of the folder as one named place: what is searched inside it skips protected files (_walk).
        sorter.add("read", op, f"{op}s {', '.join(paths)}", paths=paths, recurse=op == "list" and bool(job["recursive"]))
    elif job.get("changes"):
        # A patch: each file's change as the tool that makes it alone would be judged.
        for folder in dict.fromkeys(os.path.dirname(c["to"] or c["path"]) for c in job["changes"] if c["bytes"] is not None):
            if not os.path.isdir(folder):
                made(folder)
        for change in job["changes"]:
            paths = places([change["path"]], True)
            if change["bytes"] is None:
                sorter.add("delete", "delete", f"deletes {', '.join(paths)}", paths=paths, write=True)
                continue
            if change["to"]:
                dest = sorter.paths.place(change["to"])[1]
                sorter.add("change", "move", f"moves {', '.join(paths)} to {dest}", paths=paths, dest=dest, write=True)
                paths = places([change["to"]], True)
            sorter.add("overwrite" if any(os.path.isfile(p) for p in paths) else "change", "write",
                       f"writes {', '.join(paths)}", paths=paths, write=True)
    elif op == "write":
        if not os.path.isdir(job["folder"]):
            made(job["folder"])
        paths = places([job["path"]], True)
        sorter.add("overwrite" if any(os.path.isfile(p) for p in paths) else "change", "write",
                   f"writes {', '.join(paths)}", paths=paths, write=True)
    elif op == "open" and re.match(r"^https?://", job["path"], re.IGNORECASE):
        host = (urlsplit(job["path"]).hostname or "").lower()
        if _local_host(host):
            sorter.add("system", "loopback", f"opens this computer's own services at {host}")
        else:
            sorter.add("network", "browse", f"opens {job['path'][:120]} in the browser", host=host or job["path"][:40],
                       sends=True)
    elif op == "open":
        # Opened as a double-click would: a program, a script or an installer runs code, a document only shows.
        target, windows = job["path"], sys.platform == "win32"
        base, ext = os.path.splitext(os.path.basename(target))[0].lower(), os.path.splitext(target)[1].lower()
        # macOS and Linux open what a link leads to, Windows what its own name says.
        exts = {ext} if windows else {ext, os.path.splitext(os.path.realpath(target))[1].lower()}
        place = sorter.paths.place(target)[1]
        exists = os.path.exists(place)
        if base in LOADERS:
            sorter.add("hidden", LOADER, f"starts {base}, which runs what other files hold")
        elif base in EXE_NEVER:
            sorter.add(EXE_NEVER[base], EXE_NEVER[base], f"starts {base}")
        elif exts.intersection(INSTALLERS if windows else PACKAGES):
            sorter.add("install", "install", f"starts the installer {target}", name=target, paths=[place] if exists else [])
        elif windows and (ext in open_risky() or (not exists and not ext)) and base in EXE_OPEN:
            sorter.add("read", "open", f"opens {base}", name=base)
        elif exts.intersection(open_risky()) or (not exists and not ext) or (not windows and _marked_to_run(target)):
            sorter.add("program", "program", f"starts {target}"[:160], name=target[:160], paths=[place] if exists else [])
        else:
            sorter.add("read", "open", f"opens {place} in its own program", paths=[place], name=os.path.basename(place))
    elif op == "move":
        for folder in dict.fromkeys(m["folder"] for m in job["moves"] if m["folder"] and not os.path.isdir(m["folder"])):
            made(folder)
        for m in job["moves"]:
            # A move within one folder is a rename; a folder copied takes what is inside it.
            what = "copy" if job["copy"] else (
                "rename" if os.path.dirname(m["from"].rstrip("\\/")).lower() == os.path.dirname(m["to"]).lower() else "move")
            recurse = what == "copy" and os.path.isdir(m["from"])
            paths = places([m["from"]], True)
            if what == "rename":
                dest = os.path.join(os.path.dirname(paths[0]) if len(paths) == 1 else cwd, os.path.basename(m["to"]))
            else:
                provider, dest = sorter.paths.place(m["to"])
                if provider != "file":
                    sorter.provider(provider, dest, True, {})
                    continue
            overwrite = False
            for src in paths:
                target = os.path.join(dest, os.path.basename(src)) if os.path.isdir(dest) and what != "rename" else dest
                overwrite = overwrite or (what == "copy" and os.path.isfile(target)
                                          and one_path(target) != one_path(src)) or (
                    recurse and os.path.isdir(src) and _copy_overwrites(src, target))
            sorter.add("overwrite" if overwrite else "change", what,
                       f"{VERBED.get(what, what + 's')} {', '.join(paths) or 'items'} to {dest}", paths=paths, dest=dest,
                       write=what in ("move", "rename"), recurse=recurse)
    elif op == "delete":
        paths = places(job["paths"], True)
        sorter.add("delete", "delete", f"deletes {', '.join(paths)}", paths=paths, write=True,
                   recurse=any(os.path.isdir(p) for p in job["paths"]))
    else:
        raise ValueError(op)
    for act in sorter.acts:
        act.tool = True
    return sorter.acts


# ---------------------------------------------------------------- text in whatever encoding it is in

def ansi() -> str:
    """The system's ANSI code page (GetACP on Windows), which a text file with no BOM that is not UTF-8 is in: "The
    ANSI code pages can be different on different computers" (learn.microsoft.com, GetACP). Off Windows the locale's
    encoding, nearly always UTF-8. locale.getencoding is new in Python 3.11."""
    return locale.getencoding() if hasattr(locale, "getencoding") else locale.getpreferredencoding(False)


def _usual() -> list[str]:
    """The encodings an older text file is likely in where the system names none (macOS, Linux): the locale's own when
    it is an older one, then the usual one of the interface's language and of the system's languages. The one of the
    Western languages goes last, as almost any bytes are text in it."""
    spoken = [i18n.lang(), langs.detect(), *map(langs.normalize, sorted(situation.os_languages()))]
    usual = [langs.OLDER_ENCODINGS.get(lang, langs.WESTERN) for lang in spoken]
    own = [ansi()] if codecs.lookup(ansi()).name not in ("utf-8", "ascii") else []
    return list(dict.fromkeys([*own, *(e for e in usual if e != langs.WESTERN), langs.WESTERN]))


def _older(data: bytes) -> tuple[str, str]:
    """(text, encoding name) of text bytes that are not whole UTF-8: in Windows' ANSI code page there; elsewhere UTF-8
    all the same when only a few of its characters are damaged, else the first usual encoding that holds every
    byte, else the one charset-normalizer finds."""
    if sys.platform != "win32":
        shown = data.decode("utf-8", errors="replace")
        damaged = shown.count("\ufffd")
        if len(shown) - len(shown.encode("ascii", "ignore")) > WHOLE_PER_DAMAGED * damaged:
            return shown, "utf-8"
        for encoding in _usual():
            with contextlib.suppress(UnicodeDecodeError):
                return data.decode(encoding), encoding
        from charset_normalizer import from_bytes  # noqa: PLC0415 heavy
        # A sample cut at a line's end, so that no character is cut in two.
        best = from_bytes(data[:data.rfind(b"\n", 0, GUESS_FROM) + 1 or GUESS_FROM]).best()
        if best is not None:
            return data.decode(best.encoding, errors="replace"), best.encoding
    return data.decode(ansi(), errors="replace"), ansi()


def decode(data: bytes) -> tuple[str, str] | None:
    """(text, encoding name) for text bytes, or None for a binary file: UTF-8 with or without a BOM, UTF-16 with a
    BOM or without one (by its zero bytes), then an older one (`_older`). Bytes the encoding does not hold become
    U+FFFD, for showing only: `read_for_change` refuses to change such a file."""
    if data.startswith(codecs.BOM_UTF8):
        return data[3:].decode("utf-8", errors="replace"), "utf-8-sig"
    if data.startswith(codecs.BOM_UTF16_LE):
        return data[2:].decode("utf-16-le", errors="replace"), "utf-16"
    if data.startswith(codecs.BOM_UTF16_BE):
        return data[2:].decode("utf-16-be", errors="replace"), "utf-16-be-bom"
    head = data[:4096]
    if len(head) >= 4 and head[1::2].count(0) > len(head) // 4 and head[0::2].count(0) < len(head) // 16:
        return data.decode("utf-16-le", errors="replace"), "utf-16-le"
    if b"\x00" in head:
        return None
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return _older(data)


def written_as(path: str, text: str, encoding: str) -> str:
    """The encoding `text` goes into `path` in: the file's own (UTF-8 for a new one), but UTF-8 with a byte order mark
    for a PowerShell file in UTF-8 holding more than ASCII, which Windows PowerShell would read in the ANSI code page
    ("If you need to use non-Ascii characters in your scripts, save them as UTF-8 with BOM", about_Character_Encoding,
    5.1; VS Code's "[powershell]" setting "files.encoding": "utf8bom")."""
    if encoding == "utf-8" and path.lower().endswith(POWERSHELL_FILES) and not text.isascii():
        return "utf-8-sig"
    return encoding


def encode(text: str, encoding: str) -> bytes:
    """`text` in `encoding`; UnicodeEncodeError for a character it does not hold, which is never replaced."""
    if encoding == "utf-8-sig":
        return codecs.BOM_UTF8 + text.encode("utf-8")
    if encoding == "utf-16":
        return codecs.BOM_UTF16_LE + text.encode("utf-16-le")
    # Its own byte order kept, so a big-endian file reads back byte for byte.
    if encoding == "utf-16-be-bom":
        return codecs.BOM_UTF16_BE + text.encode("utf-16-be")
    return text.encode(encoding)


def size(n: int) -> str:
    for unit, step in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= step:
            return f"{n / step:.1f} {unit}"
    return f"{n} B"


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    guess = mimetypes.guess_type(path)[0] or ""
    return DOC_KINDS.get(ext) or guess or (ext.lstrip(".").upper() + " file" if ext else "file without an extension")


# ---------------------------------------------------------------- documents a person has

# The folder each kind of Office package keeps its document in, by which a copy kept under another name is known too.
_FOLDERS = {"word": ".docx", "xl": ".xlsx", "ppt": ".pptx"}
# Pages of a PDF read at most, and those that are pictures shown by one read: as many as are read out to a model that is
# shown none (tool._shown), so that every page is seen and none passed over.
PDF_PAGES, SCANS = 300, ATTACH_MAX


_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _drawn_lines(paragraph) -> list[str]:
    """The lines of a paragraph of a slide or its notes, parted at its line breaks."""
    words = "".join("\n" if piece.tag == _A + "br" else piece.text or "" for piece in paragraph.iter()
                    if piece.tag in (_A + "t", _A + "br"))
    return [line for line in words.split("\n") if line.strip()]


def _slide_lines(part: bytes) -> list[str]:
    """A slide's words in the order the file has them, a table's cells and a group's shapes among them."""
    rows: list[str] = []

    def walk(node) -> None:
        for child in node:
            if child.tag == _A + "p":
                rows.extend(_drawn_lines(child))
            elif child.tag != word_text.FALLBACK:
                walk(child)

    walk(office.parsed(part))
    return rows


def _slides(z: zipfile.ZipFile, main: str) -> list[str]:
    """A deck's slides in the order it shows them (p:sldIdLst), which the numbers of their files need not follow."""
    places = {ident: place for kind, ident, place in office.related(z, main) if kind == "slide"}
    return [places[ident] for node in ElementTree.fromstring(z.read(main)).iter()
            if node.tag.endswith("}sldId") for key, ident in node.items() if key.endswith("}id") and ident in places]


def _notes_text(part: bytes) -> list[str]:
    """A notes page's words: the text of its body placeholder, without the slide number."""
    p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
    rows = []
    for shape in office.parsed(part).iter(p + "sp"):
        ph = shape.find(f"{p}nvSpPr/{p}nvPr/{p}ph")
        if ph is None or ph.get("type") != "body":
            continue
        for paragraph in shape.iter(_A + "p"):
            rows += _drawn_lines(paragraph)
    return rows


def _word(part: bytes) -> list[str]:
    """A Word part's paragraphs in reading order, each table row as one line of its cells (word_text.py)."""
    root = office.parsed(part)
    body = root.find(word_text.W + "body")
    return word_text.lines(root if body is None else body)


def document_lines(path: str, data: bytes | None = None, results: bool = True) -> list[str] | None:
    """The text of a Word, Excel or PowerPoint document (they are zip files of XML, read with what Python ships),
    from the file at `path` or from its bytes; None for anything else. The kind is told by what the package holds
    when the name does not say it, so a copy kept under another name (checkpoint.py) reads as the document it is. A
    workbook read to be compared goes without its formulas' `results` (xlsx.lines)."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if data is None:
            with open(path, "rb") as f:
                if f.read(4) != b"PK\x03\x04":
                    return None
        with zipfile.ZipFile(io.BytesIO(data) if data is not None else path) as z:
            if office.bulky(z):
                return None
            names = set(z.namelist())
            main = office.main_part(z)
            kind = ext if ext in office.KINDS else _FOLDERS.get(main.partition("/")[0], "")
            if kind == ".docx":
                rows = _word(z.read(main))
                # Headers and footers after the body, as edit_file reaches them too; a page number alone is left out.
                for name in sorted(n for n in names if re.match(r"word/(header|footer)\d*\.xml$", n)):
                    words = [line for line in _word(z.read(name)) if not line.strip().isdigit()]
                    if words:
                        rows += [f"[{'header' if 'header' in name else 'footer'}]", *words]
                for kind, _, name in office.related(z, main):
                    if kind in word_text.NOTES and (words := word_text.notes(office.parsed(z.read(name)))):
                        rows += [f"[{kind}]", *words]
                return rows
            if kind == ".xlsx":
                from mibo.shell.office import xlsx  # noqa: PLC0415 start
                return xlsx.lines(z, results)
            if kind != ".pptx":
                return None
            # The deck's design first, as the front matter that makes it (office/design.py), then each slide's
            # words and its speaker notes as > lines: what write_file takes, so a deck written again keeps both.
            theme = [place for kind, _, place in office.related(z, "ppt/slideMasters/slideMaster1.xml") if kind == "theme"]
            rows = design.theme_lines(z.read(theme[0])) if theme else []
            for n, name in enumerate(_slides(z, main), 1):
                drawn = office.drawn(z, name)
                rows.append(f"[slide {n}{f', which also holds {drawn}' if drawn else ''}]")
                rows += _slide_lines(z.read(name))
                for part in [place for kind, _, place in office.related(z, name) if kind == "notesSlide"]:
                    rows += [f"> {line}" for line in _notes_text(z.read(part))]
            return rows
    # RecursionError: a table within a table past any a person makes.
    except (OSError, zipfile.BadZipFile, KeyError, ElementTree.ParseError, ValueError, RecursionError):
        return None


# A page's own commands that draw a picture: an object it places (/Name Do) or an image written into them (BI).
_DRAWS = re.compile(rb"/[^\s/\[\]<>()]+\s+Do\b|\bBI\b")


def _draws(page) -> bool:
    """Whether a PDF page draws a picture, read from its commands: no image is decoded, which pypdf's page.images
    does with every one, failing on those it cannot read."""
    contents = page.get_contents()
    return contents is not None and bool(_DRAWS.search(contents.get_data()))


def pdf_lines(path: str) -> list[str] | str:
    """A PDF's text page by page, each page under a [page n] line, a page that is a picture marked so; or a sentence
    for the model when there is none to give (pages that are pictures, a password, a damaged file)."""
    from pypdf import PdfReader  # noqa: PLC0415 heavy
    name = os.path.basename(path)
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            return f"{name} is protected with a password, so its text cannot be read."
        rows, pages, empty = [], len(reader.pages), 0
        for n, page in enumerate(reader.pages[:PDF_PAGES], 1):
            lines = [line.rstrip() for line in (page.extract_text() or "").splitlines() if line.strip()]
            empty += not lines
            # A scanned page among text ones says so, so it is not read as a page with nothing on it.
            rows += [f"[page {n}: no text, a picture]" if not lines and _draws(page) else f"[page {n}]", *lines]
    except OSError:
        raise
    # On a damaged file pypdf raises more than its own errors (AttributeError, RecursionError).
    except Exception as e:
        return f"{name} could not be read as a PDF ({type(e).__name__}): the file may be damaged."
    if empty == min(pages, PDF_PAGES):
        return (f"{name} is a PDF of {pages} page{'s' if pages != 1 else ''} with no text in it: its pages are "
                "pictures (a scan or photos), so their words cannot be read here. open with show true opens it for "
                "them in their PDF reader.")
    if pages > PDF_PAGES:
        rows.append(f"[{pages - PDF_PAGES} more pages not read]")
    return rows


# Picture outputs of a notebook shown as a picture file is: the raster kinds of PICTURE_KINDS that nbformat 4 holds in
# base64 in an output's MIME bundle (nbformat.readthedocs.io, "The Notebook file format").
_NOTEBOOK_PICTURES = ("image/png", "image/jpeg", "image/gif", "image/webp")
# ECMA-48 control sequences (CSI), which colour a notebook's traceback.
_CSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def _joined(value) -> str:
    """nbformat 4's multiline string: one string, or a list of strings to be joined."""
    return "".join(value) if isinstance(value, list) else str(value or "")


def notebook_lines(text: str) -> tuple[list[str], dict[int, bytes]] | None:
    """A Jupyter notebook as Claude Code's Read returns one, "all cells with their outputs": each cell under a
    [cell n: kind] line with its source, then its outputs (text, an error's traceback; a picture as a line naming it,
    its bytes by that line's index). None for text that is not a notebook of nbformat 4, which is then read as text."""
    try:
        return _cells(json.loads(text)["cells"])
    # RecursionError: JSON nested deeper than the parser goes.
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


# Told under a notebook read, so that edit_file's description stays short for every other file.
NOTEBOOK_EDITS = ("\n[edit_file matches a cell's source under its [cell n: kind] line, without outputs; "
                  "[cell new: code] in new_string adds a cell]")
_CELL = re.compile(r"^\[cell (\d+|new): (code|markdown|raw)\]$")


def cells_view(text: str) -> str | None:
    """A notebook as edit_file matches it: each cell under its [cell n: kind] line as read_file shows it, with its source
    and no outputs; None for text that is not a notebook of nbformat 4."""
    try:
        cells = json.loads(text)["cells"]
        return "\n".join(f"[cell {n}: {cell['cell_type']}]" + (f"\n{source}" if (source := _joined(cell.get("source"))) else "")
                         for n, cell in enumerate(cells, 1))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def _source(text: str) -> list[str]:
    """nbformat's multiline string as it writes one: the lines, each with its line end (nbformat.v4 split_lines)."""
    return text.splitlines(keepends=True)


def notebook_changed(text: str, view: str) -> str:
    """The notebook `text` with the cells `view` gives (a `cells_view` changed), as Claude Code's NotebookEdit changes one:
    a cell under its own number keeps its id, metadata and outputs, a code cell whose source changed loses its outputs
    ("Replacing a cell clears its saved outputs in the file"), a [cell new: kind] line adds a cell, and one left out is
    deleted. Written with the file's own indentation and key order. ValueError says what is wrong."""
    book = json.loads(text)
    cells, blocks = book["cells"], []
    for line in view.split("\n"):
        if marked := _CELL.match(line):
            blocks.append((marked.group(1), marked.group(2), []))
        elif not blocks:
            raise ValueError("A notebook's text begins with its first cell's [cell 1: kind] line: keep each cell's line.")
        else:
            blocks[-1][2].append(line)
    out, used = [], set()
    for number, kind, lines in blocks:
        source = "\n".join(lines)
        if number == "new":
            cell = {"cell_type": kind, "metadata": {}, "source": _source(source)}
            if book.get("nbformat_minor", 0) >= 5:
                # nbformat 4.5's cell id, as nbformat makes one (uuid4's first eight hex digits).
                cell["id"] = uuid.uuid4().hex[:8]
            if kind == "code":
                cell.update(execution_count=None, outputs=[])
        else:
            n = int(number) - 1
            if not 0 <= n < len(cells) or n in used:
                raise ValueError(f"[cell {number}] is not a cell of this notebook, or is given twice: keep each cell's own "
                                 "number, and mark a new one [cell new: code], [cell new: markdown] or [cell new: raw].")
            used.add(n)
            cell = dict(cells[n])
            if _joined(cell.get("source")) != source or cell["cell_type"] != kind:
                if cell["cell_type"] != kind:
                    for key in ("execution_count", "outputs"):
                        cell.pop(key, None)
                cell.update(cell_type=kind, source=_source(source))
                if kind == "code":
                    cell.update(execution_count=None, outputs=[])
        out.append(cell)
    book["cells"] = out
    indent = re.search(r"\n( +)\S", text)
    return json.dumps(book, indent=len(indent.group(1)) if indent else 1, ensure_ascii=text.isascii(),
                      sort_keys=list(book) == sorted(book)) + ("\n" if text.endswith("\n") else "")


def _cells(cells: list) -> tuple[list[str], dict[int, bytes]]:
    rows: list[str] = []
    pictures: dict[int, bytes] = {}
    for n, cell in enumerate(cells, 1):
        rows.append(f"[cell {n}: {cell.get('cell_type') or 'unknown'}]")
        rows += _joined(cell.get("source")).splitlines()
        for output in cell.get("outputs") or []:
            kind, bundle = output.get("output_type"), output.get("data") or {}
            shown = next((mime for mime in _NOTEBOOK_PICTURES if mime in bundle), "")
            if kind == "stream":
                rows.append("[output]" if output.get("name") != "stderr" else "[output: stderr]")
                rows += _joined(output.get("text")).splitlines()
            elif kind == "error":
                rows.append("[output: error]")
                rows += _CSI.sub("", "\n".join(output.get("traceback") or [])).splitlines() or [
                    f"{output.get('ename', '')}: {output.get('evalue', '')}"]
            elif shown:
                # Base64 as nbformat keeps it; a value that is not is named, and not shown.
                with contextlib.suppress(ValueError):
                    pictures[len(rows)] = base64.b64decode(_joined(bundle[shown]))
                rows.append(f"[output: a picture, {shown}]")
            elif "text/plain" in bundle:
                rows.append("[output]")
                rows += _joined(bundle["text/plain"]).splitlines()
            elif bundle:
                rows.append(f"[output: {', '.join(bundle)}, not shown as text]")
    return rows, pictures


# ---------------------------------------------------------------- read, list, search

def picture(path: str) -> tuple[str, str] | None:
    """A picture file for the model: (what it is, in words; the picture as a JPEG in base64, upright, on white where
    it was clear, an animation's first frame, its long edge at most PICTURE_EDGE). None for any other file, and for
    one Pillow cannot open or that unpacks past its limit, which read() then names as a binary file."""
    if os.path.splitext(path)[1].lower() not in PICTURE_KINDS or not os.path.isfile(path):
        return None
    opened = _opened(path)
    if opened is None:
        return None
    kind, frames, flat = opened
    from mibo.see.frame import b64, fit  # noqa: PLC0415 start
    info = os.stat(path)
    shown, k = fit(flat, PICTURE_EDGE)
    what = (f"{os.path.basename(path)} is a picture: {kind}, {flat.size[0]} x {flat.size[1]} pixels, "
            f"{size(info.st_size)}, last changed {time.strftime('%Y-%m-%d %H:%M', time.localtime(info.st_mtime))}"
            + (f", an animation of {frames} frames (the first is shown)" if frames > 1 else "")
            + (f", shown at {shown.size[0]} x {shown.size[1]}" if k < 1 else "") + ".")
    return what, b64(shown, "JPEG", quality=80)


def _opened(source) -> tuple[str, int, object] | None:
    """(its format, its frames, the picture upright on white where it was clear) of a picture file or its bytes in a
    stream; None when Pillow cannot open it or it unpacks past Pillow's limit."""
    from PIL import Image, ImageOps  # noqa: PLC0415 heavy
    try:
        with Image.open(source, formats=PICTURE_FORMATS) as opened:
            kind, frames = opened.format, getattr(opened, "n_frames", 1)
            image = ImageOps.exif_transpose(opened).convert("RGBA")
    except (OSError, Image.DecompressionBombError):
        return None
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image)
    return kind, frames, flat


def _shown_bytes(data: bytes) -> str | None:
    """A picture's bytes as the model is shown a picture file (`picture`): JPEG in base64; None when unreadable."""
    from mibo.see.frame import b64, fit  # noqa: PLC0415 start
    opened = _opened(io.BytesIO(data))
    return None if opened is None else b64(fit(opened[2], PICTURE_EDGE)[0], "JPEG", quality=80)


def _ffmpeg(program: str, *args: str) -> bytes | None:
    """What ffmpeg or ffprobe printed for `args`, in no window (consoles.hush); None when it failed or took too long."""
    try:
        done = subprocess.run([program, "-v", "error", *args], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=_FFMPEG_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def video(path: str) -> tuple[str, list[str]] | None:
    """A video file for the model: (what it is, in words; pictures taken from it at even steps, JPEG in base64, in
    order). No pictures, and the words say why, when this computer has no ffmpeg or it cannot read the file. None
    for any other file."""
    if os.path.splitext(path)[1].lower() not in VIDEO_KINDS or not os.path.isfile(path):
        return None
    info = os.stat(path)
    what = (f"{os.path.basename(path)} is a video: {kind_of(path)}, {size(info.st_size)}, last changed "
            f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(info.st_mtime))}")
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return (f"{what}. Its pictures cannot be taken here: ffmpeg is not installed on this computer. Attached to "
                "a message in the chat, it is looked at there.", [])
    told = _ffmpeg(ffprobe, *_FFMPEG_READS, "-show_entries", "format=duration", "-of", "csv=p=0", path)
    try:
        seconds = float(told or b"")
    except ValueError:
        seconds = 0.0
    if seconds <= 0:
        return f"{what}. It could not be read as a video.", []
    count = min(VIDEO_FRAMES, max(1, round(seconds)))
    # Never larger than it is.
    fit = (f"scale='min({VIDEO_EDGE},iw)':'min({VIDEO_EDGE},ih)':force_original_aspect_ratio=decrease:"
           "force_divisible_by=2")
    frames = []
    for n in range(count):
        # Each from the middle of its stretch; the seek before the input goes by key frames, so a long file costs
        # no more than a short one.
        shot = _ffmpeg(ffmpeg, "-nostdin", "-ss", f"{seconds * (n + 0.5) / count:.3f}", *_FFMPEG_READS, "-i", path, "-frames:v",
                       "1", "-vf", fit, "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "5", "-")
        if shot:
            frames.append(base64.b64encode(shot).decode())
    if not frames:
        return f"{what}. It could not be read as a video.", []
    minutes, rest = divmod(int(seconds), 60)
    return (f"{what}, {minutes}:{rest:02d} long. {len(frames)} pictures were taken from it at even steps, in order; "
            "its sound is not included.", frames)


_PART = re.compile(r"\[(?:page|slide|sheet) (\d+)[\]:,]")
_UNREAD_PAGES = re.compile(r"\[(\d+) more pages not read\]")


def page_span(path: str, pages: list[int]) -> tuple[int, int] | str:
    """(offset, limit) of the lines `read` shows of a PDF's pages, a deck's slides or a workbook's sheets numbered in
    `pages`, from the [page n] line of the first to the last line of the last; all of a document whose lines are not in
    pages. A sentence for the model when one is past the last."""
    lines = _document_text(path, os.stat(path))
    if isinstance(lines, str):
        # A scanned PDF, read a line a page (`_scanned`).
        return min(pages), max(pages) - min(pages) + 1
    at = {int(found[1]): n for n, line in enumerate(lines or [], 1) if (found := _PART.match(line))}
    if not at:
        return 1, READ_LINES
    # A PDF past PDF_PAGES has its text read that far only (`pdf_lines`); its later pages are still there to draw.
    past = _UNREAD_PAGES.fullmatch(lines[-1])
    last = max(at) + (int(past[1]) if past else 0)
    if max(pages) > last:
        return f"{os.path.basename(path)} has {last} pages, slides or sheets: ask for numbers from 1 to {last}."
    if min(pages) not in at:
        return len(lines), 1
    return at[min(pages)], at.get(max(pages) + 1, len(lines) + 1) - at[min(pages)]


def _pdftoppm(program: str, path: str, page: int) -> bytes | None:
    """One page of a PDF as a JPEG drawn by poppler's pdftoppm, its long edge PICTURE_EDGE, in no window (consoles.hush);
    None when it failed or took too long."""
    try:
        done = subprocess.run([program, "-f", str(page), "-l", str(page), "-singlefile", "-jpeg", "-jpegopt", "quality=80",
                               "-scale-to", str(PICTURE_EDGE), path], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=_FFMPEG_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 and done.stdout else None


def page_pictures(path: str, pages: list[int]) -> tuple[list[str], str]:
    """The `pages` of a PDF as pictures for the model, JPEG in base64 in order, drawn by poppler's pdftoppm as Claude Code's
    Read draws a page range; and a line on what was not drawn. Without pdftoppm only pages that are pictures are drawn
    (`_scanned`), and the line says so."""
    program = shutil.which("pdftoppm")
    if not program:
        return [], ("\n[Pages that hold text are not drawn as pictures: pdftoppm (poppler) is not installed on this computer, "
                    "so their text is given]")
    drawn, missed = [], []
    for n in pages:
        shot = _pdftoppm(program, path, n)
        shown = _shown_bytes(shot) if shot else None
        if shown:
            drawn.append(shown)
        else:
            missed.append(n)
    return drawn, (f"\n[Not drawn: page{'s' * (len(missed) != 1)} {', '.join(map(str, missed))}]" if missed else "")


def read(path: str, offset: int = 1, limit: int = READ_LINES) -> str:
    """A file for the model: numbered lines of text in any common encoding, a document's text, a notebook's cells,
    or a sentence saying what a binary file is."""
    return _read(path, offset, limit)[0]


def notebook(path: str, offset: int = 1, limit: int = READ_LINES) -> tuple[str, list[str]] | None:
    """A Jupyter notebook read as `read` reads it, with the picture outputs of the lines it shows, JPEG in base64 in
    order, to be shown as a picture file is; None for any other file."""
    if os.path.splitext(path)[1].lower() != ".ipynb" or not os.path.isfile(path):
        return None
    out, pictures, _ = taken(path, offset, limit)
    return out, pictures


def taken(path: str, offset: int = 1, limit: int = READ_LINES) -> tuple[str, list[str], tuple[int, int, int] | None]:
    """`read`'s text, the pictures among the lines it shows (a notebook's outputs, a PDF's scanned pages), and the lines it showed as
    (first, last, of how many), None when it showed none or the file is past what is read whole: the reads before a
    change must together show every line (Claude Code: "a read cut short with a `PARTIAL view` notice doesn't
    count"; its ranged reads do)."""
    out, held, span = _read(path, offset, limit)
    return out, [shown for shown in map(_shown_bytes, held) if shown], span


# The text of the documents read last, by (path, time of last change, size): `_document_text`.
_DOCS: dict[tuple[str, int, int], list[str]] = {}
_DOCS_LOCK = threading.Lock()


def _document_text(path: str, info: os.stat_result) -> list[str] | str | None:
    """`pdf_lines` or `document_lines` of the file at `path`, kept until the file changes: a long document is read
    in parts ("read again with offset N"), and each part would extract the whole of it again. The lines kept are
    never changed by a reader, only sliced."""
    key = (norm(path), info.st_mtime_ns, info.st_size)
    with _DOCS_LOCK:
        kept = _DOCS.get(key)
    if kept is not None:
        return kept
    lines = pdf_lines(path) if os.path.splitext(path)[1].lower() == ".pdf" else document_lines(path)
    if isinstance(lines, list) and sum(map(len, lines)) <= DOC_KEPT_CHARS:
        with _DOCS_LOCK:
            _DOCS[key] = lines
            while len(_DOCS) > DOCS_KEPT:
                del _DOCS[next(iter(_DOCS))]
    return lines


_SCANNED = re.compile(r"\[page (\d+): no text, a picture\]")


def _scanned(path: str, lines: list[str] | str, first: int, limit: int) -> tuple[list[str] | str, str, dict[int, bytes], int]:
    """(lines, how it was read, the pictures by the index of their line, how many lines to give) of a PDF read from line
    `first` on: its pages that are pictures drawn as pictures (mibo.see.scan), SCANS at a time; one that is nothing else
    has a line a page."""
    from mibo.see import scan  # noqa: PLC0415 start
    how = ""
    if isinstance(lines, str):
        limit = max(1, min(limit, SCANS))
        count, drawn = scan.pages(path, range(first, first + limit))
        if not drawn and (first == 1 or first <= count):
            return lines, "", {}, limit
        lines = [f"[page {n}: no text, a picture]" for n in range(1, count + 1)]
        how = f", a scanned PDF of {count} pages, {SCANS} of them at a time"
    at = {int(found[1]): k for k, line in enumerate(lines[first - 1:first - 1 + limit], first - 1)
          if (found := _SCANNED.fullmatch(line))}
    if not at:
        return lines, how, {}, limit
    if not how:
        drawn = scan.pages(path, list(at)[:SCANS])[1]
    lines = list(lines)
    for k, (n, line) in enumerate(at.items()):
        if n not in drawn:
            lines[line] = f"[page {n}: no text, a picture " + (
                "that could not be drawn]" if k < SCANS else f"given with offset {line + 1}]")
    return lines, how, {at[n]: picture for n, picture in drawn.items()}, limit


def _read(path: str, offset: int, limit: int) -> tuple[str, list[bytes], tuple[int, int, int] | None]:
    """`read`'s text, the bytes of the pictures among the lines it shows (a notebook's, a PDF's scanned pages), and those
    lines (`taken`)."""
    if os.path.isdir(path):
        return f"{path} is a folder, not a file: list it with list_files.", [], None
    if not os.path.isfile(path):
        return f"{MISSING}file {path}. List the folder with list_files to see what is there.", [], None
    info = os.stat(path)
    pdf = os.path.splitext(path)[1].lower() == ".pdf"
    lines, how, held, cells = _document_text(path, info), "", {}, None
    if pdf:
        lines, how, held, limit = _scanned(path, lines, max(1, offset), limit)
    if isinstance(lines, str):
        return lines, [], None
    if pdf:
        how = how or f", text of the PDF, {sum(line.startswith('[page ') for line in lines)} pages read"
        # Drawn from the images alone (see/scan.py).
        how += "; a signature, stamp or note added to a scanned page in the file is not in its picture" if held else ""
    elif lines is None:
        with open(path, "rb") as f:
            data = f.read(TEXT_MAX + 1)
        # A file past TEXT_MAX is cut at its last whole line, as made.py cuts one: a cut inside a character would
        # make valid UTF-8 read as the ANSI code page.
        text = decode(data[:data.rfind(b"\n", 0, TEXT_MAX) + 1 or TEXT_MAX] if len(data) > TEXT_MAX else data)
        if text and text[1].startswith("utf-16") and len(data) > TEXT_MAX:
            # UTF-16 is cut at TEXT_MAX as it was: its line end is two bytes, and the cut above falls between them.
            text = decode(data[:TEXT_MAX])
        if text is None:
            return (f"{os.path.basename(path)} is not text: a {kind_of(path)} of {size(info.st_size)}, last changed "
                    f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(info.st_mtime))}. open with show true opens it "
                    "in its own program."), [], None
        cells = notebook_lines(text[0]) if path.lower().endswith(".ipynb") and len(data) <= TEXT_MAX else None
        if cells:
            (lines, held), how = cells, ", a Jupyter notebook read as its cells and their outputs"
        else:
            lines = text[0].splitlines()
            how = f", {text[1]}" + (", first 10 MB only" if len(data) > TEXT_MAX else "")
    else:
        how = f", text of the {kind_of(path)} document"
    total = len(lines)
    # As Claude Code's Read: "Reading an empty file returns a notice that the file exists but its contents are empty,
    # and an `offset` past the last line returns a notice giving the file's line count" (tools reference).
    if not total:
        return (f"{path} exists, but {'it holds no text' if info.st_size else 'its contents are empty'} "
                f"({size(info.st_size)}{how})."), [], (1, 0, 0)
    if offset > total:
        return (f"{path} has {total} line{'s' if total != 1 else ''} ({size(info.st_size)}{how}), so offset {offset} "
                f"is past its end: read it with an offset from 1 to {total}."), [], None
    start = max(1, offset)
    chosen = lines[start - 1:start - 1 + max(1, min(limit, READ_MAX))]
    body, used = [], 0.0
    for n, line in enumerate(chosen, start):
        row = f"{n:>5}\t{line[:LINE_CHARS]}" + (" […]" if len(line) > LINE_CHARS else "")
        used += context.text_tokens(row + "\n")
        if used > ANSWER_TOKENS:
            break
        body.append(row)
    end = start + len(body) - 1
    head = f"{path} ({size(info.st_size)}{how}; lines {start}-{end} of {total})"
    more = f"\n[{total - end} more lines: read again with offset {end + 1}]" if end < total else ""
    more += NOTEBOOK_EDITS if cells else ""
    span = (start, end, total) if info.st_size <= TEXT_MAX else None
    return head + "\n" + "\n".join(body) + more, [held[i] for i in sorted(held) if start - 1 <= i < end], span


def closed(path: str) -> str:
    """Why nothing can be said of the folder at `path`: the system does not let the app open it; "" when it does."""
    try:
        os.scandir(path).close()
    except OSError as e:
        # EPERM, not EACCES: what macOS answers for a folder its privacy settings keep from an app.
        return f"{path} could not be opened ({e.strerror})." + (
            " macOS keeps this folder closed to Mibo; the person can allow it in System Settings > Privacy & Security > "
            "Files and Folders." if sys.platform == "darwin" and e.errno == errno.EPERM else "")
    return ""


def _shut(folders: list[str]) -> str:
    """How many folders inside could not be opened, for the head of a listing or a search."""
    return f"{len(folders)} folder{'s' if len(folders) != 1 else ''} could not be opened" if folders else ""


class Held:
    """The folders the person's rules hold inside one that is searched or listed (grants.held_inside, as `rows`): named, never
    looked into, and told of in the answer when they were met."""

    def __init__(self, rows: list[dict] = ()):
        self.rows = {row["place"]: row for row in rows}
        self.met: dict[str, str] = {}

    def holds(self, path: str, place: str) -> bool:
        if place not in self.rows:
            return False
        self.met[path] = self.rows[place]["decision"]
        return True

    def told(self) -> str:
        if not self.met:
            return ""
        never, ask = ([path for path, said in self.met.items() if said == kind] for kind in ("deny", "ask"))
        return "\n[not looked into, by the person's own rules: " + "; ".join(filter(None, (
            f"{', '.join(never)} (never allowed)" if never else "",
            f"{', '.join(ask)} (they are asked every time: call this again with that folder as its path only when the task "
            "needs what is in it)" if ask else ""))) + ". Say so when it matters to the answer]"


@functools.cache
def _ignored_names() -> frozenset[str]:
    data = json.loads((PACKAGE_DIR / "data" / "ignored_folders.json").read_text(encoding="utf-8"))
    return frozenset(name.casefold() for name in data["folders"])


class Ignored:
    """What a recursive search or listing under `root` passes over (data/ignored_folders.json): version-control and
    dependency folders by name, and inside a Git repository what its .gitignore files name, read with pathspec as git
    reads them. `root` itself is always looked into, and so is all of it when the .gitignore above it names it."""

    def __init__(self, root: str):
        from pathspec import GitIgnoreSpec  # noqa: PLC0415 start
        self._spec = GitIgnoreSpec
        self.folders: list[str] = []
        self.files = 0
        top, above = root, []
        while not os.path.exists(os.path.join(top, ".git")) and os.path.dirname(top) != top:
            above.append(top := os.path.dirname(top))
        repo = os.path.exists(os.path.join(top, ".git"))
        chain = [pair for folder in reversed(above) if (pair := self._read(folder))] if repo else []
        if chain and self._matched(root, True, chain):
            chain = []
        # {folder: (whether it is inside a repository, the (folder, spec) of each .gitignore from the top down)}
        self.at = {root: (repo, chain)}

    def _read(self, folder: str):
        try:
            with open(os.path.join(folder, ".gitignore"), encoding="utf-8", errors="replace") as f:
                return folder, self._spec.from_lines(f.read().splitlines())
        except OSError:
            return None

    @staticmethod
    def _matched(path: str, folder: bool, chain) -> bool:
        # The deepest .gitignore that says anything of the path decides, as git's own precedence goes.
        for base, spec in reversed(chain):
            said = spec.check_file(os.path.relpath(path, base).replace(os.sep, "/") + ("/" if folder else "")).include
            if said is not None:
                return said
        return False

    def enter(self, folder: str, names: set[str]) -> None:
        """Reads what `folder`, whose entries are `names`, adds: a repository starts there, its .gitignore counts."""
        repo, chain = self.at.get(folder) or self.at.get(os.path.dirname(folder), (False, []))
        repo = repo or ".git" in names
        own = self._read(folder) if repo and ".gitignore" in names else None
        self.at[folder] = (repo, [*chain, own] if own else chain)

    def passes(self, entry) -> bool:
        """Whether `entry` is passed over; a folder passed over is named in `told`."""
        folder = entry.is_dir(follow_symlinks=False)
        chain = self.at.get(os.path.dirname(entry.path), (False, []))[1]
        if not ((folder and entry.name.casefold() in _ignored_names()) or (chain and self._matched(entry.path, folder, chain))):
            return False
        if folder:
            self.folders.append(entry.path)
        else:
            self.files += 1
        return True

    def told(self, root: str) -> str:
        """What was passed over, for the head of a listing or a search; "" for nothing."""
        if not self.folders and not self.files:
            return ""
        names = [composed(os.path.relpath(path, root)) for path in self.folders[:5]]
        return "; passed over as version-control, dependency or gitignored: " + ", ".join(filter(None, (
            ", ".join(names) + (f" and {len(self.folders) - 5} more folders" if len(self.folders) > 5 else ""),
            f"{self.files} gitignored file{'s' * (self.files != 1)}" if self.files else ""))) + " (give one as the path to look inside)"


def _walk(root: str, places, deep: bool, most: int = WALK_MOST, keys: bool = False, until: float | None = None,
          shut: list[str] | None = None, held: Held | None = None, ignored: Ignored | None = None):
    """(entry, is a link) under `root`: links and junctions are named but never followed, protected places
    skipped, but for a key file's own entry when `keys` (a name, a size and dates, never its contents), the folders of
    `held` named but not gone into, and what `ignored` passes over left out, its folders named; (None, False) last when it
    stopped at `most` entries or, given `until`, when that time (time.monotonic) had passed. Folders that could not be
    opened are added to `shut`."""
    stack, seen = [root], 0
    while stack and seen < most and (until is None or time.monotonic() <= until):
        folder = stack.pop()
        answers.at(folder)
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
        except OSError:
            if shut is not None:
                shut.append(folder)
            continue
        if ignored is not None:
            ignored.enter(folder, {entry.name for entry in entries})
        for entry in entries:
            seen += 1
            place = norm(entry.path)
            if places.blocked(place, False, kept=True):
                if keys and key_file(entry.path) and entry.is_file(follow_symlinks=False):
                    yield entry, False
                continue
            link = entry.is_symlink() or (entry.is_dir(follow_symlinks=False) and _junction(entry.path))
            if ignored is not None and not link and ignored.passes(entry):
                continue
            kept_out = held is not None and not link and held.holds(entry.path, place)
            yield entry, link
            if deep and not link and not kept_out and entry.is_dir(follow_symlinks=False):
                stack.append(entry.path)
    if stack:
        yield None, False


def _folder_total(path: str, places, most: int, until: float | None = None, shut: list[str] | None = None,
                  held: Held | None = None) -> tuple[int, int, bool]:
    """(files, bytes, whether it stopped at `most` entries or at the time `until`) of everything in a folder."""
    files = total = 0
    for entry, link in _walk(path, places, True, most, until=until, shut=shut, held=held):
        if entry is None:
            return files, total, True
        if not link and entry.is_file(follow_symlinks=False):
            files += 1
            total += entry.stat(follow_symlinks=False).st_size
    return files, total, False


def _named(name: str, pattern: str) -> bool:
    """Whether a file's name matches `pattern`: the whole of it as one wildcard pattern, or any of the patterns it
    lists with ; or , between them ("*.jpg;*.png"), as a file dialog's filter lists them."""
    name, pattern = one_name(name), one_name(pattern)
    return fnmatch.fnmatch(name, pattern) or any(
        fnmatch.fnmatch(name, part.strip()) for part in re.split(r"[;,]", pattern) if part.strip())


def _givable(path: str) -> bool:
    """Whether a file a listing or a search shows counts as found for an upload (engine/surface.py): a key file's name
    may be shown, its contents never go anywhere."""
    return not key_file(path)


def _listed_file(path: str, places, keys: bool, found: list[str]) -> str:
    """A file given where a folder was meant, as its folder's listing shows it: its date, its size and its name,
    and nothing of what it holds. One a listing leaves out (a protected place) is only said to be a file."""
    name = os.path.basename(path)
    if places.blocked(norm(path), False, kept=True) and not (keys and key_file(path)):
        return f"{path} is a file: read it with read_file."
    if _givable(path):
        found.append(path)
    info = os.stat(path)
    return (f"{path} is a file, not a folder (read_file reads it). As {os.path.dirname(path)} lists it:\n"
            f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(info.st_mtime))}  {size(info.st_size):>9}  {name}")


def _kept_whole(head: str, lines: list[str], shown: int, spill, what: str, narrow: str) -> str:
    """What follows the first `shown` of `lines`: where all of them are kept (engine/spill.py, by `spill`) for read_file, as dsh's
    capped glob and grep keep theirs; how to narrow it when they could not be kept."""
    if len(lines) <= shown:
        return ""
    whole, used = [head], len(head)
    for line in lines:
        used += len(line) + 1
        if used > SPILL_MOST:
            whole.append(f"[the rest not kept: past {SPILL_MOST:,} characters]")
            break
        whole.append(line)
    kept = spill("\n".join(whole)) if spill else ""
    if not kept:
        return f"\n[{len(lines) - shown} more{what} not shown: {narrow}]"
    return (f"\n[{len(lines) - shown} more{what} not shown. The whole list is in the file {kept}: read it with read_file, by "
            f"offset and limit, or {narrow}]")


def listing(path: str, places, pattern: str = "", recursive: bool = False, sort: str = "name",
            found: list[str] | None = None, held: Held | None = None, spill=None) -> str:
    """Files and folders under `path` with sizes and dates; a folder's own total when not recursive, and what `Ignored`
    passes over left out when recursive. A file at `path` is listed alone (`_listed_file`). The full path of each file
    shown is added to `found`; of the folders of `held` only the name is shown. A list past LIST_ROWS is kept whole by
    `spill` (`_kept_whole`)."""
    found, held = [] if found is None else found, held or Held()
    if os.path.isfile(path):
        return _listed_file(path, places, not guards.older("shell").key_names(), found)
    if not os.path.isdir(path):
        return f"{MISSING}folder {path}." if not os.path.exists(path) else f"{path} is a file: read it with read_file."
    refused = closed(path)
    if refused:
        return refused
    rows, cut, budget, unsized, partly, shut = [], False, WALK_MOST, 0, 0, []
    # The subfolders' totals share one stretch of time; the entries of `path` itself are always all listed.
    until = time.monotonic() + TOTALS_S
    # The lean set names key files in a listing (design 3.4, L9); the full set leaves them out (shell/older.py).
    keys = not guards.older("shell").key_names()
    ignored = Ignored(path) if recursive else None
    for entry, link in _walk(path, places, recursive, keys=keys, shut=shut, held=held, ignored=ignored):
        if entry is None:
            cut = True
            break
        is_dir = entry.is_dir(follow_symlinks=False) and not link
        if pattern and not _named(entry.name, pattern):
            continue
        if pattern and is_dir and recursive:
            continue
        info = entry.stat(follow_symlinks=False)
        if link:
            rows.append((entry.path, 0, info.st_mtime, "link"))
        elif entry.path in held.met:
            rows.append((entry.path, None, info.st_mtime, "folder, not looked into"))
        elif is_dir and recursive:
            rows.append((entry.path, 0, info.st_mtime, "folder"))
        elif is_dir and time.monotonic() > until:
            # Reached after the time for totals: named with no size, which is not counted, rather than as empty.
            unsized += 1
            rows.append((entry.path, None, info.st_mtime, "folder, size not counted"))
        elif is_dir:
            # Each folder's total, walked within what is left of one budget for the whole listing.
            count, total, cut_here = _folder_total(entry.path, places, max(1, budget), until, shut, held)
            budget -= count + 1
            partly += cut_here
            rows.append((entry.path, total, info.st_mtime,
                         f"folder, {'at least ' if cut_here else ''}{count} files"))
        else:
            rows.append((entry.path, info.st_size, info.st_mtime, ""))
    # By size, a folder whose size was not counted goes first: it is not known to be small.
    key = {"size": lambda r: (r[1] is not None, -(r[1] or 0)),
           "date": lambda r: -r[2]}.get(sort, lambda r: r[0].lower())
    rows.sort(key=key)
    short = ", ".join(filter(None, (f"{unsized} folders not sized" if unsized else "",
                                    f"{partly} folders sized only in part" if partly else "")))
    files = [r for r in rows if not r[3]]
    head = (f"{path}: {len(files)} files ({size(sum(r[1] for r in files))})"
            + (f", {len(rows) - len(files)} folders or links" if len(rows) > len(files) else "")
            + (f" matching {pattern}" if pattern else "") + (", everything inside" if recursive else "")
            + f", sorted by {sort if sort in ('size', 'date') else 'name'}"
            + (f"; stopped after {WALK_MOST} entries" if cut else "")
            + (f"; {_shut(shut)}" if shut else "")
            + (f"; totals stopped early: {short}" if short else "")
            + (ignored.told(path) if ignored else ""))
    lines = []
    found += [full for full, _, _, what in rows[:LIST_ROWS] if not what and _givable(full)]
    for full, n, mtime, what in rows:
        rel = composed(os.path.relpath(full, path))
        shown = "" if what == "link" or n is None else size(n) if (not what or not recursive) else ""
        lines.append(f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(mtime))}  {shown:>9}  {rel}"
                     + (f"  [{what}]" if what else ""))
    more = _kept_whole(head, lines, LIST_ROWS, spill, "", "narrow with pattern, or list a subfolder")
    return head + "\n" + ("\n".join(lines[:LIST_ROWS]) or EMPTY) + more + held.told()


def nothing(out: str) -> bool:
    """A read, a listing or a search whose answer `out` is that nothing by that name, or nothing at all, is there."""
    return out.startswith(MISSING) or out.endswith(("\n" + EMPTY, NO_HITS))


def _one_file_lines(path: str, info: os.stat_result) -> list[str] | str:
    """The lines of the one file a search was given, as `read` takes them (a PDF's and a document's text, kept by
    `_document_text`); or why it has none to search, for the model. A file kept online only is never opened."""
    if online_only(info):
        return "it is kept online only, not on this computer, so only its name was looked at."
    lines = _document_text(path, info)
    if isinstance(lines, str):
        return "its text could not be read. " + lines
    if lines is not None:
        return lines
    if info.st_size > TEXT_MAX:
        return f"it is {size(info.st_size)}, larger than the 10 MB searched as text; only its name was looked at."
    try:
        with open(path, "rb") as f:
            decoded = decode(f.read())
    except OSError as e:
        return f"it could not be opened ({type(e).__name__})."
    if decoded is None:
        return f"it is not text (a {kind_of(path)}), so only its name was looked at."
    return decoded[0].splitlines()


# What the lines of a document read say in the app's own words, which no search is for.
_MARKS = re.compile(r"^\[(?:page \d+(?:: no text, a picture)?|slide \d+|header|footer|footnotes|endnotes|comments|\d+ more pages not read)\]$"
                    rf"|, {office.UNWORKED}(?=\))| \(formula\)(?=\t|$)")


def _too_large(path: str) -> bool:
    """Whether a file past TEXT_MAX is one that a search would have read had it been smaller: a document, a PDF or text."""
    if os.path.splitext(path)[1].lower() in DOC_KINDS:
        return True
    try:
        with open(path, "rb") as f:
            return decode(f.read(4096)) is not None
    except OSError:
        return False


def matcher(text: str, how: str = "words", until: float | None = None):
    """A test of a line or a name for `text`, matched `how` (MATCHES), in any case. ValueError for a regular expression
    Python cannot read, for the model to fix. A regular expression stops at `until` (time.monotonic), matching nothing
    from then on."""
    if how == "regex":
        import regex  # noqa: PLC0415 start
        try:
            found = regex.compile(text, regex.IGNORECASE | regex.VERSION0).search
        except regex.error as e:
            raise ValueError(f"{text!r} is not a regular expression Python can read ({e}). Fix it, or search with match "
                             "words.") from e

        # Python's re backtracks with the GIL held, so a pattern such as (a+)+b could stop the whole app for hours;
        # ripgrep's engine never backtracks. regex is bounded by the search's time and lets other threads run.
        def hit(line: str) -> bool:
            try:
                left = max(0.001, until - time.monotonic()) if until else None
                return found(line, concurrent=True, timeout=left) is not None
            except TimeoutError:
                hit.late = True
                return False
        hit.late = False
        return hit
    words = [one_name(word) for word in text.split()] or [one_name(text)]
    test = any if how == "any" else all

    def holds(line: str) -> bool:
        plain = one_name(line)
        return test(word in plain for word in words)
    return holds


def _how_said(text: str, how: str) -> str:
    """How the head of a search names what it looked for."""
    if how == "words" and len(text.split()) > 1:
        return f"all of {text!r}, in any order"
    return {"any": f"any of {text!r}", "regex": f"the pattern {text!r}"}.get(how, repr(text))


def search(path: str, text: str, places, pattern: str = "", only: str = "", found: list[str] | None = None,
           took: list[str] | None = None, held: Held | None = None, how: str = "words", output: str = "lines",
           around: int = 0, spill=None) -> str:
    """Lines holding `text` (any case, matched `how`: MATCHES) in the files under `path`: text in every common encoding, a
    document's and a PDF's as `read` shows it, the PDFs last, as each takes longest; what could not be read is said beside
    the hits, and what `Ignored` passes over in the head. `output` "files" gives the files alone, "count" each file's lines
    that hold it; `around` lines before and after each line shown. With `only`, in the one file of that name in `path`
    itself, and when that file cannot be searched the answer says why rather than that nothing holds the text. A file kept
    online only is matched by its name and never opened. The full path of each file shown is added to `found`, and of each
    whose words were to `took`. The folders of `held` are passed over and named after the hits. Rows past SEARCH_ROWS are
    kept whole by `spill` (`_kept_whole`)."""
    if not os.path.isdir(path):
        return f"{MISSING}folder {path}."
    refused = closed(path)
    if refused:
        return refused
    found, took, held = [] if found is None else found, [] if took is None else took, held or Held()
    ignored = None if only else Ignored(path)
    until = time.monotonic() + SEARCH_S
    holds = matcher(text, how, until)
    # Per file in the order met: its relative path, whether its name holds it, and the lines shown of it.
    met: dict[str, list] = {}
    rows: list[tuple[str, str]] = []
    files, away, unsearched, shut, stopped = 0, 0, "", [], ""
    pdfs, unread, large, late, part = [], 0, 0, 0, 0

    def look(entry, rel: str, lines: list[str]) -> None:
        nonlocal part
        part += lines[-1:] != [] and lines[-1].endswith(" more pages not read]")
        at = {n for n, line in enumerate(lines) if holds(_MARKS.sub("", line))}
        if not at:
            return
        met.setdefault(entry.path, [rel, False, 0])[2] = len(at)
        took.append(entry.path)
        last = -1
        # As grep -C shows them: a line that holds it after a colon, one around it after a dash, "--" between groups.
        for n in sorted(at):
            first, end = max(n - around, last + 1), min(n + around, len(lines) - 1)
            if around and rows and first <= end and (last < 0 or first > last + 1):
                rows.append((entry.path, "--"))
            for k in range(first, end + 1):
                mark = ":" if k in at else "-"
                rows.append((entry.path, f"{rel}{mark}{k + 1}{mark} {lines[k].strip()[:300]}"))
            last = max(last, end)

    for entry, link in _walk(path, places, not only, shut=shut, held=held, ignored=ignored):
        if entry is None:
            stopped = f"[stopped after {WALK_MOST} entries]"
            break
        if time.monotonic() > until:
            stopped = f"[stopped after {SEARCH_S} s: narrow with path or pattern]"
            break
        if link or not entry.is_file(follow_symlinks=False):
            continue
        if only and one_path(entry.name) != one_path(only):
            continue
        if pattern and not _named(entry.name, pattern):
            continue
        # The name is matched first, so a binary or a large file is found by it too.
        rel = composed(os.path.relpath(entry.path, path))
        if holds(entry.name):
            met[entry.path] = [rel, True, 0]
            rows.append((entry.path, f"{rel}: (the name holds it)"))
        answers.at(entry.path)
        info = entry.stat(follow_symlinks=False)
        if only:
            lines = _one_file_lines(entry.path, info)
            if isinstance(lines, str):
                unsearched = lines
                continue
        elif online_only(info):
            away += 1
            continue
        elif info.st_size > TEXT_MAX:
            large += _too_large(entry.path)
            continue
        elif entry.name.lower().endswith(".pdf"):
            pdfs.append((entry, rel, info))
            continue
        else:
            lines = document_lines(entry.path)
        if lines is None:
            try:
                with open(entry.path, "rb") as f:
                    decoded = decode(f.read())
            except OSError:
                continue
            if decoded is None:
                continue
            lines = decoded[0].splitlines()
        files += 1
        look(entry, rel, lines)
    for n, (entry, rel, info) in enumerate(pdfs):
        if time.monotonic() > until:
            late = len(pdfs) - n
            break
        try:
            lines = _document_text(entry.path, info)
        except OSError:
            lines = ""
        if isinstance(lines, str):
            unread += 1
            continue
        files += 1
        look(entry, rel, lines)
    if getattr(holds, "late", False) and not stopped:
        stopped = f"[stopped after {SEARCH_S} s: narrow with path or pattern]"
    if output == "files":
        rows = [(full, rel) for full, (rel, _, _) in met.items()]
    elif output == "count":
        rows = [(full, f"{rel}: " + (f"{count} line{'s' * (count != 1)}" if count else "the name holds it"))
                for full, (rel, _, count) in met.items()]
    lines_shown = [line for _, line in rows]
    for full in dict.fromkeys(full for full, _ in rows[:SEARCH_ROWS]):
        if full not in found and _givable(full):
            found.append(full)
    if unsearched:
        # Not a search that found nothing (`nothing`): the text may well be in it.
        return (f"{os.path.join(path, only)} was not searched for {text!r}: {unsearched}"
                + ("\n" + "\n".join(lines_shown[:SEARCH_ROWS]) if rows else ""))
    # What was not opened is said inside the head, which still ends as `nothing` reads a search with no hits.
    aside = "; ".join(filter(None, (f"{away} online-only files by name only" if away else "", _shut(shut),
                                    ignored.told(path)[2:] if ignored else "")))
    head = (f"Searched {files} files under {path}" + (f" ({aside})" if aside else "")
            + f" for {_how_said(text, how)}: {len(met)} files hold it"
            + (f", in {sum(count for _, _, count in met.values())} lines" if output == "count" else ""))
    # After the hits, so that an answer with something left unread does not end as one that found nothing (`nothing`).
    left = ", ".join(filter(None, (
        f"{unread} PDF{'s' * (unread != 1)} with no text that can be read" if unread else "",
        f"{late} PDF{'s' * (late != 1)} not reached in {SEARCH_S} s (narrow with path or pattern)" if late else "",
        f"{large} file{'s' * (large != 1)} over 10 MB" if large else "")))
    head += f"; looked at by name only: {left}" if left else ""
    head += f"; read to page {PDF_PAGES} only: {part} PDF{'s' * (part != 1)}" if part else ""
    more = _kept_whole(head, lines_shown, SEARCH_ROWS, spill, " files" if output != "lines" else " lines",
                       "narrow with path or pattern")
    return (head + ("\n" + "\n".join(lines_shown[:SEARCH_ROWS]) if rows else "") + more
            + ("\n" + stopped if stopped else "") + held.told())


# ---------------------------------------------------------------- changes

def read_for_change(path: str) -> tuple[str, str, bytes]:
    """(text, encoding, the bytes as they are) of a text file about to be changed; ValueError says why not."""
    if not os.path.isfile(path):
        raise ValueError(f"There is no file {path}; write_file makes a new one.")
    if os.path.getsize(path) > TEXT_MAX:
        raise ValueError(f"{path} is larger than 10 MB, too large to edit this way.")
    with open(path, "rb") as f:
        data = f.read()
    decoded = decode(data)
    if decoded is None or document_lines(path) is not None:
        raise ValueError(f"{os.path.basename(path)} is not a plain text file ({kind_of(path)}), so it cannot be "
                         "edited as text.")
    # Changed only when its bytes read back as they are: a byte no encoding here holds would be lost (Claude Code's
    # tools "never convert a file's encoding on their own, so nothing was written", errors page).
    try:
        same = encode(decoded[0], decoded[1]) == data
    except UnicodeEncodeError:
        same = False
    if not same:
        raise ValueError(f"{os.path.basename(path)} is not valid {decoded[1]} text, so changing it here would lose "
                         "some of its bytes and nothing was written. Change it with a command that keeps its "
                         "encoding, or ask them whether to convert it to UTF-8.")
    return decoded[0], decoded[1], data


def document_for_change(path: str) -> bytes:
    """The bytes of a Word, Excel or PowerPoint file about to be changed; ValueError says why not."""
    if not os.path.isfile(path):
        raise ValueError(f"There is no file {path}; write_file makes a new one.")
    if os.path.getsize(path) > DOCUMENT_MAX:
        raise ValueError(f"{path} is larger than {DOCUMENT_MAX >> 20} MB, too large to change this way: undo could not give it back.")
    with open(path, "rb") as f:
        return f.read()


def replaced(text: str, old: str, new: str, every: bool, near: bool = True) -> str:
    """`text` with `old` replaced by `new`: exactly once unless `every`; ValueError says what went wrong, with nothing of the
    text in it unless `near`."""
    if not old:
        raise ValueError("old_string is empty: give the exact text to replace.")
    crlf = "\r\n" in text
    if old not in text and crlf and old.replace("\r\n", "\n").replace("\n", "\r\n") in text:
        old = old.replace("\r\n", "\n").replace("\n", "\r\n")
    if crlf and text.count("\n") == text.count("\r\n"):
        # The new lines end as every line of the file does.
        new = new.replace("\r\n", "\n").replace("\n", "\r\n")
    count = text.count(old)
    if count == 0 and not every:
        found, punctuation = loose.spans(text, old)
        if len(found) == 1:
            (start, end, shift), = found
            new = loose.indented(new, shift)
            return text[:start] + (loose.styled(new, text[start:end]) if punctuation else new) + text[end:]
        if found:
            raise ValueError(f"old_string is not in the file as written, and read with looser spaces and punctuation it "
                             f"is there {len(found)} times: give it exactly as read_file shows it, with more of the text "
                             "around it")
    if count == 0:
        close = difflib.get_close_matches(old.strip().splitlines()[0] if old.strip() else old,
                                          [line.strip() for line in text.splitlines()], n=2, cutoff=0.5) if near else []
        hint = ("; the nearest lines are: " + " | ".join(close)) if close else ""
        raise ValueError(f"old_string was not found in the file (it must match exactly, without the line numbers "
                         f"read_file shows){hint}")
    if count > 1 and not every:
        raise ValueError(f"old_string is in the file {count} times: give more of the text around it so it is found "
                         "once, or set replace_all to change every one")
    return text.replace(old, new) if every else text.replace(old, new, 1)


def diff(before: list[str], after: list[str], name: str, most: int = DIFF_LINES, around: int = 3) -> str:
    """The unified difference of two texts' lines, as coding agents show an edit: @@ hunks with `around` lines around
    each change, whole lines with their indentation; at most `most` lines, then how many more."""
    lines = list(difflib.unified_diff(before, after, name, name, lineterm="", n=around))[2:]
    return "\n".join(lines[:most]) + (f"\n… +{len(lines) - most}" if len(lines) > most else "")


# ---------------------------------------------------------------- the Recycle Bin

# After Electron's MoveItemToTrashWithError and DeleteFileProgressSink (shell/common/platform_util_win.cc, MIT, see
# NOTICE), what VS Code deletes with. SHFileOperation with FOF_NOCONFIRMATION answers "yes to all" when the bin cannot
# take an item and deletes it for good while reporting success (send2trash issue #94). IFileOperation asks a sink
# before each item: one on a volume without a bin (a network drive, a RAM disk) comes without
# TSF_DELETE_RECYCLE_IF_POSSIBLE, and the sink stops it there, untouched. An item larger than the bin holds comes with
# the flag all the same and is deleted for good (Windows 11 26200: a 10 GiB file, a 9727 MB bin), so such an item is
# measured against the bin first (`bin_room`) and not handed over; were one deleted for good all the same, the sink's
# PostDeleteItem names no item in the bin and it is not reported as moved.
# CLSID_FileOperation, IID_IFileOperation, IID_IFileOperationProgressSink, IID_IShellItem, IID_IUnknown as
# shobjidl_core.h of the Windows SDK gives them (the same in Wine's shobjidl.idl).
_CLSID_FILE_OPERATION = "3ad05575-8857-4850-9277-11b85bdb8e09"
_IID_FILE_OPERATION = "947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8"
_IID_PROGRESS_SINK = "04b0f1a7-9490-44bc-96e1-4296a31252e2"
_IID_SHELL_ITEM = "43826d1e-e718-42ee-bc55-a1e261c37bfe"
_IID_UNKNOWN = "00000000-0000-0000-c000-000000000046"
# Electron's flags: FOF_NO_UI (0x614: FOF_SILENT, FOF_NOCONFIRMATION, FOF_NOERRORUI, FOF_NOCONFIRMMKDIR) |
# FOFX_ADDUNDORECORD | FOF_NOERRORUI | FOF_SILENT | FOFX_RECYCLEONDELETE (shellapi.h, shobjidl_core.h). Its
# FOFX_SHOWELEVATIONPROMPT is left out: Mibo never elevates and shows no window, so an item that would need
# administrator rights is not moved.
RECYCLE_FLAGS = 0x0614 | 0x20000000 | 0x0400 | 0x0004 | 0x00080000
# TSF_DELETE_RECYCLE_IF_POSSIBLE in PreDeleteItem's flags.
_RECYCLE_IF_POSSIBLE = 0x80
# IFileOperation's vtable slots (shobjidl_core.h order, after IUnknown's three).
_SET_OPERATION_FLAGS, _DELETE_ITEM, _PERFORM_OPERATIONS, _ANY_ABORTED, _RELEASE = 5, 18, 21, 22, 2
# IFileOperationProgressSink's vtable in shobjidl_core.h order, each slot's parameters after `this`: D a DWORD, P a
# pointer (an item, a string, an interface), H an HRESULT, U a UINT. QueryInterface, AddRef, Release, StartOperations,
# FinishOperations, Pre/PostRenameItem, Pre/PostMoveItem, Pre/PostCopyItem, Pre/PostDeleteItem, Pre/PostNewItem,
# UpdateProgress, ResetTimer, PauseTimer, ResumeTimer.
_SINK_SLOTS = ("PP", "", "", "", "H", "DPP", "DPPHP", "DPPP", "DPPPHP", "DPPP", "DPPPHP", "DP", "DPHP", "DPP",
               "DPPPDHP", "UU", "", "", "")
_S_OK = 0
_E_ABORT, _E_NOINTERFACE, _E_INVALIDARG = (h - (1 << 32) for h in (0x80004004, 0x80004002, 0x80070057))


def recycle(paths: list[str]) -> bool:
    """Moves files and folders to the Recycle Bin (the Trash off Windows, trash.move), each on its own; True when every
    path was moved there. An item on a volume without a bin, or larger than its bin holds (`bin_room`), is left where
    it is, untouched, and the others still go."""
    full = [os.path.abspath(p) for p in paths]
    fits = []
    for path in full:
        # Windows deletes an item larger than the bin holds for good, past the sink's reach: it is not handed over.
        # One whose size cannot be read is not either.
        try:
            fits.append(bin_takes(path))
        except OSError:
            fits.append(False)
    if sys.platform != "win32":
        moved = []
        for path, ok in zip(full, fits):
            with contextlib.suppress(OSError):
                moved.append(ok and trash.move(path))
        return len(moved) == len(full) and all(moved)
    # IFileOperation works only in a single-threaded apartment: a thread of its own is made one, as Electron hands
    # it to a COM STA thread. A path without its full path is not recycled (SHFILEOPSTRUCT's documentation).
    with ThreadPoolExecutor(1) as pool:
        moved = pool.submit(_recycle_each, [p for p, ok in zip(full, fits) if ok]).result()
    return all(fits) and all(moved)


def _recycle_each(paths: list[str]) -> list[bool]:
    """Electron's MoveItemToTrashWithError for each path in turn, in raw COM through ctypes on this thread: whether
    each went to the bin."""
    import ctypes  # noqa: PLC0415 platform
    from ctypes import wintypes  # noqa: PLC0415 platform
    ole32, shell32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")
    P, HR = ctypes.c_void_p, ctypes.c_long
    initialize = ctypes.WINFUNCTYPE(HR, P, wintypes.DWORD)(("CoInitializeEx", ole32))
    uninitialize = ctypes.WINFUNCTYPE(None)(("CoUninitialize", ole32))
    create = ctypes.WINFUNCTYPE(HR, P, P, wintypes.DWORD, P, P)(("CoCreateInstance", ole32))
    parse = ctypes.WINFUNCTYPE(HR, wintypes.LPCWSTR, P, P, P)(("SHCreateItemFromParsingName", shell32))

    def guid(text: str):
        return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)

    def method(obj: int, slot: int, *types):
        """`obj`'s function at `slot` of its vtable, `obj` given as its first argument."""
        vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(P)))[0]
        return functools.partial(ctypes.WINFUNCTYPE(HR, P, *types)(vtable[slot]), obj)

    # The sink: a pointer to its vtable is the whole object, its IUnknown answering for itself alone. It and its
    # callbacks live until every operation that holds it is released.
    refs, known = [0], {uuid.UUID(_IID_UNKNOWN).bytes_le, uuid.UUID(_IID_PROGRESS_SINK).bytes_le}

    def query(this, riid, out):
        if not out:
            return _E_INVALIDARG
        found = ctypes.string_at(riid, 16) in known
        P.from_address(out).value = this if found else None
        refs[0] += found
        return _S_OK if found else _E_NOINTERFACE

    def counted(step: int):
        def count(this):
            refs[0] += step
            return refs[0]
        return count

    def pre_delete(this, flags, item):
        # The flag is missing for an item whose volume has no bin: E_ABORT cancels its delete before anything of it
        # is gone (Electron's PreDeleteItem).
        return _S_OK if flags & _RECYCLE_IF_POSSIBLE else _E_ABORT

    placed: list[bool] = []

    def post_delete(this, flags, item, result, in_bin):
        # `in_bin` is the item in the Recycle Bin, null when it was deleted for good (IFileOperationProgressSink).
        placed.append(result >= 0 and bool(in_bin))
        return _S_OK

    kinds = {"D": wintypes.DWORD, "P": P, "H": HR, "U": wintypes.UINT}
    own = {0: query, 1: counted(1), 2: counted(-1), 11: pre_delete, 12: post_delete}
    callbacks = [ctypes.WINFUNCTYPE(ctypes.c_ulong if slot in (1, 2) else HR, P, *(kinds[c] for c in params))(
        own.get(slot, lambda *_: _S_OK)) for slot, params in enumerate(_SINK_SLOTS)]
    vtable = (P * len(callbacks))(*(ctypes.cast(c, P).value for c in callbacks))
    sink = P(ctypes.addressof(vtable))
    clsid, iid_op, iid_item = guid(_CLSID_FILE_OPERATION), guid(_IID_FILE_OPERATION), guid(_IID_SHELL_ITEM)

    def one(path: str) -> bool:
        op, item, aborted = P(), P(), wintypes.BOOL()
        placed.clear()
        if create(ctypes.byref(clsid), None, 0x17, ctypes.byref(iid_op), ctypes.byref(op)) < 0:  # CLSCTX_ALL
            return False
        try:
            if parse(path, None, ctypes.byref(iid_item), ctypes.byref(item)) < 0:
                return False
            try:
                # A sink that stopped the item shows as a failed PerformOperations or as an operation aborted.
                return (method(op.value, _SET_OPERATION_FLAGS, wintypes.DWORD)(RECYCLE_FLAGS) >= 0
                        and method(op.value, _DELETE_ITEM, P, P)(item.value, ctypes.addressof(sink)) >= 0
                        and method(op.value, _PERFORM_OPERATIONS)() >= 0
                        and method(op.value, _ANY_ABORTED, P)(ctypes.byref(aborted)) >= 0 and not aborted.value
                        and bool(placed) and all(placed))
            finally:
                method(item.value, _RELEASE)()
        finally:
            method(op.value, _RELEASE)()

    started = initialize(None, 0x2)  # COINIT_APARTMENTTHREADED
    try:
        return [one(path) for path in paths]
    finally:
        if started >= 0:
            uninitialize()


def destroy(paths: list[str], stop=None) -> None:
    """Deletes each path for good in the app's own process, as a file tool works, for a delete the person said yes to
    after the Recycle Bin could not take it: a link or junction as itself, never what it points to; a folder's items
    first, then the folder; read-only ones too. `stop` set (the turn ended) ends it before the next item. What could
    not be deleted is left."""

    def gone(path: str) -> None:
        if stop is not None and stop.is_set():
            raise InterruptedError(path)
        folder = os.path.isdir(path)
        if folder and not os.path.islink(path) and not _junction(path):
            with os.scandir(path) as entries:
                inside = [entry.path for entry in entries]
            for item in inside:
                gone(item)
        # os.remove takes a link or junction to a folder as itself, as it does a file.
        remove = os.rmdir if folder and not os.path.islink(path) and not _junction(path) else os.remove
        try:
            remove(path)
        except PermissionError:
            if sys.platform != "win32":
                raise
            # Windows will not delete what is read-only: the attribute is cleared and the step tried once more.
            os.chmod(path, stat.S_IWRITE)
            remove(path)

    for path in paths:
        with contextlib.suppress(OSError):
            gone(path)


# The Recycle Bin's size when the person never set it, since Windows Vista: "ten percent of the first 40 GB of
# quota, and five percent of any quota above 40 GB" (Raymond Chen, The Old New Thing, 2014-07-01), taken of the
# volume's size.
BIN_FIRST = 40 << 30
BIN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume"
# The policy "Do not move deleted files to the Recycle Bin", for this person or the whole computer (only read).
NO_BIN_POLICY = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"


def bin_room(path: str) -> int:
    """How many bytes the Recycle Bin of `path`'s volume holds; 0 where Windows deletes for good: a policy keeps
    deletes out of the bin, the volume is not a fixed drive of this computer, or its bin is set to delete at once.
    run.py's BIN reads it the same way (Mibo.Room.Of). A Trash off Windows has no size of its own: it is there or not."""
    if sys.platform != "win32":
        return sys.maxsize if trash.takes(path) else 0
    import ctypes  # noqa: PLC0415 platform
    import winreg  # noqa: PLC0415 platform
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with contextlib.suppress(OSError), winreg.OpenKey(hive, NO_BIN_POLICY) as key:
            if winreg.QueryValueEx(key, "NoRecycleFiles")[0] == 1:
                return 0
    kernel32 = ctypes.windll.kernel32
    # The volume the path is on, so a folder mounted from another volume is judged by its own.
    full = os.path.abspath(path)
    root = ctypes.create_unicode_buffer(len(full) + 2)
    if not kernel32.GetVolumePathNameW(full, root, len(root)) or kernel32.GetDriveTypeW(root.value) != 3:
        return 0  # not DRIVE_FIXED
    volume = ctypes.create_unicode_buffer(64)
    if not kernel32.GetVolumeNameForVolumeMountPointW(root.value, volume, 64):
        return 0
    guid = volume.value[volume.value.find("{"):volume.value.find("}") + 1]
    set_to = {"NukeOnDelete": 0, "MaxCapacity": None}
    with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{BIN_KEY}\\{guid}") as key:
        for name in set_to:
            with contextlib.suppress(OSError):
                set_to[name] = winreg.QueryValueEx(key, name)[0]
    if set_to["NukeOnDelete"]:
        return 0
    total = shutil.disk_usage(root.value).total
    # Windows keeps the size in whole megabytes (MaxCapacity).
    room = (set_to["MaxCapacity"] if set_to["MaxCapacity"] is not None else int(
        (0.10 * min(total, BIN_FIRST) + 0.05 * max(total - BIN_FIRST, 0)) // (1 << 20))) << 20
    # The policy "Maximum allowed Recycle Bin size", a percentage of the volume, comes before the person's own.
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with contextlib.suppress(OSError), winreg.OpenKey(hive, NO_BIN_POLICY) as key:
            room = min(room, total // 100 * winreg.QueryValueEx(key, "RecycleBinSize")[0])
    return room


def bin_takes(path: str) -> bool:
    """Whether the Recycle Bin of `path`'s volume takes it whole: there is one, and the item is no larger than it
    holds. OSError when its size cannot be read."""
    room = bin_room(path)
    return bool(room) and (sys.platform != "win32" or not _larger(path, room))


def bin_refuses(path: str) -> bool:
    """Whether `path` stays out of the Recycle Bin because the bin cannot take it (`bin_takes`), which Windows asks
    about before deleting for good; False for one whose size cannot be read."""
    try:
        return not bin_takes(path)
    except OSError:
        return False


def bin_keeps(paths: list[str], size: int) -> bool:
    """Whether the Recycle Bin takes these `size` bytes back whole: each path on a volume with a bin (`bin_room`)
    and the bytes within what that bin holds. Past that Windows deletes for good, so such a delete is costly
    (cardwait.COSTLY); `recycle` leaves such an item where it is."""
    return all(room and size <= room for room in map(bin_room, paths))


def _larger(path: str, limit: int) -> bool:
    """Whether `path`, with all a folder holds, is larger than `limit` bytes; a link or junction counts as itself,
    never what it points to. It stops once past."""
    reparse = stat.FILE_ATTRIBUTE_REPARSE_POINT
    top = os.stat(path, follow_symlinks=False)
    if top.st_file_attributes & reparse or not stat.S_ISDIR(top.st_mode):
        return top.st_size > limit
    size, todo = 0, [path]
    while todo:
        with os.scandir(todo.pop()) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if info.st_file_attributes & reparse or not stat.S_ISDIR(info.st_mode):
                    size += info.st_size
                    if size > limit:
                        return True
                else:
                    todo.append(entry.path)
    return False


def _copy(src: str, to: str, whole: bool = False) -> str:
    """A file or a folder copied to `to`, where nothing is yet; what could not be copied of a folder is said and the
    rest stays, as Explorer's skip leaves it. With `whole` (a move's copy) it is all or nothing, a link copied as
    itself. A copy that failed is taken away again."""
    if os.path.lexists(to):
        raise FileExistsError(errno.EEXIST, "something is already there", to)
    try:
        if os.path.isdir(src) and not (whole and os.path.islink(src)):
            shutil.copytree(src, to, symlinks=True)
        else:
            shutil.copy2(src, to, follow_symlinks=not whole)
    except shutil.Error as e:
        # copytree went on past each item it could not copy, and lists them.
        missed = e.args[0]
        told = "; ".join(str(why) for _, _, why in missed[:3]) + (
            f"; and {len(missed) - 3} more" if len(missed) > 3 else "")
        # A file cut off part way would look whole.
        destroy([to] if whole else [part for _, part, _ in missed if not os.path.isdir(part)])
        if whole:
            raise OSError(errno.EIO, told, src) from e
        return told
    except OSError:
        destroy([to])
        raise
    return ""


def beside(path: str) -> str:
    """A name of the app's own in the folder of `path`, for what is made ready there first."""
    return os.path.join(os.path.dirname(os.path.realpath(path)), f".{secrets.token_hex(8)}.mibo")


def _in_place(path: str, content: BinaryIO) -> None:
    content.seek(0)
    with open(path, "wb") as f:
        shutil.copyfileobj(content, f)


def _swap(path: str, ready: str) -> None:
    """`ready` put in place of the file at `path` in one step, which keeps the file's rights and marks."""
    if sys.platform == "win32":
        from mibo.system import win32  # noqa: PLC0415 platform
        win32.replace_file(path, ready)
    else:
        if not os.access(path, os.W_OK):
            # A rename would replace a read-only file, which ReplaceFileW and a write in place leave alone.
            raise PermissionError(13, "the file is read-only", path)
        # A rename gives the file the new one's rights.
        shutil.copymode(path, ready)
        os.replace(ready, path)


def write_whole(path: str, content: BinaryIO) -> None:
    """`content` written to `path`: beside it first, then put in its place in one step (dsh's file-operations "atomic
    publication"), so a crash, a full disk or a sync client reading part way never meets a file cut short. A file there
    keeps its rights and marks (ReplaceFileW on Windows); one with other names, and one in a folder that takes no new
    file, is written in place, which keeps them."""
    place = os.path.realpath(path)
    ready = beside(place)
    try:
        try:
            with open(ready, "xb") as f:
                shutil.copyfileobj(content, f)
                f.flush()
                os.fsync(f.fileno())
        except PermissionError:
            _in_place(place, content)
            return
        if not os.path.lexists(place):
            os.rename(ready, place)
        elif os.stat(place).st_nlink > 1:
            _in_place(place, content)
        else:
            try:
                _swap(place, ready)
            except PermissionError:
                # Held open by a program that lets it be written but not replaced; a read-only file fails here too.
                _in_place(place, content)
    finally:
        remove([ready])


def relocate(src: str, to: str) -> bool:
    """One item moved: a rename, which takes all of it or changes nothing; onto another volume, copied whole before
    the original goes. False when what is left of the original could not be deleted after that."""
    if os.path.lexists(to) and not (os.path.exists(to) and os.path.samefile(src, to)):
        # Made since the move was judged: a rename would replace it on macOS and Linux.
        raise FileExistsError(errno.EEXIST, "something is already there", to)
    try:
        os.rename(src, to)
        return True
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
    _copy(src, to, whole=True)
    destroy([src])
    return not os.path.lexists(src)


def move(moves: list[dict], copy: bool) -> list[tuple[dict, OSError | None, str]]:
    """Does each move or copy on its own, never replacing a file: (the move, why it was not made, what of it was
    not: what a copy left out, or what became of an original that is still there)."""
    done = []
    for m in moves:
        failed, short = None, ""
        try:
            if m["folder"]:
                os.makedirs(m["folder"], exist_ok=True)
            if copy:
                short = _copy(m["from"], m["to"])
            elif not relocate(m["from"], m["to"]):
                short = "the original could not be deleted whole (in use, or no access): what is left of it is still there"
        except OSError as e:
            failed = e
        done.append((m, failed, short))
    return done
