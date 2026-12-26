"""The pages of a PDF that hold pictures and no text (a scan, photographed pages), drawn as pictures for the model to read.

A page is drawn from the images it places, those inside its forms too, each where it lies and a stencil in its colour
(ISO 32000-1, 8.9.5 and 8.9.6.2), with pypdf and Pillow alone. A page with an image that cannot be decoded is left out, and
so is one drawn with paths around a small picture, so that a missing part is never taken for a blank one. What was added
over a scan with paths or as a note, such as a signature, is not on its picture (engine/messages.py says so)."""
from __future__ import annotations

import io
import math
import time
from collections.abc import Iterable

from PIL import Image, ImageOps

# A page's long edge in its picture: the longest most models take whole (shell/files.py PICTURE_EDGE).
LONG_EDGE = 1568
QUALITY = 80
# How long the pages of one file may take; those not drawn by then are left out [own choice: a scanned page takes a
# second or two].
DRAW_S = 60
BLACK = (0, 0, 0)
# The commands that draw a curve (8.5.2): words turned into outlines are made of them, a scan has none.
_CURVES = (b"c", b"v", b"y")


def _ink(operator: bytes, parts: list) -> tuple[int, ...] | None:
    """The fill colour a command sets (8.6.8) as RGB, None for any other command; black where its parts alone do not tell
    it (a pattern, a tint)."""
    if operator not in (b"g", b"rg", b"k", b"sc", b"scn"):
        return None
    parts = [float(part) for part in parts if isinstance(part, (int, float))]
    if operator == b"g":
        parts *= 3
    elif len(parts) == 4:
        parts = [(1 - part) * (1 - parts[3]) for part in parts[:3]]
    return tuple(round(255 * min(max(part, 0), 1)) for part in parts) if len(parts) == 3 else BLACK


class _Read:
    """What a page draws, read from its commands and those of the forms it places: `images` in order, each as (its name
    in page.images, whether it is a stencil, the matrix that places it, the fill colour), and whether it draws `curves`."""

    def __init__(self, page) -> None:
        from pypdf import Transformation  # noqa: PLC0415 heavy
        self.images: list[tuple] = []
        self.curves = False
        self._inline, self._placed = 0, Transformation
        # The page, then each form entered: its names, itself, the matrix of its space, its fill colours by saved state.
        self._within: list[tuple] = [([], page, Transformation(), [BLACK])]
        page.extract_text(visitor_operand_before=self._before, visitor_operand_after=self._after)

    def _before(self, operator, operands, matrix, _text_matrix) -> None:
        names, holder, space, inks = self._within[-1]
        if operator == b"q":
            inks.append(inks[-1])
        elif operator == b"Q" and len(inks) > 1:
            inks.pop()
        elif ink := _ink(operator, operands):
            inks[-1] = ink
        elif operator in _CURVES:
            self.curves = True
        elif operator == b"INLINE IMAGE":
            said = operands["settings"]
            # page.images numbers those of the page itself; one inside a form has no name there, and cannot be decoded.
            self._image(None if names else f"~{self._inline}~", said.get("/IM") or said.get("/ImageMask"), matrix)
            self._inline += not names
        elif operator == b"Do":
            names = [*names, str(operands[0])]
            try:
                held = holder["/Resources"]["/XObject"][names[-1]]
            except KeyError:
                held = {}
            if held.get("/Subtype") == "/Image":
                self._image(names, held.get("/ImageMask"), matrix)
            own = self._placed(tuple(float(n) for n in held["/Matrix"]) if "/Matrix" in held else (1, 0, 0, 1, 0, 0))
            self._within.append((names, held, own.transform(self._placed(matrix)).transform(space), [inks[-1]]))

    def _image(self, name, stencil, matrix) -> None:
        _, _, space, inks = self._within[-1]
        self.images.append((name, getattr(stencil, "value", False), self._placed(matrix).transform(space).ctm, inks[-1]))

    def _after(self, operator, *_) -> None:
        if operator == b"Do":
            self._within.pop()


