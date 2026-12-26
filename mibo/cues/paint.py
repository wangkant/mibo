"""The marks of the character's hands drawn into small pictures with see-through pixels (GDI+, Windows): the pointer, the
pen's ink and the note beside it. Each is a top-down 32-bit premultiplied-alpha DIB, as UpdateLayeredWindow takes; the
opacity of the whole is left to the layer. `Bitmap.image()` is the same picture for Pillow."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import functools
import itertools
import math

from mibo.cues.pen import EDGE, RIM, Stroke, clamp, mix
from mibo.cues.plan import POINTER, POINTER_TIP, Sprite

gdi32 = ctypes.WinDLL("gdi32")
gdiplus = ctypes.WinDLL("gdiplus")

REAL, PTR = ctypes.c_float, ctypes.c_void_p
OUT = ctypes.POINTER(PTR)
PARGB = 0x000E200B  # PixelFormat32bppPARGB
# The arrow, tip at the origin, about 19 px high.
ARROW = ((0, 0), (0, 19.5), (5.2, 15), (8.6, 22.6), (11.8, 21.2), (8.5, 13.8), (15, 13.8))
ARROW_SCALE = 0.84


class PointF(ctypes.Structure):
    _fields_ = [("x", REAL), ("y", REAL)]


class RectF(ctypes.Structure):
    _fields_ = [("x", REAL), ("y", REAL), ("wide", REAL), ("high", REAL)]


class StartupInput(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("callback", PTR), ("no_thread", w.BOOL), ("no_codecs", w.BOOL)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", w.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long), ("biPlanes", w.WORD),
                ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", w.DWORD),
                ("biClrImportant", w.DWORD)]


for _name, _args in (
        ("GdiplusStartup", [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(StartupInput), PTR]),
        ("GdipCreateBitmapFromScan0", [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, PTR, OUT]),
        ("GdipGetImageGraphicsContext", [PTR, OUT]),
        ("GdipSetSmoothingMode", [PTR, ctypes.c_int]),
        ("GdipSetPixelOffsetMode", [PTR, ctypes.c_int]),
        ("GdipTranslateWorldTransform", [PTR, REAL, REAL, ctypes.c_int]),
        ("GdipCreateSolidFill", [ctypes.c_uint32, OUT]),
        ("GdipCreatePen1", [ctypes.c_uint32, REAL, ctypes.c_int, OUT]),
        ("GdipSetPenLineJoin", [PTR, ctypes.c_int]),
        ("GdipCreatePath", [ctypes.c_int, OUT]),
        ("GdipAddPathPolygon", [PTR, ctypes.POINTER(PointF), ctypes.c_int]),
        ("GdipAddPathLine2", [PTR, ctypes.c_void_p, ctypes.c_int]),
        ("GdipAddPathArc", [PTR, REAL, REAL, REAL, REAL, REAL, REAL]),
        ("GdipClosePathFigure", [PTR]),
        ("GdipSetClipRectI", [PTR, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]),
        ("GdipSetClipPath", [PTR, PTR, ctypes.c_int]),
        ("GdipResetClip", [PTR]),
        ("GdipGraphicsClear", [PTR, ctypes.c_uint32]),
        ("GdipRotateWorldTransform", [PTR, REAL, ctypes.c_int]),
        ("GdipResetWorldTransform", [PTR]),
        ("GdipSetPenStartCap", [PTR, ctypes.c_int]),
        ("GdipSetPenEndCap", [PTR, ctypes.c_int]),
        ("GdipDrawLines", [PTR, PTR, ctypes.POINTER(PointF), ctypes.c_int]),
        ("GdipSetTextRenderingHint", [PTR, ctypes.c_int]),
        ("GdipCreateFontFamilyFromName", [w.LPCWSTR, PTR, OUT]),
        ("GdipCreateFont", [PTR, REAL, ctypes.c_int, ctypes.c_int, OUT]),
        ("GdipStringFormatGetGenericTypographic", [OUT]),
        ("GdipCloneStringFormat", [PTR, OUT]),
        ("GdipSetStringFormatLineAlign", [PTR, ctypes.c_int]),
        ("GdipMeasureString", [PTR, w.LPCWSTR, ctypes.c_int, PTR, ctypes.POINTER(RectF), PTR, ctypes.POINTER(RectF),
                               ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]),
        ("GdipDrawString", [PTR, w.LPCWSTR, ctypes.c_int, PTR, ctypes.POINTER(RectF), PTR, PTR]),
        ("GdipFillPath", [PTR, PTR, PTR]),
        ("GdipDrawPath", [PTR, PTR, PTR]),
        ("GdipDeleteBrush", [PTR]), ("GdipDeletePen", [PTR]), ("GdipDeletePath", [PTR]),
        ("GdipDeleteGraphics", [PTR]), ("GdipDisposeImage", [PTR])):
    getattr(gdiplus, _name).argtypes = _args
gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateDIBSection.argtypes = [w.HDC, ctypes.POINTER(BITMAPINFOHEADER), ctypes.c_uint, OUT, w.HANDLE, w.DWORD]
gdi32.CreateDIBSection.restype = w.HBITMAP
gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
gdi32.DeleteDC.argtypes = [w.HDC]

_started = False


def _start() -> None:
    global _started
    if not _started:
        token = ctypes.c_size_t()
        gdiplus.GdiplusStartup(ctypes.byref(token), ctypes.byref(StartupInput(version=1)), None)
        _started = True


def argb(rgb: tuple[int, int, int], alpha: float = 1.0) -> int:
    return (round(alpha * 255) << 24) | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]


class Bitmap:
    """A see-through picture `wide` by `high` in a memory DC (`dc`), drawn on through `g`, GDI+'s graphics."""

    def __init__(self, wide: int, high: int):
        _start()
        self.wide, self.high = wide, high
        header = BITMAPINFOHEADER(biSize=ctypes.sizeof(BITMAPINFOHEADER), biWidth=wide, biHeight=-high, biPlanes=1,
                                  biBitCount=32)
        self.bits = PTR()
        self.dc = gdi32.CreateCompatibleDC(None)
        self.handle = gdi32.CreateDIBSection(self.dc, ctypes.byref(header), 0, ctypes.byref(self.bits), None, 0)
        self._old = gdi32.SelectObject(self.dc, self.handle)
        self._image, self.g = PTR(), PTR()
        gdiplus.GdipCreateBitmapFromScan0(wide, high, wide * 4, PARGB, self.bits, ctypes.byref(self._image))
        gdiplus.GdipGetImageGraphicsContext(self._image, ctypes.byref(self.g))
        gdiplus.GdipSetSmoothingMode(self.g, 4)    # anti-aliased
        gdiplus.GdipSetPixelOffsetMode(self.g, 4)  # a pixel's centre is at its half

    def close(self) -> None:
        gdiplus.GdipDeleteGraphics(self.g)
        gdiplus.GdipDisposeImage(self._image)
        gdi32.SelectObject(self.dc, self._old)
        gdi32.DeleteObject(self.handle)
        gdi32.DeleteDC(self.dc)

    def image(self):
        """The picture for Pillow, RGBA."""
        from PIL import Image  # noqa: PLC0415 heavy
        raw = ctypes.string_at(self.bits, self.wide * self.high * 4)
        return Image.frombuffer("RGBa", (self.wide, self.high), raw, "raw", "BGRa", 0, 1).convert("RGBA")


