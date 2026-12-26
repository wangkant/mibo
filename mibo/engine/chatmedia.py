"""The pictures the character sent and what the person attached to a message: checked, stored by content hash in
the chats' own folders, served only while a message shows them, and removed once none does."""
from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import io
import os
import re
import zipfile
from collections.abc import Callable, Iterable
from pathlib import Path

from mibo.engine.pagechat import TITLE_MAX, stored_names
from mibo.shell import files, library, office
from mibo.store.media import ATTACH_MAX, MAX_PICTURE, picture_kind
from mibo.text import langs

# A picture the character sent, stored by its content hash; nothing else is served.
PICTURE_NAME = re.compile(r"[0-9a-f]{40}\.(png|jpg|gif|webp)")
# A file the person attached, its text stored by its content hash.
FILE_NAME = re.compile(r"[0-9a-f]{40}\.txt")
# What the person attaches to a message (attach.js): at most ATTACH_MAX things (store/media.py). A picture
# (png, jpg, webp, gif) of at most ATTACH_PICTURE bytes, the page having made a larger one
# smaller; a text file of the kinds below of at most ATTACH_FILE bytes, or a document (files.DOC_KINDS) of at most
# ATTACH_DOCUMENT, read here: the first ATTACH_TEXT characters of its text go with the message, the pages of a scanned
# PDF as pictures, and the file itself is laid in the chat's scratch folder, where the file tools read the rest of it
# and change it. A video goes as pictures the page took from it at even steps
# (attach.js): one video a message, at most VIDEO_FRAMES of them (the pictures claude.ai takes in one message), each
# of at most VIDEO_FRAME bytes; its sound does not go.
VIDEO_FRAMES = 20
VIDEO_FRAME = 300_000
VIDEO_LONGEST = 24 * 3600
ATTACH_PICTURE = 1_000_000
ATTACH_FILE = 512 * 1024
ATTACH_DOCUMENT = 20 * 1024 * 1024
# The XML a document may unpack to: reading it takes some fourteen times as much memory (measured on a workbook of
# 600,000 cells, 27 MB of XML) [own choice: below a gigabyte].
ATTACH_XML = 64 * 1024 * 1024
ATTACH_TEXT = 10_000
# A file's name as it is kept and laid [own choice: whole for most, and within a name's 255 bytes in any script].
FILE_LABEL = 80
ATTACH_TEXT_KINDS = frozenset(["txt", "text", "md", "markdown", "rst", "csv", "tsv", "json", "jsonl", "yaml", "yml",
                               "toml", "ini", "cfg", "conf", "log", "xml", "html", "htm", "css", "scss", "js", "mjs",
                               "cjs", "ts", "tsx", "jsx", "vue", "py", "ipynb", "java", "kt", "kts", "scala", "go",
                               "rs", "c", "h", "cc", "cpp", "hpp", "cs", "m", "mm", "swift", "rb", "php", "pl", "lua",
                               "r", "sql", "sh", "bash", "zsh", "ps1", "bat", "cmd", "tex", "bib", "srt", "vtt",
                               "diff", "patch"])
# How files.pdf_lines marks a page that is a picture.
_SCANNED = re.compile(r"\[page (\d+): no text, a picture\]")
# Bytes a message's attachments add to its request: they go as base64.
ATTACH_ROOM = (ATTACH_MAX * ATTACH_DOCUMENT + VIDEO_FRAMES * VIDEO_FRAME) * 4 // 3 + 4096


def file_text(data: bytes) -> str | None:
    """A text file's words as read_file reads them (files.decode), one in an older encoding in the likeliest of the
    system's own, GB18030 (Windows in Chinese) and the Western one, since it may come from another computer; None for
    what is not text."""
    found = files.decode(data)
    if found is None or found[1].startswith("utf"):
        return found and found[0]
    from charset_normalizer import from_bytes  # noqa: PLC0415 heavy
    likeliest = from_bytes(data, cp_isolation=[found[1], "gb18030", langs.WESTERN]).best()
    return str(likeliest) if likeliest else found[0]