def _lay(sheet: Image.Image, image: Image.Image, stencil: bool, matrix: tuple, ink: tuple, corner: tuple[float, float],
         k: float) -> None:
    """`image` onto `sheet` where `matrix` puts its unit square on the page, a `stencil` as `ink` where it is black;
    `corner` is the page's top left corner in points and `k` the sheet's pixels per point."""
    a, b, c, d, e, f = matrix
    if stencil or image.mode == "1":
        image = image.convert("L")
    elif "A" in image.getbands() or "transparency" in image.info:
        image = image.convert("RGBA")
    elif image.mode not in ("L", "RGB"):
        image = image.convert("RGB")
    # Whole steps first: the transform below reads four pixels for one, and a page scanned at 600 dpi has twelve.
    finer = int((image.width * image.height / max(abs(a * d - b * c), 1e-6)) ** 0.5 / k)
    if finer > 1:
        image = image.reduce(finer)
    cover = (ImageOps.invert(image) if stencil else image.getchannel("A") if image.mode == "RGBA"
             else Image.new("L", image.size, 255))
    image = Image.new("RGB", image.size, ink) if stencil else image.convert("RGB")
    w, h = image.size
    xx, xy, yx, yy = k * a / w, -k * c / h, -k * b / w, k * d / h
    left, top = k * (c + e - corner[0]), k * (corner[1] - f - d)
    # The part of the sheet it lies on, and the way back from there into the image.
    corners = [(left + xx * x + xy * y, top + yx * x + yy * y) for x in (0, w) for y in (0, h)]
    x0, y0 = (max(math.floor(min(side)), 0) for side in zip(*corners))
    x1, y1 = (min(math.ceil(max(side)), most) for side, most in zip(zip(*corners), sheet.size))
    if x0 >= x1 or y0 >= y1:
        return
    left, top = left - x0, top - y0
    det = xx * yy - xy * yx
    back = (yy / det, -xy / det, (xy * top - yy * left) / det, -yx / det, xx / det, (yx * left - xx * top) / det)
    drawn, mask = (one.transform((x1 - x0, y1 - y0), Image.Transform.AFFINE, back, Image.Resampling.BILINEAR)
                   for one in (image, cover))
    sheet.paste(drawn, (x0, y0), mask)


def _drawn(page, until: float) -> bytes | None:
    """The page as a JPEG; None for one that draws no image, or paths and only a small one. TimeoutError past `until`."""
    read, box = _Read(page), page.cropbox
    wide, high = float(box.width), float(box.height)
    covered = sum(abs(a * d - b * c) for _, _, (a, b, c, d, *_), _ in read.images) / (wide * high)
    if not read.images or (read.curves and covered < 0.5):
        return None
    k = LONG_EDGE / max(wide, high)
    sheet = Image.new("RGB", (round(wide * k), round(high * k)), "white")
    for name, stencil, matrix, ink in read.images:
        if time.monotonic() > until:
            raise TimeoutError
        _lay(sheet, page.images[name].image, stencil, matrix, ink, (float(box.left), float(box.top)), k)
    out = io.BytesIO()
    sheet.rotate(-page.rotation, expand=True).save(out, "JPEG", quality=QUALITY)
    return out.getvalue()


def pages(path: str, wanted: Iterable[int]) -> tuple[int, dict[int, bytes]]:
    """(how many pages the PDF has, {page number: its picture} of the `wanted` ones that can be drawn); (0, {}) for one
    that is damaged or protected with a password."""
    from pypdf import PdfReader  # noqa: PLC0415 heavy
    # On a damaged file, and on an image of a kind it does not decode, pypdf raises more than its own errors.
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            return 0, {}
        count = len(reader.pages)
    except Exception:
        return 0, {}
    drawn: dict[int, bytes] = {}
    until = time.monotonic() + DRAW_S
    for n in wanted:
        if n > count or time.monotonic() > until:
            break
        try:
            picture = _drawn(reader.pages[n - 1], until)
        except Exception:
            continue
        if picture:
            drawn[n] = picture
    return count, drawn