# --- the shapes

def _brush(color: int) -> PTR:
    brush = PTR()
    gdiplus.GdipCreateSolidFill(color, ctypes.byref(brush))
    return brush


def _pen(color: int, width: float) -> PTR:
    pen = PTR()
    gdiplus.GdipCreatePen1(color, width, 2, ctypes.byref(pen))
    gdiplus.GdipSetPenLineJoin(pen, 2)  # round
    return pen


def _stroke(g: PTR, path: PTR, color: int, width: float) -> None:
    pen = _pen(color, width)
    gdiplus.GdipDrawPath(g, pen, path)
    gdiplus.GdipDeletePen(pen)


def _fill(g: PTR, path: PTR, color: int) -> None:
    brush = _brush(color)
    gdiplus.GdipFillPath(g, brush, path)
    gdiplus.GdipDeleteBrush(brush)


def _path(*figures, winding: bool = True) -> PTR:
    """A closed figure for each of (points, count) or an open one's parts in a row."""
    path = PTR()
    gdiplus.GdipCreatePath(int(winding), ctypes.byref(path))
    for parts in figures:
        for points, count in parts:
            gdiplus.GdipAddPathLine2(path, points, count)
        gdiplus.GdipClosePathFigure(path)
    return path


def _pointer(g: PTR, s: float) -> None:
    """The pointer with its tip at the origin."""
    k = ARROW_SCALE * s
    points = (PointF * len(ARROW))(*(PointF(x * k, y * k) for x, y in ARROW))
    path = _path([(points, len(ARROW))])
    # A soft shadow under it, as the picture's pointer has: three wider, fainter passes a little lower.
    gdiplus.GdipTranslateWorldTransform(g, 0, 1.5 * s, 0)
    for width, alpha in ((6.5, 0.035), (4.5, 0.05), (2.5, 0.07)):
        _stroke(g, path, argb((16, 24, 48), alpha), width * s)
    gdiplus.GdipTranslateWorldTransform(g, 0, -1.5 * s, 0)
    _stroke(g, path, argb((255, 255, 255)), 2.6 * s)
    _fill(g, path, argb(POINTER))
    gdiplus.GdipDeletePath(path)


