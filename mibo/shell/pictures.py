"""The pictures among the files a turn gave (shell/made.py): how large each is, so that the reply keeps its room before
it is loaded (madepictures.js), and whether the page can draw it.

An SVG may come from a stranger. The page draws one only as an <img>, where a browser runs no script of it and fetches
nothing (SVG 2, "secure animated mode"); what is left is its size: a few lines whose <use> elements name one another draw
billions of shapes on the page's own thread. So it is read here first, by expat, and one that would draw more than MOST
shapes, or holds entities made of entities, is not drawn at all."""
from __future__ import annotations

import base64
import binascii
import io
import os
import re
from functools import lru_cache
from urllib.parse import unquote, unquote_to_bytes
from xml.parsers import expat

from mibo.store import media
from mibo.text import secretwords

SVG_TYPE = "image/svg+xml"
# What an SVG's answer allows it anywhere: its own styles and the pictures inside it, no script and no address.
SVG_POLICY = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"
RASTER = (".png", ".jpg", ".jpeg", ".jfif", ".webp", ".gif")
# The largest picture the page loads, in bytes and in pixels, and the largest SVG [own choice: a camera's or a screen
# recording's file is under the first, a picture of the second takes 400 MB unpacked].
MOST_BYTES = 32 * 1024 * 1024
MOST_PIXELS = 100_000_000
SVG_BYTES = 4 * 1024 * 1024
# The shapes an SVG may draw once every one it names again is counted again, and how deep they may stand in one another
# [own choice: Chromium draws the first in about a second; one that moves is drawn anew at every frame].
MOST = 50_000
MOVING = 10
DEEPEST = 256
# What a filter's step, a mask or a pattern, a very fine dash and a picture's pixels cost beside a plain shape [own
# choice, measured in Edge].
FILTER, LAYER, FINE, PIXELS = 50, 20, 500, 20_000
SVG = "http://www.w3.org/2000/svg"
# Elements whose href names what they move or lead to, never what they draw.
_POINTS = {"a", "animate", "animateMotion", "animateTransform", "set", "discard", "mpath"}
# Elements whose words are not drawn.
_QUIET = {"style", "script", "metadata", "title", "desc"}
_NAMED = re.compile(r"url\(\s*[\"']?\s*#([^\"')]+)", re.I)
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})\s?|(.))", re.S)
_FINE = re.compile(r"stroke-dasharray\s*:[^;]*?(?<![\d.])0*\.0\d")
_LENGTH = re.compile(r"\s*\+?(\d*\.?\d+(?:e[+-]?\d+)?)\s*(px|pt|pc|mm|cm|in|q|em|rem|ex)?\s*", re.I)
_UNIT = {"": 1, "px": 1, "pt": 4 / 3, "pc": 16, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96, "q": 96 / 101.6, "em": 16,
         "rem": 16, "ex": 8}
# A picture with no size of its own (CSS 2, replaced elements).
DEFAULT = (300.0, 150.0)
LONGEST = 1e6
TITLE_MAX = 200


class Unread(ValueError):
    """A picture that is damaged or no picture; its words say where, for the model."""


class TooLarge(ValueError):
    """A picture the page cannot draw without standing still."""


def _length(text: str | None) -> float:
    found = _LENGTH.fullmatch(text or "")
    return min(float(found[1]) * _UNIT[(found[2] or "").lower()], LONGEST) if found else 0.0


def _size(root: dict) -> tuple[float, float]:
    """The size a browser gives the picture: its width and height, the missing one by its viewBox."""
    w, h = _length(root.get("width")), _length(root.get("height"))
    try:
        box = [float(n) for n in re.split(r"[\s,]+", (root.get("viewBox") or "").strip())]
    except ValueError:
        box = []
    if len(box) == 4 and 0 < box[2] <= LONGEST and 0 < box[3] <= LONGEST:
        if not w and not h:
            return box[2], box[3]
        return w or h * box[2] / box[3], h or w * box[3] / box[2]
    return w or DEFAULT[0], h or DEFAULT[1]


def _bytes(address: str) -> bytes:
    head, _, body = address.partition(",")
    data = unquote_to_bytes(body)
    try:
        return base64.b64decode(data) if head.lower().endswith(";base64") else data
    except binascii.Error:
        return b""


