"""Office documents made and changed as files: a Word document, an Excel workbook, a PowerPoint deck.

write_file's Markdown, the form a model writes untaught, becomes the finished file, so no program's window is driven;
edit_file replaces text inside, keeping styles and layout. Each module has make, replaced and summary; this one picks
it by extension, refuses bytes that are not that kind of document, and makes the same bytes from the same text."""
from __future__ import annotations

import importlib
import io
import posixpath
import re
import unicodedata
import zipfile
import zlib
from collections.abc import Iterable
from xml.etree import ElementTree

from mibo.shell.office.design import front_matter

KINDS = (".docx", ".xlsx", ".pptx")
# The formats before 2007, which these libraries do not write, and the one each became.
OLD = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx"}
# The same with macros in them, read here and not changed.
MACROS = {".docm": ".docx", ".xlsm": ".xlsx", ".pptm": ".pptx"}
NAMES = {".docx": "Word document", ".xlsx": "Excel workbook", ".pptx": "PowerPoint deck"}
# Said in a workbook's lines (xlsx.py) for a formula whose result the file does not hold.
UNWORKED = "worked out when Excel opens it"
# What the parts of one document may add up to once unpacked; more is not a document a person made.
UNPACKED_MOST = 512 * 1024 * 1024
# What one part of XML may be once unpacked, but for a workbook's cells and words, which are as long as its rows: read whole, a
# part takes some thirty times its size [own choice; the parts of decks and documents people made are a tenth of it].
PART_MOST = 32 * 1024 * 1024
_ROWS = re.compile(r"xl/(?:worksheets/|sharedStrings)")
# The main part's content type for each kind (a template or a macro-enabled file has its own).
_TYPES = {".docx": "wordprocessingml.document.main", ".xlsx": "spreadsheetml.sheet.main",
          ".pptx": "presentationml.presentation.main"}
# The spaces of the elements read here, by their names in a Strict Open XML file (`parsed`).
_USUAL = {name: f"http://schemas.openxmlformats.org/{name}/2006/main"
          for name in ("wordprocessingml", "drawingml", "presentationml")}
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


def parsed(part: bytes):
    """A part's root. One saved as Strict Open XML names the same elements in another space (ISO/IEC 29500-1, annex A), and
    is read by the names every other file has."""
    if b"http://purl.oclc.org/ooxml/" in part:
        for name, usual in _USUAL.items():
            part = part.replace(f"http://purl.oclc.org/ooxml/{name}/main".encode(), usual.encode())
    return ElementTree.fromstring(part)


def related(package: zipfile.ZipFile, part: str = "") -> list[tuple[str, str, str]]:
    """(kind, id, place) of each part of a package that `part` points to and that is there, by the last word of its
    relationship's type; what the package itself points to for "", its main part as "officeDocument"."""
    folder, _, name = part.rpartition("/")
    rels, names = posixpath.join(folder, "_rels", f"{name}.rels"), set(package.namelist())
    if rels not in names:
        return []
    found = [(rel.get("Type", "").rpartition("/")[2], rel.get("Id", ""),
              posixpath.normpath(posixpath.join("/", folder, rel.get("Target", ""))).lstrip("/"))
             for rel in ElementTree.fromstring(package.read(rels)) if rel.get("TargetMode") != "External"]
    return [one for one in found if one[2] in names]


# What a document holds that its Markdown does not say, by the parts it stands in, one and many.
_HELD = (("chart", "charts", re.compile(r"/charts/chart\d*\.xml$")), ("picture", "pictures", re.compile(r"/media/[^/]+$")),
         ("page of speaker notes", "pages of speaker notes", re.compile(r"/notesSlides/notesSlide\d+\.xml$")),
         ("comment part", "comment parts", re.compile(r"comments?\d*\.xml$", re.I)),
         ("header or footer", "headers or footers", re.compile(r"^word/(?:header|footer)\d*\.xml$")),
         ("table", "tables", re.compile(r"^xl/tables/")), ("diagram", "diagrams", re.compile(r"/diagrams/data\d*\.xml$")),
         ("embedded file", "embedded files", re.compile(r"/embeddings/[^/]+$")), ("sheet", "sheets", re.compile(r"^xl/worksheets/[^/]+\.xml$")))