def draw(sprite: Sprite) -> Bitmap:
    b = Bitmap(sprite.side, sprite.side)
    gdiplus.GdipTranslateWorldTransform(b.g, POINTER_TIP * sprite.scale, POINTER_TIP * sprite.scale, 0)
    _pointer(b.g, sprite.scale)
    return b


# --- the pen's pointer, which leans about its tip

LEANING_BOX, LEANING_TIP = 44, 12


def leaning(b: Bitmap, scale: float, degrees: float) -> None:
    """The pointer hanging from its tip, on a bitmap of LEANING_BOX."""
    gdiplus.GdipGraphicsClear(b.g, 0)
    gdiplus.GdipTranslateWorldTransform(b.g, LEANING_TIP * scale, LEANING_TIP * scale, 0)
    gdiplus.GdipRotateWorldTransform(b.g, degrees, 0)
    _pointer(b.g, scale)
    gdiplus.GdipResetWorldTransform(b.g)


# --- the ink

ROUND = tuple((math.cos(-n * math.tau / 16), math.sin(-n * math.tau / 16)) for n in range(16))
# A turn between two steps of a pixel past which the outline alone would be cut off at the corner.
JOINT = 0.4
# The end being wiped is thin over so many points.
WIPED = 10


def _round(x: float, y: float, radius: float):
    return (PointF * 16)(*(PointF(x + c * radius, y + s * radius) for c, s in ROUND)), 16


class Outline:
    """A stroke's two sides in device px, `more` wider all round: any stretch of it is one figure of a path, with no point
    worked out anew. The stroke's points are at `scale` from `left`, `top`."""

    def __init__(self, one: Stroke, left: float, top: float, scale: float, more: float):
        self.at = [((x - left) * scale, (y - top) * scale) for x, y in one.points]
        self.half = [(width / 2 + more) * scale for width in one.widths]
        n = self.n = len(self.at)
        self.sideways, self.joints = [], []
        before = None
        for i in range(n):
            (ax, ay), (bx, by) = self.at[max(0, i - 1)], self.at[min(n - 1, i + 1)]
            d = math.hypot(bx - ax, by - ay) or 1
            self.sideways.append((-(by - ay) / d, (bx - ax) / d))
            way = math.atan2(by - ay, bx - ax)
            if before is not None and abs(math.remainder(way - before, math.tau)) > JOINT:
                self.joints.append((i, _round(*self.at[i], self.half[i])))
            before = way
        self.near = (PointF * n)(*self._side(range(n), 1))
        self.far = (PointF * n)(*self._side(range(n - 1, -1, -1), -1))

    def _side(self, which, side: int, thin=lambda i: 1.0) -> list[PointF]:
        out = []
        for i in which:
            (x, y), (nx, ny), half = self.at[i], self.sideways[i], self.half[i] * side * thin(i)
            out.append(PointF(x + nx * half, y + ny * half))
        return out

    def figures(self, a: int, b: int, wiped: bool) -> list:
        """The figures of the points `a` up to `b`, thin at its beginning where it is being wiped."""
        if b - a < 1:
            return []
        out = [[_round(*self.at[b - 1], self.half[b - 1])], *([joint] for i, joint in self.joints if a + WIPED * wiped < i < b - 1)]
        if wiped:
            until = min(b, a + WIPED + 1)

            def thin(i: int) -> float:
                return 0.35 + 0.065 * (i - a)
            near, far = self._side(range(a, until), 1, thin), self._side(range(until - 1, a - 1, -1), -1, thin)
            count = until - a
            out.append([((PointF * count)(*near), count), ((PointF * count)(*far), count)])
            a = until - 1
        else:
            out.append([_round(*self.at[a], self.half[a])])
        if b - a > 1:
            size, count = ctypes.sizeof(PointF), b - a
            out.append([(ctypes.byref(self.near, a * size), count), (ctypes.byref(self.far, (self.n - b) * size), count)])
        return out


