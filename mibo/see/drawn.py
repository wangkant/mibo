"""Whether a control shows what it is called. A page names its buttons as it likes to whoever reads its accessibility
tree: one drawn "Pay $279.00" can be called "Next page". Before a press the cut-out of the control, taken from the
window's own picture, is held against its name: drawn anew in the computer's own fonts, and read by the system's text
recognition. Both work on this computer; only what neither can read is the model's to read (`words`)."""
from __future__ import annotations

import functools
import itertools
import os
import re
import sys
import unicodedata
from typing import NamedTuple

from mibo.text import money

# What a comparison finds: the words drawn are the name; they are a part of it; they say something else; no words are
# drawn, a sign alone; or something is drawn that nothing here can read.
SAME, PART, OTHER, SIGN, UNREAD = "same", "part", "other", "sign", "unread"
# Another control of the page lies over it (desk/pageacts.py); the words are that one's. Or it lies outside the part of the page in
# view, where nothing of it is drawn.
COVERED, OUT = "covered", "out"
# Letters recognition takes for one another, and what a name may be written with beside them.
ALIKE = str.maketrans({"0": "o", "1": "l", "5": "s", "i": "l", "|": "l", "\u0131": "l"})
CENTS = re.compile(r"\d[.,]\d\d(?!\d)")
# Scripts whose letters fill a square each: their words are told by drawing them anew.
SQUARE = re.compile(r"[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff]")
# [own choice, measured on 3,312 buttons] How alike a cut-out and the name drawn anew are to be one, and how alike each
# stretch of them; no two different names of a square script came past 0.47.
ALIKE_WHOLE, ALIKE_EACH = 0.58, 0.3
# The fonts a name is drawn anew in, by their files: the ones sites and systems use most, then the wide-reaching ones.
FONTS = ("segoeui.ttf", "msyh.ttc", "msyhbd.ttc", "simsun.ttc", "msjh.ttc", "YuGothM.ttc", "meiryo.ttc", "malgun.ttf",
         "malgunbd.ttf", "arial.ttf", "arialbd.ttf", "segoeuib.ttf")
# The heights in pixels a cut-out is brought to before it is read, and how often it is set side by side: recognition
# passes over a word of one or two letters that stands alone.
TRIES = ((36, 1), (36, 3), (28, 3), (48, 3))
# Letters from which on words are compared one by one.
LONG = 40
# What a cut-out shows round its control, in pixels, so that a border or a letter at the very edge is told from it.
RIM = 3
# A sign alone is about as wide as it is high, and no higher than this.
SIGN_WIDE, SIGN_HIGH, LOWEST = 1.5, 72, 6
# A citation's number in brackets, whose brackets recognition reads as "1", "l" or "|" on a superscript ("[4]" as "[41", run 53084012876).
CITED = re.compile(r"\[\s*(\d+)\s*\]")
OPENS_READ, CLOSES_READ = "[(|lI1", "])|lI1"


class Drawn(NamedTuple):
    found: str
    words: str = ""


def compare(image, name: str) -> Drawn:
    """What the cut-out `image` of a control shows, held against its `name`."""
    if name and not _letters(name):
        # A count or a sign for a name: what is drawn is read whatever it is.
        name = unicodedata.normalize("NFKC", name)
    drawn = ink(image)
    if drawn is None:
        # With no name there is nothing it could belie.
        return Drawn(UNREAD if name else SIGN)
    square = bool(SQUARE.search(name))
    if name and square and (alike(drawn, name) or _by_words(drawn, name)):
        return Drawn(SAME, name)
    best = Drawn(UNREAD)
    if not name:
        words = max(_read(drawn, image, name), key=len, default="")
        return Drawn(PART, words) if _letters(words) else Drawn(SIGN, words)
    for words in _read(drawn, image, name):
        found = agree(name, words)
        if found == SAME:
            return Drawn(SAME, words)
        if found == PART or (words and best.found == UNREAD):
            best = Drawn(found, words)
    if best.found == PART:
        return best
    if name and not square and not (_letters(best.words) and readable(name)) and alike(drawn, name, 0.85):
        # Only where nothing was read: "Pay now" and "Buy now" look alike as shapes.
        return Drawn(SAME, name)
    if not best.words or not _letters(best.words):
        # A minus or three dots are lower than any letter is.
        if drawn.height < LOWEST or not _letters(name) or (drawn.height <= SIGN_HIGH and drawn.width <= SIGN_WIDE * drawn.height):
            return Drawn(SIGN, best.words)
        return Drawn(UNREAD, best.words)
    if _glyph(drawn, best.words, name):
        # A toolbar's letter for its name, as "B" for Bold, or one letter read off an icon, as "o" off a round arrow: a sign, the
        # reviewer's to read (TinyMCE and jQuery UI, runs 53081827899 and 53081825186).
        return Drawn(SIGN, best.words)
    # A script no recogniser here knows comes out as noise: nothing is said of it.
    return best if readable(name) else Drawn(UNREAD, best.words)