# What a workbook's sheets and styles say that a table does not, by their XML.
_SHEET_SAYS = (("colour rule", "colour rules", re.compile(rb"<(?:\w+:)?conditionalFormatting\b")),
               ("print header", "print headers", re.compile(rb"<(?:\w+:)?headerFooter\b")),
               ("dropdown list", "dropdown lists", re.compile(rb"<(?:\w+:)?dataValidation\b")),
               ("hidden row or column", "hidden rows or columns", re.compile(rb"<(?:\w+:)?(?:col|row)\b[^>]*\bhidden=\"(?:1|true)\"")),
               ("fixed pane", "fixed panes", re.compile(rb"<(?:\w+:)?pane\b[^>]*\bstate=\"frozen")),
               ("formula", "formulas", re.compile(rb"<(?:\w+:)?f\b")),
               ("cell colour", "cell colours", re.compile(rb"patternType=\"solid\"")))


def _counted(counts: Iterable[tuple[int, str, str]]) -> str:
    said = [f"{n} {many if n > 1 else one}" for n, one, many in counts if n]
    return ", ".join(said[:-1]) + (" and " if len(said) > 1 else "") + said[-1] if said else ""


def lost(before: bytes, after: bytes) -> str:
    """What the document `before` holds more of than the one written in its place, in words ("1 chart and 2 pictures"); "" for
    nothing."""
    def held(data: bytes) -> list[int]:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            names = package.namelist()
            said = b"".join(package.read(name) for name in names if re.search(r"^xl/(?:worksheets/[^/]+|styles)\.xml$", name))
        return [sum(bool(pattern.search(name)) for name in names) for _, _, pattern in _HELD] + [
            len(pattern.findall(said)) for _, _, pattern in _SHEET_SAYS]
    try:
        return _counted((was - now, one, many) for was, now, (one, many, _) in zip(held(before), held(after), (*_HELD, *_SHEET_SAYS)))
    except zipfile.BadZipFile:
        return ""


def drawn(package: zipfile.ZipFile, part: str) -> str:
    """The charts and pictures a slide shows, which its words do not say."""
    kinds = [kind for kind, _, _ in related(package, part)]
    return _counted((kinds.count(kind), kind.replace("image", "picture"), kind.replace("image", "picture") + "s") for kind in ("chart", "image"))


def bulky(package: zipfile.ZipFile) -> bool:
    """Whether a package unpacks to more than a document a person made does, and is not to be read at all."""
    parts = package.infolist()
    return sum(one.file_size for one in parts) > UNPACKED_MOST or any(
        one.file_size > PART_MOST and one.filename.lower().endswith((".xml", ".rels")) and not _ROWS.match(one.filename) for one in parts)


def main_part(package: zipfile.ZipFile) -> str:
    """The part a package's document is in, by any name its program gave it; "" for a package without one."""
    return next((place for kind, _, place in related(package) if kind == "officeDocument"), "")


def patched(data: bytes, parts: dict[str, bytes], gone: Iterable[str] = ()) -> bytes:
    """The package with `parts` in the place of its own and without those `gone`, every other one byte for byte as it was."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            if info.filename not in gone:
                target.writestr(info.filename, parts[info.filename] if info.filename in parts else source.read(info))
    return out.getvalue()


def check(ext: str, data: bytes, name: str) -> None:
    """ValueError when `data` from disk is not a document of kind `ext` that the library can open: an old-format
    or password-protected file under the new name, a damaged package, or one that unpacks to far more than it is."""
    kind = NAMES[ext]
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError(f"{name} is protected with a password, or is an old-format file under a {ext} name, so it "
                         f"cannot be changed here. Ask them to save it as a {kind} without a password first.")
    damaged = ValueError(f"{name} is not a {kind} that can be opened: the file is damaged or of another kind.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            if bulky(package):
                raise ValueError(f"{name} unpacks to far more than its size, too large to read or change here.")
            if not {"_rels/.rels", "[Content_Types].xml"} <= set(package.namelist()) or package.testzip() is not None:
                raise damaged
            main = main_part(package)
            types = package.read("[Content_Types].xml").decode("utf-8", "replace")
            strict = b"http://purl.oclc.org/ooxml/" in package.read("_rels/.rels")
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, ElementTree.ParseError):
        raise damaged from None
    if not main or _TYPES[ext] not in types:
        raise damaged
    if strict and ext != ".xlsx":
        raise ValueError(f"{name} was saved as Strict Open XML, which is read here but not changed. Ask them to save it as an "
                         f"ordinary {ext} first.")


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