class Ink:
    """One mark's strokes on a bitmap as large as they need, drawn on as the pen goes. `box` is the bitmap on the pen's
    paper, px at 100 %."""

    def __init__(self, strokes: list[Stroke], color: tuple[int, int, int], scale: float):
        self.strokes, self.color, self.scale = strokes, argb(color), scale
        reach = max(max(one.widths) for one in strokes) / 2 + RIM + 2
        xs, ys = zip(*(p for one in strokes for p in one.points))
        self.left, self.top = min(xs) - reach, min(ys) - reach
        self.bitmap = Bitmap(math.ceil((max(xs) + reach - self.left) * scale), math.ceil((max(ys) + reach - self.top) * scale))
        self.lines = [[Outline(one, self.left, self.top, scale, more) for one in strokes] for more in (RIM, 0)]
        self.shown = [(0, 0)] * len(strokes)
        self.reach = round(reach * scale) + 1

    def paint(self, stretches: list[tuple[int, int]]) -> tuple[int, int, int, int] | None:
        """Each stroke drawn from its first to its last point given: the part of the bitmap that is new, None for none."""
        new = [(line.at[max(0, min(a, was_a) - 1 - WIPED):max(a, was_a) + WIPED + 2] if a != was_a else [])
               + (line.at[max(0, min(b, was_b) - 2):max(b, was_b)] if b != was_b else [])
               for line, (a, b), (was_a, was_b) in zip(self.lines[1], stretches, self.shown)]
        points = [p for part in new for p in part]
        self.shown = list(stretches)
        if not points:
            return None
        xs, ys = zip(*points)
        left, top = max(0, int(min(xs)) - self.reach), max(0, int(min(ys)) - self.reach)
        right, bottom = min(self.bitmap.wide, int(max(xs)) + self.reach), min(self.bitmap.high, int(max(ys)) + self.reach)
        g = self.bitmap.g
        gdiplus.GdipSetClipRectI(g, left, top, right - left, bottom - top, 0)
        gdiplus.GdipGraphicsClear(g, 0)
        # Every edge first, so that none lies over the ink of a stroke before it.
        for lines, color in zip(self.lines, (argb(EDGE), self.color)):
            figures = [figure for line, (a, b) in zip(lines, stretches) for figure in line.figures(a, b, a > 0)]
            path = _path(*figures)
            _fill(g, path, color)
            gdiplus.GdipDeletePath(path)
        gdiplus.GdipResetClip(g)
        return left, top, right, bottom

    def close(self) -> None:
        self.bitmap.close()


# --- the note, which unfolds out of the pointer

# The pill's own (pill.css --pill-ground), solid as its bubble is: words that shone through would stand between the note's.
GROUND = (30, 32, 38)
HIGH, LINE, INSET, TEXT = 34, 20, 14, 14
# At most so wide are its words, px at 100 %; longer ones stand on a second line.
WORDS_WIDE = 300
# Room round it for its shadow.
ROOM = 7
# The interface's own faces, by the writing the words are in.
FACES = (("\u3040", "\u30ff", "Yu Gothic UI"), ("\uac00", "\ud7af", "Malgun Gothic"), ("\u4e00", "\u9fff", "Microsoft YaHei UI"))
CHECK = ((11, 17.6), (15.2, 21.8), (23.2, 12.6))


@functools.cache
def _face(name: str, size: float) -> PTR:
    family, font = PTR(), PTR()
    if gdiplus.GdipCreateFontFamilyFromName(name, None, ctypes.byref(family)):
        gdiplus.GdipCreateFontFamilyFromName("Segoe UI", None, ctypes.byref(family))
    gdiplus.GdipCreateFont(family, size, 0, 2, ctypes.byref(font))
    return font


@functools.cache
def _middle() -> PTR:
    """Text laid out by its true widths, in the middle of the height it is given."""
    given, own = PTR(), PTR()
    gdiplus.GdipStringFormatGetGenericTypographic(ctypes.byref(given))
    gdiplus.GdipCloneStringFormat(given, ctypes.byref(own))
    gdiplus.GdipSetStringFormatLineAlign(own, 1)
    return own


