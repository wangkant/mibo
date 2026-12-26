"""What a picture kept in the home may be: its kinds, its size, and how many things a message may attach."""
from __future__ import annotations

PICTURE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
MAX_PICTURE = 8 * 1024 * 1024
# What Pillow may take a picture from a site or a connector for, by its names. Left to its whole list it reads what the
# bytes say they are, and hands an EPS to Ghostscript and a metafile to Windows to run.
OUTSIDE_FORMATS = ("PNG", "JPEG", "GIF", "WEBP", "AVIF", "BMP", "ICO")
# What the person attaches to a message (attach.js): at most ATTACH_MAX things (engine/chatmedia.py).
ATTACH_MAX = 4


def own_avatar_kind(data: bytes) -> str:
    """The extension a picture's bytes say it is (PNG, JPEG or WebP), or ""."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return ""


def picture_kind(data: bytes) -> str:
    """The file extension of an image the page can show, or "": a character's own picture's kinds and GIF."""
    return "gif" if data[:6] in (b"GIF87a", b"GIF89a") else own_avatar_kind(data)
