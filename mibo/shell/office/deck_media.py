"""The pictures and charts a deck holds, made ready to be placed: a picture checked, turned upright and resampled
for the size it is shown at; a chart's embedded workbook made the same bytes every time."""
from __future__ import annotations

import io
import re
import zipfile

from PIL import Image, ImageOps, UnidentifiedImageError

# The kinds of picture a deck takes (a GIF's first frame).
KINDS = ("PNG", "JPEG", "WEBP", "GIF", "BMP")
# A picture is kept at this many pixels to the inch of the size it is shown at: PowerPoint's own "Web (150 ppi)"
# compression choice, which keeps a deck small and is sharp on a projector.
PPI = 150
# The largest picture file read [own choice: a phone's photo is under 15 MB].
FILE_MOST = 50 * 1024 * 1024
JPEG_QUALITY = 85  # [own choice]


def problem(data: bytes) -> str:
    """Why `data` cannot be placed in a deck, or "" when it can."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in KINDS:
                return f"it is a {image.format} picture; a deck takes PNG, JPEG, WebP, GIF or BMP"
            if image.width * image.height > Image.MAX_IMAGE_PIXELS:
                return f"it is {image.width} by {image.height} pixels, more than a picture is opened at"
            image.load()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return "it is not a picture that can be opened, or it is damaged"
    return ""


def size(data: bytes) -> tuple[int, int]:
    """Width and height in pixels, upright as it is shown."""
    with Image.open(io.BytesIO(data)) as image:
        # Orientations 5 to 8 turn it a quarter.
        turned = image.getexif().get(0x0112, 1) in (5, 6, 7, 8)
        return (image.height, image.width) if turned else image.size


def placed(data: bytes, width_in: float, height_in: float, fill: bool) -> tuple[bytes, tuple]:
    """The picture as it is stored for a box `width_in` by `height_in`: turned upright, its metadata (a phone's
    location among it) left out, and at no more than PPI over the part shown. With `fill` it fills the box and the
    crop (left, top, right, bottom, as shares of it) keeps its centre in the box's shape; otherwise all of it shows.
    A picture with transparency, or one that was not a photo, is kept as PNG; a photo as JPEG."""
    with Image.open(io.BytesIO(data)) as source:
        kind = source.format
        source.seek(0)
        image = ImageOps.exif_transpose(source)
    w, h = image.size
    crop = (0.0, 0.0, 0.0, 0.0)
    if fill and w / h > width_in / height_in:
        side = (1 - h * width_in / height_in / w) / 2
        crop = (side, 0.0, side, 0.0)
    elif fill:
        side = (1 - w * height_in / width_in / h) / 2
        crop = (0.0, side, 0.0, side)
    shown = w * (1 - crop[0] - crop[2])
    if shown > width_in * PPI:
        scale = width_in * PPI / shown
        image = image.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS)
    clear = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
    out = io.BytesIO()
    if kind in ("JPEG", "WEBP") and not clear:
        image.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY)
    else:
        if image.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            image = image.convert("RGBA" if clear else "RGB")
        image.save(out, "PNG")
    return out.getvalue(), crop


# The dates XlsxWriter writes into a workbook's properties, which are the moment it was made.
_DATES = re.compile(rb"(<dcterms:(?:created|modified)\b[^>]*>)[^<]*")


def fixed_workbook(data: bytes) -> bytes:
    """A chart's embedded workbook with its made and changed dates set to the time XlsxWriter gives each of its
    parts (Excel's own, 1980-01-01), so the same chart is the same bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            part = source.read(info)
            if info.filename == "docProps/core.xml":
                part = _DATES.sub(rb"\g<1>1980-01-01T00:00:00Z", part)
            target.writestr(info, part)
    return out.getvalue()
