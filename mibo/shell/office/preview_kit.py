"""What the panel's previews of a deck and a Word document share (preview_deck.py, preview_doc.py): colours as
DrawingML and WordprocessingML write them, worked out to CSS colours, and pictures made small enough to send.

A preview is data, never markup: every value here is a number or a string the page sets through the DOM (textContent,
element.style), so nothing of a file is read by the page as HTML. Colours come out only in the two forms made here,
"#rrggbb" and "rgba(r, g, b, a)"; pictures only as data: URLs of a PNG or JPEG made here from the file's own picture.
"""
from __future__ import annotations

import base64
import colorsys
import io
import re

from PIL import Image, ImageOps, UnidentifiedImageError

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"a": A, "p": P, "r": R, "c": C, "w": W}

EMU_PT = 12700
# The longest side a picture is sent at, and the most picture bytes one preview carries; past it a picture is a
# blank box of its size [own choice: sharp at the panel's width on a 2x screen, and a preview under ~8 MB].
PICTURE_SIDE = 1100
PICTURES_MOST = 6 * 1024 * 1024
# DrawingML's preset colours that decks use (ECMA-376 20.1.10.48), and Word's highlight colours (17.18.40).
PRESET = {"black": "000000", "white": "FFFFFF", "red": "FF0000", "green": "008000", "blue": "0000FF",
          "yellow": "FFFF00", "gray": "808080", "grey": "808080", "darkGray": "A9A9A9", "lightGray": "D3D3D3",
          "orange": "FFA500", "navy": "000080", "darkBlue": "00008B", "darkRed": "8B0000", "darkGreen": "006400",
          "cyan": "00FFFF", "magenta": "FF00FF", "darkCyan": "008B8B", "darkMagenta": "8B008B",
          "darkYellow": "808000", "lightGrey": "D3D3D3", "darkGrey": "A9A9A9"}
# A scheme colour's name as a slide's colour map knows it (bg1 -> lt1) when the map gives none.
MAP = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
_HEX = re.compile(r"[0-9A-Fa-f]{6}")