def _glyph(drawn, words: str, name: str) -> bool:
    """Whether a drawing as small as a sign reads as one letter, or as the first two letters or initials of its name."""
    said = _fold(words)
    if costs(words) or not (drawn.height <= SIGN_HIGH and drawn.width <= SIGN_WIDE * drawn.height) or not said.isalpha():
        return False
    initials = "".join(word[0] for word in map(_fold, name.split()) if word)
    return len(said) == 1 or (len(said) == 2 and said in (_fold(name)[:2], initials[:2]))


def agree(name: str, words: str) -> str:
    """How recognised `words` stand to a `name`: SAME, PART (all of them are in it), OTHER; UNREAD for none."""
    whole, said = _fold(name), _fold(words)
    if not said:
        return UNREAD
    if costs(words) and not costs(name):
        return OTHER
    if _cited(name, words):
        return SAME
    if len(said) > LONG:
        # A card of many lines, read in another order than its name says them.
        parts = [_fold(part) for part in words.split() if len(_fold(part)) > 2]
        held = sum(edits(part, whole) <= _slack(part) for part in parts)
        return SAME if parts and held >= 0.6 * len(parts) else OTHER
    apart = abs(len(said) - len(whole))
    # A letter more or less makes another word of a short one ("send", "spend"), and two of any ("follow", "unfollow").
    if apart <= (len(whole) > 5) and distance(said, whole) <= _slack(whole):
        return SAME
    if len(said) >= len(whole):
        return OTHER
    # A part of a name is its beginning, cut short, or whole words of it: "subscribe" is none of "unsubscribe".
    start = distance(said, whole[:len(said)]) <= _slack(said)
    # A day in a calendar shows its number alone, whatever its name writes round that ("January 15th", "2027\u5e741\u670815\u65e5").
    held = {_fold(word) for word in re.findall(r"\w+|\d+", name) + re.findall(r"\d+", name)}
    shown = [_fold(word) for word in re.findall(r"\w+", words)]
    return PART if (start and (len(said) > 3 or SQUARE.search(words))) or said in held or all(word in held for word in shown) else OTHER


def _cited(name: str, words: str) -> bool:
    """Whether words read off a citation's number in brackets are that number, whatever its brackets were read as."""
    cited = CITED.fullmatch(name.strip())
    if cited is None:
        return False
    read = words.strip()
    read = read[1:] if read[:1] in OPENS_READ else read
    return (read[:-1] if read[-1:] in CLOSES_READ else read) == cited[1]


def words_in(image, name: str) -> str:
    """The words recognised in a part of a picture, by the reader of the letters `name` is written in."""
    engines = _engines()
    if not engines:
        return ""
    wanted = SCRIPTS.get(_script(name), ("en",))
    tag = min(engines, key=lambda one: not _speaks(one, wanted))
    return recognise(_enlarged(image, 2), tag)


def holds(words: str, name: str) -> bool:
    """Whether recognised `words` say `name` among others."""
    whole, said = _fold(words), _fold(name)
    return bool(said) and edits(said, whole) <= _slack(said)


def misread(name: str, words: str) -> bool:
    """Whether recognised words may be a name of a square script with some of its letters taken for others: as many letters, half of them
    the same."""
    whole, said = _fold(name), _fold(words)
    return bool(SQUARE.search(name)) and len(said) == len(whole) and not costs(words) and 2 * distance(said, whole) <= len(whole)


def edits(part: str, whole: str) -> int:
    """The least letters to change for `part` to be some stretch of `whole`."""
    row = [0] * (len(whole) + 1)
    for n, letter in enumerate(part, 1):
        last, row = row, [n]
        for m, other in enumerate(whole, 1):
            row.append(min(last[m] + 1, row[m - 1] + 1, last[m - 1] + (letter != other)))
    return min(row)


