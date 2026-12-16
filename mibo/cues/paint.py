"""Each mark of the character's hands drawn once into a small picture with see-through pixels (GDI+, Windows).

`draw(sprite)` gives a `Bitmap` the size of the sprite: a top-down 32-bit DIB with premultiplied alpha, as
UpdateLayeredWindow takes one, in a memory DC of its own. The sprite's opacity is not drawn in: the layer gives it
as it shows the picture. `Bitmap.image()` is the same picture for Pillow (the off-screen pictures of
tools/hands_shots.py, and the tests).

The pointer's outline is the README top picture's (tools/readme_hero.py).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as w

from mibo.cues.plan import GLOW, LINE, OUTLINE_OUT, OUTLINE_PAD, POINTER, POINTER_TIP, Sprite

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
        ("GdipAddPathArc", [PTR, REAL, REAL, REAL, REAL, REAL, REAL]),
        ("GdipClosePathFigure", [PTR]),
        ("GdipFillPath", [PTR, PTR, PTR]),
        ("GdipDrawPath", [PTR, PTR, PTR]),
        ("GdipDrawEllipse", [PTR, PTR, REAL, REAL, REAL, REAL]),
        ("GdipFillRectangle", [PTR, PTR, REAL, REAL, REAL, REAL]),
        ("GdipCreateLineBrush", [ctypes.POINTER(PointF), ctypes.POINTER(PointF), ctypes.c_uint32, ctypes.c_uint32,
                                 ctypes.c_int, OUT]),
        ("GdipSetLinePresetBlend", [PTR, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(REAL), ctypes.c_int]),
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


def _rounded(x: float, y: float, wide: float, high: float, r: float) -> PTR:
    path = PTR()
    gdiplus.GdipCreatePath(0, ctypes.byref(path))
    d = min(2 * r, wide, high)
    for ax, ay, start in ((x, y, 180), (x + wide - d, y, 270), (x + wide - d, y + high - d, 0), (x, y + high - d, 90)):
        gdiplus.GdipAddPathArc(path, ax, ay, d, d, start, 90)
    gdiplus.GdipClosePathFigure(path)
    return path


def _gradient(x0: float, x1: float, stops: list[tuple[float, int]]) -> PTR:
    """A brush whose colour runs from left to right through `stops` (place from 0 to 1, colour)."""
    brush = PTR()
    gdiplus.GdipCreateLineBrush(ctypes.byref(PointF(x0, 0)), ctypes.byref(PointF(x1, 0)), stops[0][1], stops[-1][1],
                                1, ctypes.byref(brush))
    colors = (ctypes.c_uint32 * len(stops))(*(c for _, c in stops))
    places = (REAL * len(stops))(*(p for p, _ in stops))
    gdiplus.GdipSetLinePresetBlend(brush, colors, places, len(stops))
    return brush


def _pointer(b: Bitmap, s: float) -> None:
    k, tip = ARROW_SCALE * s, POINTER_TIP * s
    points = (PointF * len(ARROW))(*(PointF(tip + x * k, tip + y * k) for x, y in ARROW))
    path = PTR()
    gdiplus.GdipCreatePath(0, ctypes.byref(path))
    gdiplus.GdipAddPathPolygon(path, points, len(ARROW))
    # A soft shadow under it, as the picture's pointer has: three wider, fainter passes a little lower.
    gdiplus.GdipTranslateWorldTransform(b.g, 0, 1.5 * s, 0)
    for width, alpha in ((6.5, 0.035), (4.5, 0.05), (2.5, 0.07)):
        _stroke(b.g, path, argb((16, 24, 48), alpha), width * s)
    gdiplus.GdipTranslateWorldTransform(b.g, 0, -1.5 * s, 0)
    _stroke(b.g, path, argb((255, 255, 255)), 2.6 * s)
    _fill(b.g, path, argb(POINTER))
    gdiplus.GdipDeletePath(path)


def _ripple(b: Bitmap, r: float, width: float) -> None:
    pen = _pen(argb(LINE), width)
    gdiplus.GdipDrawEllipse(b.g, pen, b.wide / 2 - r, b.high / 2 - r, 2 * r, 2 * r)
    gdiplus.GdipDeletePen(pen)


def _outline(b: Bitmap, s: float, radius: float) -> None:
    pad = OUTLINE_PAD * s
    path = _rounded(pad, pad, b.wide - 2 * pad, b.high - 2 * pad, radius + OUTLINE_OUT * s)
    # A light halo, a faint wash over the control, then the line itself.
    _stroke(b.g, path, argb(LINE, 0.16), 5.0 * s)
    _fill(b.g, path, argb(LINE, 0.05))
    _stroke(b.g, path, argb(LINE, 0.85), 1.5 * s)
    gdiplus.GdipDeletePath(path)


def _ink(b: Bitmap, s: float) -> None:
    """A line along the bottom, fainter where it began, with a short caret standing at its end."""
    thick = 2.0 * s
    line = _gradient(-1, b.wide + 1, [(0.0, argb(LINE, 0.0)), (0.35, argb(LINE, 0.55)), (1.0, argb(LINE, 0.95))])
    gdiplus.GdipFillRectangle(b.g, line, 0, b.high - thick, b.wide, thick)
    gdiplus.GdipDeleteBrush(line)
    caret = _brush(argb(POINTER))
    gdiplus.GdipFillRectangle(b.g, caret, max(0.0, b.wide - thick), 0, thick, b.high)
    gdiplus.GdipDeleteBrush(caret)


def _band(b: Bitmap) -> None:
    """Light that gathers toward its leading edge, the README picture's scan."""
    brush = _gradient(-1, b.wide + 1, [(0.0, argb(LINE, 0.0)), (0.85, argb(LINE, 0.10)), (0.975, argb(GLOW, 0.28)),
                                       (1.0, argb(LINE, 0.0))])
    gdiplus.GdipFillRectangle(b.g, brush, 0, 0, b.wide, b.high)
    gdiplus.GdipDeleteBrush(brush)


def draw(sprite: Sprite) -> Bitmap:
    b = Bitmap(sprite.w, sprite.h)
    if sprite.kind == "pointer":
        _pointer(b, sprite.shape[0] / 100)
    elif sprite.kind == "ripple":
        _ripple(b, sprite.shape[0] / 4, sprite.shape[1] / 4)
    elif sprite.kind == "outline":
        _outline(b, sprite.shape[0] / 100, sprite.shape[1])
    elif sprite.kind == "ink":
        _ink(b, sprite.shape[0] / 100)
    else:
        _band(b)
    return b