def css(hex6: str, alpha: float = 1.0) -> str:
    hex6 = hex6.upper()
    if alpha >= 0.999:
        return f"#{hex6.lower()}"
    r, g, b = (int(hex6[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {round(max(alpha, 0), 3)})"


def _hex(rgb: tuple[float, float, float]) -> str:
    return "".join(f"{max(0, min(255, round(v * 255))):02X}" for v in rgb)


def _rgb(hex6: str) -> tuple[float, float, float]:
    return tuple(int(hex6[i:i + 2], 16) / 255 for i in (0, 2, 4))


def modified(hex6: str, mods: list[tuple[str, int]]) -> tuple[str, float]:
    """A colour with DrawingML's modifiers applied (20.1.2.3): lumMod and lumOff on the HSL luminance, tint toward
    white, shade toward black, alpha; others are left out. Returns the colour and its opacity."""
    r, g, b = _rgb(hex6)
    alpha = 1.0
    for name, value in mods:
        share = value / 100000
        if name in ("lumMod", "lumOff"):
            h, lum, s = colorsys.rgb_to_hls(r, g, b)
            lum = lum * share if name == "lumMod" else lum + share
            r, g, b = colorsys.hls_to_rgb(h, min(1.0, max(0.0, lum)), s)
        elif name == "tint":
            r, g, b = (v * share + (1 - share) for v in (r, g, b))
        elif name == "shade":
            r, g, b = (v * share for v in (r, g, b))
        elif name == "alpha":
            alpha = share
    return _hex((r, g, b)), alpha


def drawing_color(holder, scheme: dict, mapping: dict, placeholder: str = "") -> str:
    """The CSS colour of a DrawingML colour inside `holder` (a solidFill, a buClr, a fillRef...): an sRGB value, a
    scheme colour through the slide master's colour map, a system colour's last value or a preset; "" for none.
    `placeholder` is the colour a style reference stands for (phClr)."""
    if holder is None:
        return ""
    for child in holder:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "srgbClr":
            base = child.get("val", "")
        elif tag == "schemeClr":
            name = child.get("val", "")
            if name == "phClr":
                if not placeholder:
                    return ""
                base = placeholder.lstrip("#")[:6]
            else:
                base = scheme.get(mapping.get(name, MAP.get(name, name)), "")
        elif tag == "sysClr":
            base = child.get("lastClr") or ("FFFFFF" if child.get("val") == "window" else "000000")
        elif tag == "prstClr":
            base = PRESET.get(child.get("val", ""), "")
        elif tag == "scrgbClr":
            base = _hex(tuple(int(child.get(k, "0")) / 100000 for k in ("r", "g", "b")))
        else:
            continue
        if not _HEX.fullmatch(base or ""):
            return ""
        mods = [(m.tag.rsplit("}", 1)[-1], int(m.get("val", "0"))) for m in child]
        return css(*modified(base, mods))
    return ""


def theme_colors(theme_xml) -> dict:
    """The twelve colours of a theme's colour scheme, by slot (dk1, lt1, ... folHlink), as six hex digits."""
    out = {}
    scheme = theme_xml.find(".//a:clrScheme", NS) if theme_xml is not None else None
    for slot in scheme if scheme is not None else []:
        name = slot.tag.rsplit("}", 1)[-1]
        for child in slot:
            tag = child.tag.rsplit("}", 1)[-1]
            value = child.get("val") if tag == "srgbClr" else child.get("lastClr") if tag == "sysClr" else None
            if value and _HEX.fullmatch(value):
                out[name] = value.upper()
    out.setdefault("dk1", "000000")
    out.setdefault("lt1", "FFFFFF")
    return out


def theme_fonts(theme_xml) -> dict:
    """The theme's heading and body typefaces: {"mj-lt", "mj-ea", "mn-lt", "mn-ea"}, "" where a theme names none."""
    out = {}
    for key, tag in (("mj", "majorFont"), ("mn", "minorFont")):
        holder = theme_xml.find(f".//a:{tag}", NS) if theme_xml is not None else None
        for script in ("latin", "ea"):
            found = holder.find(f"a:{script}", NS) if holder is not None else None
            out[f"{key}-{'lt' if script == 'latin' else 'ea'}"] = (found.get("typeface", "") if found is not None
                                                                   else "")
        hans = holder.find("a:font[@script='Hans']", NS) if holder is not None else None
        if not out[f"{key}-ea"] and hans is not None:
            out[f"{key}-ea"] = hans.get("typeface", "")
    return out


class Pictures:
    """Pictures made into data: URLs, within PICTURES_MOST bytes for one preview; past it, or for a picture that
    cannot be opened (a vector EMF or WMF among them), "" and the page draws a blank box of the picture's size."""

    def __init__(self) -> None:
        self.used = 0
        self.seen: dict[tuple, str] = {}

    def url(self, data: bytes, crop: tuple[float, float, float, float] = (0, 0, 0, 0)) -> str:
        key = (hash(data), crop)
        if key in self.seen:
            return self.seen[key]
        made = ""
        if self.used < PICTURES_MOST:
            try:
                with Image.open(io.BytesIO(data)) as source:
                    source.seek(0)
                    image = ImageOps.exif_transpose(source)
                    w, h = image.size
                    left, top, right, bottom = crop
                    if any(crop):
                        box = (round(w * max(left, 0)), round(h * max(top, 0)),
                               round(w * (1 - max(right, 0))), round(h * (1 - max(bottom, 0))))
                        if box[2] > box[0] and box[3] > box[1]:
                            image = image.crop(box)
                    image.thumbnail((PICTURE_SIDE, PICTURE_SIDE))
                    clear = image.mode in ("RGBA", "LA", "PA", "P") or "transparency" in image.info
                    out = io.BytesIO()
                    if clear:
                        image.convert("RGBA").save(out, "PNG", optimize=True)
                        kind = "png"
                    else:
                        image.convert("RGB").save(out, "JPEG", quality=82)
                        kind = "jpeg"
                    blob = out.getvalue()
                    if self.used + len(blob) <= PICTURES_MOST:
                        self.used += len(blob)
                        made = f"data:image/{kind};base64,{base64.b64encode(blob).decode()}"
            except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
                made = ""
        self.seen[key] = made
        return made


def pt(emu) -> float:
    """EMU as points, to a tenth."""
    return round(int(emu or 0) / EMU_PT, 1)
