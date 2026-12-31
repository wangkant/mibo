"""The places a chat works on (pages, windows, files, folders), each by an id (p1, p2, …) that open gives and look and act take.
A place stays while open, across the chat's turns, and the turn's context lists the open ones, so "this window"
finds its place without a word list."""
from __future__ import annotations

import threading
from dataclasses import dataclass

from mibo.text.channels import chat_key

# Places one chat keeps at most: the oldest goes first.
KEPT = 12


@dataclass
class Place:
    id: str
    kind: str    # page, window, file or folder
    title: str
    handle: object
    where: str = ""
    shown: bool = False
    # A page's tab in a window of the character's own, which holds the pages of the chat together: "" for a window's page in front.
    tab: str = ""

    def line(self) -> str:
        """One line for the turn's context: id, kind, title, program or folder, in the middle or out of sight."""
        where = f" · {self.where}" if self.where and self.where != self.title else ""
        seen = "in the middle, where they see it" if self.shown else "out of sight"
        return f"{self.id} · {self.kind} · {self.title[:80] or '(untitled)'}{where} · {seen}"


_places: dict[str, list[Place]] = {}
_lock = threading.Lock()


def add(conversation: str, kind: str, handle, title: str = "", where: str = "", shown: bool = False, tab: str = "") -> Place:
    """The chat's place for `handle` (and `tab`), made when it is new; a known one takes the newer title and whether it shows."""
    with _lock:
        mine = _places.setdefault(conversation, [])
        place = next((p for p in mine if p.kind == kind and p.handle == handle and p.tab == tab), None)
        if place is None:
            number = max((int(p.id[1:]) for p in mine), default=0) + 1
            place = Place(f"p{number}", kind, title, handle, where, shown, tab)
            mine.append(place)
            del mine[:-KEPT]
        else:
            place.title, place.where = title or place.title, where or place.where
        if shown:
            # One place is in the middle at a time.
            for other in mine:
                other.shown = other is place
        return place


def get(conversation: str, ident: str) -> Place | None:
    with _lock:
        return next((p for p in _places.get(conversation, []) if p.id == str(ident).strip()), None)


def all_of(conversation: str) -> list[Place]:
    with _lock:
        return list(_places.get(conversation, []))


def drop(conversation: str, ident: str) -> None:
    with _lock:
        _places[conversation] = [p for p in _places.get(conversation, []) if p.id != ident]


def listing(conversation: str) -> list[str]:
    places = all_of(conversation)
    return ["<open_places>\n" +"\n".join(p.line() for p in places) + "\n</open_places>"] if places else []


def turn_lines(said: str, chat: str, window: int) -> list[str]:
    """The open places of the chat whose key `chat` is (prompt.py passes the routing key, channels.chat_key)."""
    conversation = next((c for c in list(_places) if chat_key(c)[1] == chat), "")
    return listing(conversation) if conversation else []