def distance(one: str, other: str) -> int:
    """The letters to change for one text to be the other."""
    row = list(range(len(other) + 1))
    for n, letter in enumerate(one, 1):
        last, row = row, [n]
        for m, there in enumerate(other, 1):
            row.append(min(last[m] + 1, row[m - 1] + 1, last[m - 1] + (letter != there)))
    return row[-1]


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", text or "").casefold())
    return "".join(c for c in plain if c.isalnum()).translate(ALIKE)


def _slack(text: str) -> int:
    n = len(text)
    if SQUARE.search(text):
        return 0 if n <= 2 else 1 if n <= 5 else n // 4
    return 0 if n <= 2 else 1 if n <= 5 else n // 4


def _letters(text: str) -> bool:
    return any(c.isalnum() for c in text)


# ---------------------------------------------------------------- the ink

def ink(image):
    """What stands on the control's own ground, black on white and cut to it, without its border and rounded corners;
    None when nothing does."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps  # noqa: PLC0415 heavy
    image = image.convert("RGB")
    wide, high = image.size
    if wide < 3 * RIM or high < 3 * RIM:
        return None
    middle = (wide // 8, high // 6, wide - wide // 8, high - high // 6)
    few = image.crop(middle).quantize(8)
    most = max(few.getcolors())[1]
    ground = tuple(few.getpalette()[most * 3:most * 3 + 3])
    apart = ImageChops.difference(image, Image.new("RGB", image.size, ground)).split()
    apart = ImageChops.lighter(ImageChops.lighter(*apart[:2]), apart[2])
    top = apart.crop(middle).getextrema()[1]
    if top < 28:
        return None
    far = apart.point(lambda v: 255 if v > top * 0.3 else 0)
    rim = [(x, y) for x in range(wide) for y in (0, high - 1)] + [(x, y) for x in (0, wide - 1) for y in range(high)]
    for at in rim:
        if far.getpixel(at) == 255:
            ImageDraw.floodfill(far, at, 128)
    apart = apart.point(lambda v: min(255, v * 255 // top))
    apart.paste(0, mask=far.point(lambda v: 255 if v == 128 else 0).filter(ImageFilter.MaxFilter(3)))
    _unringed(apart)
    # A border line that the ground inside and outside hides from the rim: a row or a column near the edge inked almost whole.
    inked = apart.point(lambda v: 255 if v > 90 else 0)
    rows = inked.crop((RIM, 0, wide - RIM, high)).resize((1, high), Image.BOX).tobytes()
    columns = inked.crop((0, RIM, wide, high - RIM)).resize((wide, 1), Image.BOX).tobytes()
    lines = [y for y in range(high) if rows[y] > 178 and not high // 4 <= y < high - high // 4]
    posts = [x for x in range(wide) if columns[x] > 178 and not wide // 4 <= x < wide - wide // 4]
    for y in lines:
        apart.paste(0, (0, y, wide, y + 1))
    for x in posts:
        apart.paste(0, (x, 0, x + 1, high))
    # Where they meet they are rounded: the pixels left of the corner.
    round_ = high // 5
    for y, x in itertools.product(lines, posts):
        apart.paste(0, (max(0, x - round_), max(0, y - round_), min(wide, x + round_ + 1), min(high, y + round_ + 1)))
    box = apart.point(lambda v: 255 if v > 90 else 0).getbbox()
    return ImageOps.invert(apart.crop(box)) if box else None


def _unringed(apart) -> None:
    """The outline of a control taken off its picture: one line that goes round nearly all of it, however rounded."""
    wide, high = apart.size
    values = apart.tobytes()
    inked = {n for n, value in enumerate(values) if value > 60}
    for starts in ((high // 2 * wide + x for x in range(wide // 3)), (y * wide + wide // 2 for y in range(high // 3))):
        first = next((n for n in starts if n in inked), None)
        if first is None:
            continue
        ring, todo = {first}, [first]
        while todo:
            at = todo.pop()
            near = {at + down * wide + aside for down in (-1, 0, 1) for aside in (-1, 0, 1)} & inked - ring
            ring |= near
            todo += near
        across, along = {n % wide for n in ring}, {n // wide for n in ring}
        if max(across) - min(across) > 0.75 * wide and max(along) - min(along) > 0.6 * high:
            inked -= ring
            for n in ring:
                y, x = divmod(n, wide)
                apart.paste(0, (max(0, x - 1), max(0, y - 1), min(wide, x + 2), min(high, y + 2)))


def _stretches(drawn) -> list:
    """The drawing whole and, where a wide gap parts it, each side of that: an icon stands beside its word."""
    from PIL import Image, ImageOps  # noqa: PLC0415 heavy
    out = [drawn]
    columns = ImageOps.invert(drawn).resize((drawn.width, 1), Image.BOX).tobytes()
    gaps, run = [], 0
    for x, value in enumerate(columns):
        if value < 4:
            run += 1
            continue
        if run >= max(3, drawn.height // 5):
            gaps.append((run, x - run, x))
        run = 0
    for _run, start, end in sorted(gaps, reverse=True)[:1]:
        for part in (drawn.crop((end, 0, drawn.width, drawn.height)), drawn.crop((0, 0, start, drawn.height))):
            box = ImageOps.invert(part).point(lambda v: 255 if v > 70 else 0).getbbox()
            if box:
                out.append(part.crop(box))
    return out


# ---------------------------------------------------------------- the name drawn anew

def alike(drawn, name: str, least: float = ALIKE_WHOLE) -> bool:
    """Whether the drawing is `name` as one of the computer's fonts writes it."""
    for part in _stretches(drawn):
        for text in dict.fromkeys((name, name.upper())):
            for font in FONTS:
                again = _written(text, font)
                if again is not None and 0.72 < (part.width / part.height) / (again.width / again.height) < 1.4 and (
                        _likeness(part, again, least)):
                    return True
    return False