class _Reader:
    """One SVG read element by element: what each costs, what it holds and what it names."""

    def __init__(self, data: bytes, inside: int) -> None:
        self.inside = inside
        self.root: dict | None = None
        self.title = ""
        self.moves = False
        self.costs: list[float] = []
        self.edges: list[list[tuple[int | str, int]]] = []
        self.points: dict[int, int] = {}
        self.ids: dict[str, int] = {}
        self.known_by: dict[str, list[int]] = {}
        self.style: list[str] = []
        self.open: list[tuple[int, str]] = []
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True
        parser.StartElementHandler, parser.EndElementHandler = self.start, self.end
        parser.CharacterDataHandler, parser.EntityDeclHandler = self.text, self.entity
        try:
            parser.Parse(data, True)
        except expat.ExpatError as error:
            raise Unread(str(error)) from None
        for selectors, words in _RULE.findall(re.sub(r"/\*.*?\*/", "", _plain("".join(self.style)), flags=re.S)):
            self.rule(selectors, words)

    def entity(self, name, parameter, value, *_) -> None:
        if value and ("&" in value or "%" in value):
            raise TooLarge("entities made of entities")

    def start(self, name: str, attrs: dict) -> None:
        space, _, tag = name.rpartition(" ")
        if self.root is None:
            if (space, tag) != (SVG, "svg"):
                raise Unread(f"its first element is <{tag}>, not <svg xmlns=\"{SVG}\">")
            self.root = attrs
        n = len(self.costs)
        if n > MOST or len(self.open) > DEEPEST:
            raise TooLarge("too many shapes")
        if self.open:
            self.edges[self.open[-1][0]].append((n, 1))
        self.open.append((n, tag))
        self.costs.append(1 + sum(map(len, attrs.values())) / 500 + (FILTER if tag.startswith("fe") else 0)
                          + (LAYER if tag in ("mask", "pattern") else 0))
        self.edges.append([])
        if tag == "feTurbulence":
            self.costs[n] *= 1 + min(_length(attrs.get("numOctaves")), 1000) / 4
        self.moves = self.moves or tag in ("animate", "animateMotion", "animateTransform", "set")
        # A marker is drawn at every point of its line.
        self.points[n] = len(re.findall(r"[a-zA-Z\s,]", attrs.get("d") or attrs.get("points") or "")) + 1
        for key, value in attrs.items():
            self.attribute(n, tag, key.rpartition(" ")[2], value)
        self.known_by.setdefault(tag, []).append(n)
        self.known_by.setdefault("*", []).append(n)

    def attribute(self, n: int, tag: str, key: str, value: str) -> None:
        # An address is read without the line breaks and tabs in it, wherever they stand (URL Standard).
        address = re.sub(r"[\t\r\n]", "", value[:200]).strip()
        if key == "id":
            self.ids.setdefault(value, n)
            self.known_by.setdefault("#" + value, []).append(n)
        elif key == "class":
            for one in value.split():
                self.known_by.setdefault("." + one, []).append(n)
        elif address.startswith("#"):
            if not (key == "href" and tag in _POINTS):
                self.edges[n] += [(re.sub(r"[\t\r\n]", "", one).strip()[1:], 1) for one in value.split(";")]
        elif address[:5].lower() == "data:":
            self.costs[n] += self.within(address.partition(",")[0].lower(), value)
        elif key == "style":
            self.said(n, _plain(value))
        elif "(" in value or key == "stroke-dasharray":
            self.said(n, f"{key}:{_plain(value)}")

    def said(self, n: int, words: str) -> None:
        """What the declarations `words` have element `n` draw."""
        if "data:image" in words.lower():
            raise TooLarge("a picture in its styles")
        for one in words.split(";"):
            times = self.points[n] if one.lstrip().startswith("marker") else 1
            self.edges[n] += [(named.strip(), times) for named in _NAMED.findall(one)]
        if _FINE.search(words):
            self.costs[n] += FINE
        if re.search(r"filter\s*:\s*[^;]*\w\(", words):
            self.costs[n] += FILTER

    def within(self, head: str, address: str) -> float:
        """What a picture held in this one costs."""
        data = _bytes(address)
        if "svg" in head:
            if self.inside:
                raise TooLarge("a picture in a picture in a picture")
            try:
                return _Reader(data, self.inside + 1).total()
            except Unread:
                raise TooLarge("a damaged picture in it") from None
        w, h = _pixels(io.BytesIO(data)) or (0, 0)
        return w * h / PIXELS

    def rule(self, selectors: str, words: str) -> None:
        """A style sheet's rule, counted for every element the last part of a selector could mean."""
        self.moves = self.moves or bool(re.search(r"animation|transition", words))
        if not re.search(r"url\(|filter|dasharray", words, re.I):
            return
        meant = {"*"} if "--" in words else set()
        for one in selectors.split(","):
            last = re.split(r"[\s>+~]+", one.strip())[-1]
            meant |= set(re.findall(r"[.#]?[\w-]+", re.sub(r"\[.*?\]|::?[\w-]+(\(.*?\))?", "", last))) or {"*"}
        for n in {n for name in meant for n in self.known_by.get(name, ())}:
            self.said(n, words)

    def text(self, words: str) -> None:
        if not self.open:
            return
        n, tag = self.open[-1]
        if tag not in _QUIET:
            self.costs[n] += len(words) / 10
        if tag == "style":
            self.style.append(words)
        elif tag == "title" and len(self.open) == 2:
            self.title += words

    def end(self, name: str) -> None:
        self.open.pop()

    def total(self) -> float:
        """The whole picture's cost, everything named counted again wherever it is named."""
        done: dict[int, float] = {}
        rounds = 0
        under = {0}
        walk = [(0, iter(self.edges[0]))]
        held = [self.costs[0]]
        times = [1]
        while walk:
            n, rest = walk[-1]
            step = next(rest, None)
            if step is None:
                walk.pop()
                under.discard(n)
                done[n] = cost = held.pop()
                if cost > MOST:
                    raise TooLarge("too many shapes")
                by = times.pop()
                if held:
                    held[-1] += cost * by
                continue
            to, by = step
            if isinstance(to, str):
                to = self.ids.get(to, self.ids.get(unquote(to)))
            if to is None:
                continue
            if to in under:
                rounds += 1
                continue
            if to in done:
                held[-1] += done[to] * by
                continue
            under.add(to)
            walk.append((to, iter(self.edges[to])))
            held.append(self.costs[to])
            times.append(by)
        # A browser stops where a shape would hold itself, once on each way there: at most this many.
        if done[0] ** min(rounds + 1, 9) > MOST:
            raise TooLarge("shapes drawn in one another")
        if self.moves and done[0] * MOVING > MOST:
            raise TooLarge("too many shapes that move")
        return done[0]


