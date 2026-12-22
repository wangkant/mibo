"""One spelling of a path or a file name for each file, whatever the way it is written, and what a file's own record
says before it is opened."""
from __future__ import annotations

import os
import sys
import unicodedata

# macOS keeps the person's files on a volume of its own, joined to the system's by firmlinks: /Users is also
# /System/Volumes/Data/Users (the pairs are in /usr/share/firmlinks), and realpath keeps either.
_DATA_VOLUME = "/system/volumes/data"
# Windows marks a cloud file kept online only with FILE_ATTRIBUTE_OFFLINE (0x1000) or
# FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS (0x400000): opening one makes OneDrive download it
# (learn.microsoft.com, "File Attribute Constants"). macOS marks it with SF_DATALESS, "the file is a dataless object
# (macOS 10.15+)", a name Python's stat module has only from 3.13.
_ONLINE_ONLY = 0x401000
_DATALESS = 0x40000000


def one_name(text: str) -> str:
    """Text as a name or a search compares it: any case, and the composed and the decomposed form of a letter as one
    (macOS and what is copied from it often write a name decomposed)."""
    return text.lower() if text.isascii() else composed(text).lower()


def composed(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def one_path(path: str) -> str:
    """An absolute path as two of them are compared. On macOS as its file system finds a name: by any case, a letter
    and its folded form as one ("ß" and "ss", "ſ" and "s"), composed or not."""
    path = os.path.normcase(path)
    if sys.platform != "darwin":
        return path
    path = unicodedata.normalize("NFC", unicodedata.normalize("NFD", path).casefold())
    rest = path[len(_DATA_VOLUME):]
    return (rest or "/") if path.startswith(_DATA_VOLUME) and rest[:1] in ("", "/") else path


def on_disk(path: str, same=one_path) -> str:
    """The path as the disk spells it, each name found by `same`; `path` itself when it is there or nothing matches."""
    if os.path.lexists(path):
        return path
    parent, name = os.path.split(path)
    if not name or parent == path:
        return path
    folder = on_disk(parent, same)
    try:
        with os.scandir(folder) as entries:
            return next((entry.path for entry in entries if same(entry.name) == same(name)), os.path.join(folder, name))
    except OSError:
        return path


def online_only(info: os.stat_result) -> bool:
    """Whether a file is a cloud placeholder whose contents are not on this computer: opening it downloads it."""
    return bool(getattr(info, "st_file_attributes", 0) & _ONLINE_ONLY or getattr(info, "st_flags", 0) & _DATALESS)