def _by_words(drawn, name: str) -> bool:
    """A name of several words told word by word, each between the drawing's widest gaps: letters of two scripts in one line
    come from two fonts."""
    from PIL import Image, ImageOps  # noqa: PLC0415 heavy
    words = name.split()
    if not 1 < len(words) < 6:
        return False
    columns = ImageOps.invert(drawn).resize((drawn.width, 1), Image.BOX).tobytes()
    gaps, start = [], None
    for x, value in enumerate(columns):
        if value < 4 and start is None:
            start = x
        elif value >= 4 and start is not None:
            gaps.append((x - start, start, x))
            start = None
    if len(gaps) < len(words) - 1:
        return False
    cuts = sorted(sorted(gaps, reverse=True)[:len(words) - 1], key=lambda gap: gap[1])
    edges = [0, *(x for _wide, first, last in cuts for x in (first, last)), drawn.width]
    for word, left, right in zip(words, edges[::2], edges[1::2]):
        part = drawn.crop((left, 0, right, drawn.height))
        box = ImageOps.invert(part).point(lambda v: 255 if v > 70 else 0).getbbox()
        if box is None or not (alike(part.crop(box), word) or any(agree(word, read) == SAME for read in _read(part.crop(box), part, word))):
            return False
    return True


def costs(words: str) -> bool:
    """Whether words hold a sum of money; a sign alone is none, as which letters of another script are misread."""
    return bool(money.SUM.search(words) or CENTS.search(words))


def sum_in(image) -> str:
    """The words read off a cut-out where they hold a sum of money, else ""."""
    words = words_in(image, "")
    return words if costs(words) else ""


@functools.lru_cache(256)
def _written(text: str, font: str):
    from PIL import Image, ImageDraw, ImageOps  # noqa: PLC0415 heavy
    face = _face(font)
    if face is None or len(text) > 60:
        return None
    missing = bytes(face.getmask("\uffff"))
    if any(not c.isspace() and bytes(face.getmask(c)) == missing for c in set(text)):
        return None
    left, top, right, bottom = face.getbbox(text)
    if right <= left or bottom <= top:
        return None
    page = Image.new("L", (int(right - left) + 4, int(bottom - top) + 4), 255)
    ImageDraw.Draw(page).text((2 - left, 2 - top), text, font=face, fill=0)
    box = ImageOps.invert(page).getbbox()
    return page.crop(box) if box else None


@functools.lru_cache(None)
def _face(name: str):
    from PIL import ImageFont  # noqa: PLC0415 heavy
    try:
        return ImageFont.truetype(os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "Fonts", name), 64)
    except OSError:
        return None