def _plain(style: str) -> str:
    """Style words with their escapes undone, so that no spelling hides what they name."""
    return _ESCAPE.sub(lambda m: chr(min(int(m[1], 16), 0x10FFFF)) if m[1] else m[2], style)


def _pixels(source) -> tuple[int, int] | None:
    """The width and height of a raster picture as it stands upright, by its head alone; None when it is none."""
    from PIL import Image  # noqa: PLC0415 heavy
    try:
        with Image.open(source, formats=("PNG", "JPEG", "GIF", "WEBP")) as opened:
            (w, h), turned = opened.size, opened.getexif().get(0x0112, 1) >= 5
    except Image.DecompressionBombError:
        raise TooLarge("too many pixels") from None
    except (OSError, SyntaxError, ValueError):
        return None
    if w * h > MOST_PIXELS:
        raise TooLarge("too many pixels")
    return (h, w) if turned else (w, h)


@lru_cache(maxsize=256)
def _measured(path: str, size: int, changed: int) -> dict:
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as f:
        head = f.read(16)
        if media.picture_kind(head):
            if size > MOST_BYTES:
                raise TooLarge(f"larger than {MOST_BYTES >> 20} MB")
            found = _pixels(path)
            if not found:
                raise Unread("damaged")
            return {"w": found[0], "h": found[1]}
        if ext != ".svg":
            raise Unread("no picture of its kind")
        if size > SVG_BYTES:
            raise TooLarge(f"larger than {SVG_BYTES >> 20} MB")
        read = _Reader(head + f.read(), 0)
    read.total()
    w, h = _size(read.root)
    title = secretwords.mask(" ".join(read.title.split())[:TITLE_MAX])[0]
    return {"w": round(w, 2), "h": round(h, 2), "svg": True, **({"title": title} if title else {})}


def measured(path: str) -> dict:
    """The picture's {"w", "h"}, for an SVG {"svg": True} and its own "title" too; Unread or TooLarge says why the page
    cannot draw it."""
    info = os.stat(path)
    return _measured(path, info.st_size, info.st_mtime_ns)


def named(name: str) -> bool:
    """Whether its name says it is a picture the page draws."""
    return os.path.splitext(name)[1].lower() in (*RASTER, ".svg")


def seen(path: str, name: str) -> dict:
    """What the reply is told of a file: {"picture": measured} for a picture, {"unseen": "broken" | "large"} for one
    named as a picture that the page cannot draw, {} for any other."""
    with open(path, "rb") as f:
        if not named(name) and not media.picture_kind(f.read(16)):
            return {}
    try:
        return {"picture": measured(path)}
    except Unread:
        return {"unseen": "broken"}
    except TooLarge:
        return {"unseen": "large"}


def drawn(path: str) -> tuple[bytes, str] | None:
    """A picture's bytes and media type for the page's <img>; None for a file it cannot draw."""
    try:
        svg = measured(path).get("svg")
    except (Unread, TooLarge):
        return None
    with open(path, "rb") as f:
        data = f.read(MOST_BYTES)
    return data, SVG_TYPE if svg else media.PICTURE_TYPES[media.picture_kind(data)]


def fault(path: str) -> str:
    """Why the page cannot draw the picture at `path`, for the model that made it; "" when it can."""
    try:
        measured(path)
    except (Unread, TooLarge) as error:
        return str(error)
    return ""
