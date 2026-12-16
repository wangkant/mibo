"""Office documents made and changed as files: a Word document, an Excel workbook, a PowerPoint deck.

write_file's text for a .docx, .xlsx or .pptx path is Markdown, the form a model writes without being taught;
the module for the format (docx.py, xlsx.py, pptx.py, each on the library made for it) turns it into the finished
document, so a document someone asks for is a file and no program's window is driven for it. edit_file's exact
replacement is done inside the document, which keeps its styles, pictures and layout.

Each module has make(text), replaced(data, old, new, every) and summary(data); a deck's make also takes the bytes
of the pictures it places, which pptx.pictures(text) names and the file tool reads as read_file would (shell/filejob.py),
and pptx.notes(text) and docx.notes(text) say what in it was made otherwise than written.

The model designs a deck or a document: front matter at the top of its Markdown (design.py) names its colours,
typefaces and more, and a slide's own comment names its layout. write_file's result says back the design as made
and each slide's layout (outline), so the model sees what it made without opening it. This one picks the module by the file's
extension, turns away bytes from disk that are not a document of that kind before a library reads them, and writes
every document the same way: the same text makes the same bytes.
"""
from __future__ import annotations

import importlib
import io
import re
import unicodedata
import zipfile
import zlib
from xml.etree import ElementTree

from mibo.shell.office.design import front_matter

KINDS = (".docx", ".xlsx", ".pptx")
# The formats before 2007, which these libraries do not write, and the one each became.
OLD = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}
NAMES = {".docx": "Word document", ".xlsx": "Excel workbook", ".pptx": "PowerPoint deck"}
# What the parts of one document may add up to once unpacked; more is not a document a person made.
UNPACKED_MOST = 512 * 1024 * 1024
# The relationship that names a package's main part.
_MAIN = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument"
# The main part's content type for each kind (a template or a macro-enabled file has its own).
_TYPES = {".docx": "wordprocessingml.document.main", ".xlsx": "spreadsheetml.sheet.main",
          ".pptx": "presentationml.presentation.main"}
# What a document made here cannot hold, by the Markdown that asks for it, and the kinds it is so for (a code block
# in a document or on a slide is the code shown, as asked; a deck places pictures and draws a chart from a table in
# a ```chart block, pptx.py); write_file's result names it so the person is told.
_NOT_MADE = (
    ("pictures", re.compile(r"!\[[^\]]*\]\([^)]*\)"), (".docx", ".xlsx")),
    ("footnotes", re.compile(r"\[\^[^\]\s]+\]"), KINDS),
    ("table of contents", re.compile(r"^\s*(?:\[TOC\]|\[\[_TOC_\]\]|\\tableofcontents|\{:\s*toc\s*\})\s*$",
                                       re.I | re.M), KINDS),
    ("charts or diagrams", re.compile(r"^\s*(?:```|~~~)\s*(?:mermaid|chart|vega|plantuml)", re.I | re.M),
     (".docx", ".xlsx")),
    ("diagrams", re.compile(r"^\s*(?:```|~~~)\s*(?:mermaid|vega|plantuml)", re.I | re.M), (".pptx",)),
    ("macros", re.compile(r"^\s*(?:```|~~~)\s*(?:vba|vb)\b", re.I | re.M), (".xlsx",)),
)


def text_width(text: str, wide: str = "WF") -> int:
    """The text's width in half-ems: a character whose East Asian width is one of `wide` counts two, any other one."""
    return sum(2 if unicodedata.east_asian_width(ch) in wide else 1 for ch in text)


def _module(ext: str):
    return importlib.import_module(f"{__name__}.{ext[1:]}")


def _fixed(data: bytes) -> bytes:
    """The package again with every part's date set to one fixed time, so the same document is the same bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            if not info.is_dir():
                target.writestr(zipfile.ZipInfo(info.filename, (1980, 1, 1, 0, 0, 0)), source.read(info),
                                zipfile.ZIP_DEFLATED)
    return out.getvalue()


def check(ext: str, data: bytes, name: str) -> None:
    """ValueError when `data` from disk is not a document of kind `ext` that the library can open: an old-format
    or password-protected file under the new name, a damaged package, or one that unpacks to far more than it is."""
    kind = NAMES[ext]
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError(f"{name} is protected with a password, or is an old-format file under a {ext} name, so it "
                         f"cannot be changed here. Ask them to save it as a {kind} without a password first.")
    damaged = ValueError(f"{name} is not a {kind} that can be opened: the file is damaged or of another kind.")
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise damaged
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        names = set(package.namelist())
        if sum(info.file_size for info in package.infolist()) > UNPACKED_MOST:
            raise ValueError(f"{name} unpacks to more than {UNPACKED_MOST >> 20} MB, too large to change here.")
        if not {"_rels/.rels", "[Content_Types].xml"} <= names:
            raise damaged
        try:
            if package.testzip() is not None:
                raise damaged
            rels = ElementTree.fromstring(package.read("_rels/.rels"))
            types = package.read("[Content_Types].xml").decode("utf-8", "replace")
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, ElementTree.ParseError):
            raise damaged from None
    main = next((r.get("Target", "").lstrip("/") for r in rels if r.get("Type") == _MAIN), "")
    if main not in names or _TYPES[ext] not in types:
        raise damaged


def not_made(ext: str, text: str) -> list[str]:
    """What the Markdown `text` asks for that a document of kind `ext` made here cannot hold."""
    return [name for name, pattern, kinds in _NOT_MADE if ext in kinds and pattern.search(text)]


def pictures(ext: str, text: str) -> list[str]:
    """The picture files a document of kind `ext` made from `text` places, by their paths as written."""
    return _module(ext).pictures(text) if ext == ".pptx" else []


def notes(ext: str, text: str) -> list[str]:
    """What else in `text` a document of kind `ext` is made otherwise than written, for write_file's result."""
    if ext == ".xlsx":
        return ["front matter is for decks and documents; a workbook is made without it"] if front_matter(text)[0]             else []
    return _module(ext).notes(text)


def outline(ext: str, text: str) -> str:
    """The design a deck made from `text` has and each slide's layout, in a line for write_file's result; empty for
    other kinds."""
    return _module(ext).outline(text) if ext == ".pptx" else ""


def make(ext: str, text: str, images: dict[str, bytes] | None = None) -> bytes:
    """The document of kind `ext` that `text`, written as Markdown, describes; a deck holds the pictures in `images`
    (each one's bytes by its path as written)."""
    if ext == ".xlsx":
        text = front_matter(text)[1]
    return _fixed(_module(ext).make(text, images) if ext == ".pptx" else _module(ext).make(text))


def replaced(ext: str, data: bytes, old: str, new: str, every: bool, name: str = "the file") -> bytes:
    """The document with `old` replaced by `new`, exactly once unless `every`; ValueError says what went wrong."""
    check(ext, data, name)
    return _fixed(_module(ext).replaced(data, old, new, every))


def summary(ext: str, data: bytes) -> str:
    """What the document holds, in a few words for the model."""
    return _module(ext).summary(data)