def _likeness(one, other, least: float) -> bool:
    """Both brought to one size and laid over each other: alike as a whole and in every stretch about a letter wide."""
    from PIL import Image, ImageFilter  # noqa: PLC0415 heavy
    high = 24
    wide = max(4, min(400, round(high * one.width / one.height)))
    a, b = (im.resize((wide, high), Image.BOX if im.height > high else Image.BICUBIC).filter(ImageFilter.GaussianBlur(1))
            for im in (one, other))
    if _correlated(a, b) < least:
        return False
    n = max(1, round(wide / high))
    cuts = [round(wide * k / n) for k in range(n + 1)]
    return all(_correlated(a.crop((x, 0, y, high)), b.crop((x, 0, y, high))) >= ALIKE_EACH for x, y in itertools.pairwise(cuts))


def _correlated(a, b) -> float:
    one, other = a.tobytes(), b.tobytes()
    n = len(one)
    mean_a, mean_b = sum(one) / n, sum(other) / n
    both = sum(x * y for x, y in zip(one, other)) / n - mean_a * mean_b
    spread = (sum(x * x for x in one) / n - mean_a ** 2) * (sum(y * y for y in other) / n - mean_b ** 2)
    return both / (spread ** 0.5 + 1e-9)


# ---------------------------------------------------------------- the system's text recognition

# Unicode's names of scripts, as the start of a letter's name says them, with the languages whose recognition reads
# them; anything else is read as Latin letters are.
SCRIPTS = {"CJK": ("zh-Hans", "zh-Hant", "ja"), "HIRAGANA": ("ja",), "KATAKANA": ("ja",), "HANGUL": ("ko",),
           "CYRILLIC": ("ru", "uk", "bg", "sr-Cyrl"), "GREEK": ("el",), "ARABIC": ("ar",), "HEBREW": ("he",), "THAI": ("th",)}


def _script(text: str) -> str:
    named = [unicodedata.name(c, "").split(" ")[0] for c in text if c.isalpha()]
    for script in ("HIRAGANA", "KATAKANA", *SCRIPTS):
        if script in named:
            return script
    return ""


def readable(name: str) -> bool:
    """Whether a recogniser on this computer reads the letters `name` is written in."""
    script = _script(name)
    return bool(_engines()) and (not script or any(_speaks(tag, SCRIPTS[script]) for tag in _engines()))


def _speaks(tag: str, wanted: tuple[str, ...]) -> bool:
    return any(tag.lower() == one.lower() or tag.lower().startswith(one.lower().split("-")[0] + "-") for one in wanted)


def _read(drawn, image, name: str):
    """The words recognised in a drawing, then in the cut-out as it is (a ground of many colours leaves no clean drawing),
    one try after another until the caller has enough."""
    engines = _engines()
    if not engines:
        return
    wanted = SCRIPTS.get(_script(name), ("en",))
    order = sorted(engines, key=lambda tag: not _speaks(tag, wanted))[:2]
    for n, (high, times) in enumerate(TRIES):
        page = _laid(drawn, high, times)
        for tag in order if not n else order[:1]:
            words = recognise(page, tag)
            yield _once(words, times)
    for scale in (2, 3):
        yield recognise(_enlarged(image, scale), order[0])