def _font(text: str, scale: float) -> PTR:
    return _face(next((face for a, b, face in FACES if any(a <= c <= b for c in text)), "Segoe UI"), TEXT * scale)


@functools.lru_cache(maxsize=32)
def measured(text: str, scale: float) -> tuple[float, float]:
    """The note's full width and height for its words, px at 100 %."""
    b = Bitmap(1, 1)
    room, found, lines = RectF(0, 0, WORDS_WIDE * scale, 9999), RectF(), ctypes.c_int()
    gdiplus.GdipSetTextRenderingHint(b.g, 4)
    gdiplus.GdipMeasureString(b.g, text, len(text), _font(text, scale), ctypes.byref(room), _middle(), ctypes.byref(found), None,
                              ctypes.byref(lines))
    b.close()
    return math.ceil(found.wide / scale) + 2 * INSET, HIGH + LINE * (max(1, lines.value) - 1)


def _pill(x: float, y: float, wide: float, high: float, radius: float) -> PTR:
    path, d = PTR(), 2 * radius
    gdiplus.GdipCreatePath(0, ctypes.byref(path))
    for ax, ay, start in ((x + wide - d, y, 270), (x + wide - d, y + high - d, 0), (x, y + high - d, 90), (x, y, 180)):
        gdiplus.GdipAddPathArc(path, ax, ay, d, d, start, 90)
    gdiplus.GdipClosePathFigure(path)
    return path


def note(b: Bitmap, text: str, scale: float, wide: float, high: float, words: float, slid: float, checked: float) -> None:
    """The note as it is at one moment, on a bitmap with ROOM round its full size: `wide` and `high` of it are open, its words
    `words` opaque and `slid` px off their place, and so much of the tick is drawn."""
    s, middle = scale, b.high / 2
    gdiplus.GdipGraphicsClear(b.g, 0)
    x, y, wide, high = ROOM * s, middle - high * s / 2, wide * s, high * s
    radius = min(high, HIGH * s) / 2
    for grown, alpha in ((4, 0.018), (2.6, 0.03), (1.2, 0.045)):
        shade = _pill(x - grown * s, y + (1 - grown) * s, wide + 2 * grown * s, high + 2 * grown * s, radius + grown * s)
        _fill(b.g, shade, argb((0, 0, 0), alpha))
        gdiplus.GdipDeletePath(shade)
    body = _pill(x, y, wide, high, radius)
    _fill(b.g, body, argb(GROUND))
    edge = _pill(x + s / 2, y + s / 2, wide - s, high - s, radius - s / 2)
    _stroke(b.g, edge, argb((255, 255, 255), 0.13), s)
    if words > 0:
        gdiplus.GdipSetClipPath(b.g, body, 0)
        full = measured(text, s)
        room = RectF(round(x + (INSET + slid) * s), 0, full[0] * s, b.high)
        brush = _brush(argb((255, 255, 255), words))
        gdiplus.GdipSetTextRenderingHint(b.g, 3)
        gdiplus.GdipDrawString(b.g, text, len(text), _font(text, s), ctypes.byref(room), _middle(), brush)
        gdiplus.GdipDeleteBrush(brush)
        gdiplus.GdipResetClip(b.g)
    if checked > 0:
        _check(b.g, x, middle - HIGH * s / 2, s, checked)
    gdiplus.GdipDeletePath(edge)
    gdiplus.GdipDeletePath(body)


def _check(g: PTR, x: float, y: float, s: float, part: float) -> None:
    first, second = (math.dist(a, b) for a, b in itertools.pairwise(CHECK))
    far = part * (first + second)
    points = [CHECK[0], *([CHECK[1]] if far > first else [])]
    a, b, u = (CHECK[1], CHECK[2], (far - first) / second) if far > first else (CHECK[0], CHECK[1], far / first)
    points.append((mix(a[0], b[0], clamp(u, 0, 1)), mix(a[1], b[1], clamp(u, 0, 1))))
    pen = _pen(argb((255, 255, 255)), 2.4 * s)
    gdiplus.GdipSetPenStartCap(pen, 2)
    gdiplus.GdipSetPenEndCap(pen, 2)
    gdiplus.GdipDrawLines(g, pen, (PointF * len(points))(*(PointF(x + px * s, y + py * s) for px, py in points)), len(points))
    gdiplus.GdipDeletePen(pen)