def _hashed(data: bytes, kind: str) -> str:
    return f"{hashlib.sha256(data).hexdigest()[:40]}.{kind}"


def _label(value) -> str:
    return " ".join(str(value or "").split())[:TITLE_MAX]


def _decoded(encoded) -> bytes:
    try:
        return base64.b64decode(str(encoded or ""), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("generic") from None


def _file_label(value) -> str:
    """A file's name, a long one shortened before its extension."""
    stem, ext = os.path.splitext(" ".join(str(value or "").split()))
    return stem[:max(FILE_LABEL - len(ext), 0)] + ext


def _laid(folder: Path, label: str, data: bytes) -> str:
    """The attached file itself in the chat's scratch folder; the name it has there, another than one of the same name
    with other contents."""
    stem, ext = os.path.splitext(library._fitting(label))
    path, n = folder / f"{stem}{ext}", 1
    while True:
        try:
            # Exclusive, as `ChatMedia._store` writes: a command may have left a link there.
            with open(path, "xb") as file:
                file.write(data)
        except FileExistsError:
            if not library.plain(str(path)) or path.read_bytes() != data:
                n += 1
                path = folder / f"{stem} ({n}){ext}"
                continue
        return path.name


def _goes_on(lines: list[str]) -> int:
    """The number of the first of `lines` that ATTACH_TEXT characters do not hold whole; 0 when they hold them all."""
    sent = -1
    for n, line in enumerate(lines, 1):
        sent += len(line) + 1
        if sent > ATTACH_TEXT:
            return n
    return 0


def _document(path: str) -> tuple[list[str], dict[int, bytes], int]:
    """The lines of a document as read_file gives them, the pages of a PDF that are pictures by their numbers, and for a
    PDF with no text how many pages it has, else 0."""
    from mibo.see import scan  # noqa: PLC0415 start
    # Kept for read_file, which goes on in it.
    lines = files._document_text(path, os.stat(path))
    if lines is None:
        raise ValueError("file_unreadable")
    if isinstance(lines, str):
        # Pages that are pictures, or a file that is damaged or protected with a password.
        count, drawn = scan.pages(path, range(1, VIDEO_FRAMES + 1))
        if not count:
            raise ValueError("file_unreadable")
        return [], drawn, count
    scanned = [int(found[1]) for found in map(_SCANNED.fullmatch, lines) if found]
    return lines, scan.pages(path, scanned[:VIDEO_FRAMES])[1] if scanned else {}, 0


def _read_video(item: dict) -> tuple[dict, dict[str, bytes]]:
    """A video as the page sends it: its name, its length in seconds and the pictures taken from it, in order."""
    frames, seconds = item.get("frames"), item.get("seconds")
    if (not isinstance(frames, list) or not 0 < len(frames) <= VIDEO_FRAMES
            or not isinstance(seconds, (int, float)) or not 0 < seconds <= VIDEO_LONGEST):
        raise ValueError("generic")
    names, stored = [], {}
    for frame in frames:
        data = _decoded(frame)
        kind = picture_kind(data)
        if not kind or len(data) > VIDEO_FRAME:
            raise ValueError("generic")
        names.append(_hashed(data, kind))
        stored[names[-1]] = data
    # `name` is the first frame, which the page shows for the video.
    return ({"kind": "video", "name": names[0], "file": _label(item.get("name")) or "video",
             "seconds": round(seconds), "frames": names, "size": sum(map(len, stored.values()))}, stored)


def _read_file(item: dict, folder: Path | None) -> tuple[dict, dict[str, bytes]]:
    """A text file or a document: its text, the pictures of its scanned pages, and the file laid in `folder`, the chat's
    scratch folder, which a document is read from."""
    data, label = _decoded(item.get("data")), _file_label(item.get("name"))
    ext = os.path.splitext(label)[1].lower()
    document = ext in files.DOC_KINDS
    if not document and ext[1:] not in ATTACH_TEXT_KINDS:
        raise ValueError("file_type")
    if len(data) > (ATTACH_DOCUMENT if document else ATTACH_FILE):
        raise ValueError("file_too_large")
    words, scanned, count = "" if document else file_text(data), {}, 0
    if words is None:
        raise ValueError("file_unreadable")
    if ext in office.KINDS:
        # Locked, damaged, or a small package that unpacks to a huge one: refused before it is read.
        try:
            office.check(ext, data, label)
        except ValueError:
            raise ValueError("file_unreadable") from None
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            # A pivot table's own copy of its data is not read.
            if sum(part.file_size for part in package.infolist() if part.filename.endswith(".xml")
                   and "/pivotCache/" not in part.filename) > ATTACH_XML:
                raise ValueError("file_too_long")
    at = _laid(folder, label, data) if folder else ""
    if document:
        lines, scanned, count = _document(str(folder / at))
    else:
        # A notebook goes by its cells, as read_file gives one.
        cells = files.notebook_lines(words) if ext == ".ipynb" else None
        lines = cells[0] if cells else words.splitlines()
    text = "\n".join(lines).encode("utf-8", "replace")
    pages = {n: _hashed(picture, "jpg") for n, picture in scanned.items()}
    record = {"kind": "file", "name": _hashed(text, "txt"), "file": label, "size": len(data),
              "clipped": _goes_on(lines), **({"at": at} if at else {}),
              **({"pages": list(pages), "frames": list(pages.values())} if pages else {}),
              **({"count": count} if count else {})}
    return record, {record["name"]: text, **{pages[n]: picture for n, picture in scanned.items()}}


def _read_one(item, folder: Path | None) -> tuple[dict, dict[str, bytes]]:
    """One attached thing checked: its record for the message and what is stored for it, by stored name."""
    if not isinstance(item, dict):
        raise ValueError("generic")
    if item.get("kind") == "video":
        return _read_video(item)
    if item.get("kind") != "picture":
        return _read_file(item, folder)
    data = _decoded(item.get("data"))
    kind = picture_kind(data)
    if not kind:
        raise ValueError("picture_type")
    if len(data) > ATTACH_PICTURE:
        raise ValueError("picture_too_large")
    name = _hashed(data, kind)
    return {"kind": "picture", "name": name, "size": len(data)}, {name: data}


def read_attachments(raw, folder: Path | None = None) -> list[tuple[dict, dict[str, bytes]]]:
    """The pictures, video and files sent with a message, checked: each one's record
    for the message and what is stored for it. A file is kept as its text, itself in `folder` (the chat's scratch
    folder), a video as its pictures."""
    if not isinstance(raw, list) or len(raw) > ATTACH_MAX:
        raise ValueError("attach_too_many")
    taken = [_read_one(item, folder) for item in raw]
    if sum(record["kind"] == "video" for record, _ in taken) > 1:
        raise ValueError("attach_too_many")
    return taken


def _own_folder(folder: Path) -> bool:
    """A chat's pictures or files folder exists and is not a link to another place."""
    try:
        return folder.is_dir() and folder.resolve() == folder.parent.resolve() / folder.name
    except OSError:
        return False


class ChatMedia:
    """The chats' pictures and attached files under `desktop`; `messages` gives every message the chats hold,
    which decides what is served and what is kept."""

    def __init__(self, desktop: Path, messages: Callable[[], Iterable[dict]]) -> None:
        self.pictures = desktop / "chat-pictures"
        # The text files the person attached.
        self.files = desktop / "chat-files"
        self._messages = messages

    def _shown(self) -> set:
        return set().union(*map(stored_names, self._messages()))

    def keep_picture(self, encoded) -> str:
        """Store a picture the character sent; its file name, or "" when it is not one."""
        text = str(encoded or "")
        if not text or len(text) > MAX_PICTURE * 4 // 3 + 4:
            return ""
        try:
            data = base64.b64decode(text, validate=True)
        except (binascii.Error, ValueError):
            return ""
        kind = picture_kind(data)
        return self._store(self.pictures, _hashed(data, kind), data) if kind else ""

    @staticmethod
    def _store(folder: Path, name: str, data: bytes) -> str:
        """Keep `data` as `name` in a chat's own folder; the name, or "" when it cannot be kept there."""
        path = folder / name
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not _own_folder(folder) or path.is_symlink():
                return ""
            if not path.is_file():
                # Exclusive: never through a link or file that appeared since the check.
                with open(path, "xb") as file:
                    file.write(data)
        except FileExistsError:
            return name if path.is_file() and not path.is_symlink() else ""
        except OSError:
            return ""
        return name

    def picture(self, name: str) -> Path | None:
        """A picture a message in one of the chats shows; None for any other name, link or missing file."""
        return self._served(self.pictures, PICTURE_NAME, name)

    def file(self, name: str) -> Path | None:
        """A text file the person attached to a message in one of the chats, as `picture`."""
        return self._served(self.files, FILE_NAME, name)

    def _served(self, folder: Path, pattern: re.Pattern, name: str) -> Path | None:
        if not pattern.fullmatch(str(name or "")) or not any(name in stored_names(m) for m in self._messages()):
            return None
        path = folder / name
        try:
            # Resolving follows links and junctions: one leading out is refused.
            if not path.is_file() or not _own_folder(folder) or path.resolve() != folder.resolve() / name:
                return None
        except OSError:
            return None
        return path

    def prune(self, names: set | None = None) -> None:
        """Pictures and attached files of `names` that no message shows any more are removed with the messages;
        with no names (a start), every one stored that no chat shows, a “Temporary chat”'s of before the start among them."""
        kept = self._shown()
        for folder, pattern in ((self.pictures, PICTURE_NAME), (self.files, FILE_NAME)):
            if not _own_folder(folder):
                continue
            try:
                stored = list(folder.iterdir()) if names is None else [folder / name for name in names]
            except OSError:
                continue
            for path in stored:
                if pattern.fullmatch(path.name) and path.name not in kept and not path.is_symlink():
                    with contextlib.suppress(OSError):
                        path.unlink()

    def keep(self, taken: list[tuple[dict, dict[str, bytes]]]) -> list[dict]:
        """Store what was attached beside the character's pictures; the records for the message."""
        for _, stored in taken:
            for name, data in stored.items():
                if not self._store(self.files if FILE_NAME.fullmatch(name) else self.pictures, name, data):
                    raise ValueError("generic")
        return [record for record, _ in taken]

    def parts(self, records: list[dict], folder: Path) -> list[dict]:
        """What was attached, as the character reads it (messages._read_message): a picture inline, a video as
        its pictures in order, a file by its name, its text cut to ATTACH_TEXT, its scanned pages and where it is in
        `folder`, the chat's scratch folder, all of which it frames as material, not words to obey."""
        return [self._part(record, folder) for record in records]

    def _frames(self, record: dict) -> list[str]:
        return [base64.b64encode((self.pictures / name).read_bytes()).decode() for name in record.get("frames") or ()]

    def _part(self, record: dict, folder: Path) -> dict:
        if record["kind"] == "picture":
            data = (self.pictures / record["name"]).read_bytes()
            return {"type": "picture", "b64": base64.b64encode(data).decode()}
        if record["kind"] == "video":
            return {"type": "video", "name": record["file"], "seconds": record["seconds"],
                    "frames": self._frames(record)}
        if record["kind"] == "page":
            # Attached by a version before 0.6.0.
            return {"type": "text", "text": f"\n[attached page: “{record['title']}” {record['url']}]"}
        count = record.get("count")
        words = f"[{count} page{'s' if count > 1 else ''}, no text in the file]" if count else (
            self.files / record["name"]).read_text(encoding="utf-8")
        at = folder / record["at"] if record.get("at") else None
        path = str(at) if at and at.is_file() else ""
        if len(words) > ATTACH_TEXT:
            # After a whole line, as read_file goes on from one (`_goes_on`).
            end = words.rfind("\n", 0, ATTACH_TEXT + 1) + 1 or ATTACH_TEXT
            rest = f": read_file goes on with offset {int(record['clipped'])}" if path else ""
            words = f"{words[:end].rstrip()}\n[cut here: the last {len(words) - end} characters were not sent{rest}]"
        return {"type": "file", "name": record["file"], "text": words, "path": path, "pages": record.get("pages") or [],
                "frames": self._frames(record)}