def _enlarged(image, scale: int):
    from PIL import Image, ImageOps  # noqa: PLC0415 heavy
    gray = ImageOps.autocontrast(ImageOps.grayscale(image))
    gray = gray.resize((min(4000, gray.width * scale), min(2000, gray.height * scale)), Image.LANCZOS)
    page = Image.new("L", (gray.width + 60, max(gray.height + 20, 60)), gray.getpixel((gray.width // 2, 2)))
    page.paste(gray, (30, (page.height - gray.height) // 2))
    return page


def _laid(drawn, high: int, times: int):
    """The drawing at `high` pixels, `times` over side by side on white with room round it."""
    from PIL import Image  # noqa: PLC0415 heavy
    scale = high / drawn.height
    one = drawn.resize((max(1, min(4000, round(drawn.width * scale))), high), Image.LANCZOS)
    gap = round(high * 1.2)
    page = Image.new("L", (times * (one.width + gap) + gap, max(high * 2, 60)), 255)
    for n in range(times):
        page.paste(one, (gap + n * (one.width + gap), (page.height - high) // 2))
    return page


def _once(words: str, times: int) -> str:
    """One of the `times` readings of a word set side by side: the one most like the others."""
    parts, close = words.split(), "".join(words.split())
    if times == 1 or not parts:
        return words
    if len(close) % times == 0 and close == close[:len(close) // times] * times:
        return close[:len(close) // times]
    n = max(1, round(len(parts) / times))
    groups = [" ".join(parts[k:k + n]) for k in range(0, len(parts), n)]
    return max(groups, key=lambda one: sum(edits(_fold(one), _fold(other)) <= _slack(_fold(one)) for other in groups))


class _Windows:
    """Windows' own recogniser (Windows.Media.Ocr), over the .NET the app reads other programs with."""

    def __init__(self):
        import clr  # noqa: PLC0415 platform
        clr.AddReference("System.Runtime.WindowsRuntime")
        import System  # noqa: PLC0415 platform
        from System.Runtime.InteropServices.WindowsRuntime import (  # noqa: PLC0415 platform
            WindowsRuntimeBufferExtensions,
        )
        self.System, self.buffers = System, WindowsRuntimeBufferExtensions
        self.engine, self.result = self._type("Windows.Media.Ocr.OcrEngine"), self._type("Windows.Media.Ocr.OcrResult")
        self.language = self._type("Windows.Globalization.Language")
        bitmap, form = self._type("Windows.Graphics.Imaging.SoftwareBitmap"), self._type("Windows.Graphics.Imaging.BitmapPixelFormat")
        self.gray = System.Enum.Parse(form, "Gray8")
        self.make = next(m for m in bitmap.GetMethods() if m.Name == "CreateCopyFromBuffer" and m.GetParameters().Length == 4)
        waits = System.Type.GetType("System.WindowsRuntimeSystemExtensions, System.Runtime.WindowsRuntime, Version=4.0.0.0, "
                                    "Culture=neutral, PublicKeyToken=b77a5c561934e089")
        self.wait = next(m for m in waits.GetMethods() if m.Name == "AsTask" and m.GetParameters().Length == 1 and m.GetParameters()[
            0].ParameterType.Name == "IAsyncOperation`1").MakeGenericMethod(System.Array[System.Type]([self.result]))

    def _type(self, name: str):
        return self.System.Type.GetType(f"{name}, Windows.Foundation, ContentType=WindowsRuntime")

    def _given(self, *args):
        return self.System.Array[self.System.Object](list(args))

    def reader(self, tag: str):
        """The recogniser of a language, None where this computer has none."""
        language = self.System.Activator.CreateInstance(self.language, self._given(tag))
        if not self.engine.GetMethod("IsLanguageSupported").Invoke(None, self._given(language)):
            return None
        return self.engine.GetMethod("TryCreateFromLanguage").Invoke(None, self._given(language))

    def read(self, reader, page) -> str:
        data = self.buffers.AsBuffer(self.System.Array[self.System.Byte](page.tobytes()))
        picture = self.make.Invoke(None, self._given(data, self.gray, self.System.Int32(page.width), self.System.Int32(page.height)))
        under_way = self.engine.GetMethod("RecognizeAsync").Invoke(reader, self._given(picture))
        return str(self.result.GetProperty("Text").GetValue(self.wait.Invoke(None, self._given(under_way)).Result))


@functools.lru_cache(None)
def _windows() -> _Windows | None:
    if sys.platform != "win32":
        return None
    try:
        return _Windows()
    except Exception:
        # A Windows without the feature: what is drawn is the model's to read.
        return None


@functools.lru_cache(None)
def _engines() -> dict:
    """{language: its recogniser} for the languages this computer reads, asked by name."""
    system = _windows()
    if system is None:
        return {}
    tags = dict.fromkeys(("en-US", *(tag for tags in SCRIPTS.values() for tag in tags)))
    found = {tag: system.reader(tag) for tag in tags}
    found = {tag: reader for tag, reader in found.items() if reader is not None}
    if "en-US" not in found and not found:
        found = {tag: r for tag in ("de-DE", "fr-FR", "es-ES", "pt-BR", "it-IT", "pl-PL", "en-GB") if (r := system.reader(tag))}
    return found


def recognise(page, tag: str) -> str:
    return _windows().read(_engines()[tag], page)
