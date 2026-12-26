"""A character pack from outside, read whole and made anew before anything of it is kept (skills/characters.py): its words as
bounded plain text, its pictures decoded and drawn again by Pillow, its pet's layout as numbers inside their picture. What
does not fit is listed for the person; a file a pack has no place for is left out."""
from __future__ import annotations

import io
import json
import math
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from mibo.skills import characters, store
from mibo.store.appfiles import PERSONA_LIMIT
from mibo.store.storage import strict_json
from mibo.text.textproc import clean_prompt_source, neutralize_markup_tags, scrub_third_party_text

# What one pack may be: a 3D model of 64 MB (panels/vrm.py) and the rest beside it.
MAX_PACK = 80 * 1024 * 1024
MODEL = "model.vrm"
TITLE, LINE, NAMED, SOURCE = 64, 200, 200, 500
TINT = re.compile(r"^#[0-9a-f]{6}$", re.I)
KINDS = ("PNG", "WEBP", "JPEG")
# Variation selectors no emoji needs: drawn as nothing, a run of them can spell out a hidden text.
_UNSEEN = re.compile("[\ufe00-\ufe0d\U000e0100-\U000e01ef]")
# What the app fills with the person's name in a text of its own (config/prompts.py); a pack knows nobody.
_OWNER = re.compile(r"\{admin_(?:name|relationship)\}")
# A picture's longer side, px: what image models draw at most, and the least a figure may be tall.
MOST_SIDE, LEAST_TALL = 4096, 200
# The figure as kept, twice the frame the page and the pet draw (faces.js FRAME_TALL, pet.js BOX): its soles FEET px down,
# the empty room beside and over it, and a face's side.
FRAME, FEET, SPARE, FACE = (640, 760), 720, 20, 256
# An opaque picture's ground is cut away where it is one flat colour: this much of its edge within this much of the
# colour, looked for at no more than CUT_SIDE px, as Pillow fills it pixel by pixel.
FLAT_SHARE, FLAT, CUT_SIDE = 0.9, 26, 900
# The head, as shares of the figure's height: the square's side, and the rows whose middle is the head's.
HEAD, HEAD_ROWS = 0.5, (0.08, 0.34)
# The pet's poses the page knows (petpaint.js), and the bounds of a layout's numbers.
POSES = frozenset({
    "rest", "idle2", "blink", "talk", "talk2", "look", "look_left", "look_right", "walk1", "walk2", "walk3", "walk4", "turn",
    "crouch", "air", "land", "held", "held2", "dizzy", "surprised", "wave1", "wave2", "give", "doze", "asleep", "peek",
    "peek_blink", "peek_talk", "peek_look"})
CELL, BOX_AT, FAR = [200, 214], [20, 24], 400


@dataclass
class Found:
    key: str = ""
    # As characters.Pack.words, and the front matter's own lines.
    words: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    head: dict[str, str] = field(default_factory=dict)
    # What is kept of it, by name.
    files: dict[str, bytes] = field(default_factory=dict)
    # What does not fit, {"code": ..., and what its sentence names}; with any, the pack is not added.
    problems: list[dict] = field(default_factory=list)
    left: list[str] = field(default_factory=list)

    def unfit(self, code: str, **slots) -> None:
        self.problems.append({"code": code, **slots})


def _archive(data: bytes) -> tuple[zipfile.ZipFile, dict]:
    if len(data) > MAX_PACK:
        raise ValueError("character_too_large")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        return archive, store._members(archive)
    except (zipfile.BadZipFile, ValueError):
        raise ValueError("character_no_archive") from None


def roots(data: bytes, within: str = "") -> list[str]:
    """The folders of a zip that hold a pack, at or under `within`, or else the ones of its last name."""
    _, members = _archive(data)
    every = [str(path.parent) for path in members if path.name.lower() == characters.FILE.lower()]
    inside = PurePosixPath(within)
    return sorted([one for one in every if store._under(PurePosixPath(one), inside)]
                  or [one for one in every if within and PurePosixPath(one).name == inside.name])


def check(data: bytes, root: str = "") -> Found:
    """The pack in the folder `root` of a zip, or in the one folder that holds one."""
    archive, members = _archive(data)
    found = Found()
    if not root:
        every = roots(data)
        if len(every) != 1:
            found.unfit("several" if every else "no_file")
            return found
        root = every[0]
    raw = _taken(found, archive, members, PurePosixPath(root))
    _words(found, raw)
    _pictures(found, raw)
    _pet(found, raw)
    if MODEL in raw:
        found.files[MODEL] = raw[MODEL]
    return found


# Each file a pack may hold, by its name in small letters: what the reading below calls it.
_NAMES = {characters.FILE.lower(): characters.FILE,
          **{f"character.{lang.lower()}.md": f"CHARACTER.{lang}.md" for lang in characters.sw.LANGS},
          **{f"{part}.{kind}": part for part in ("figure", "face") for kind in ("png", "webp", "jpg", "jpeg")},
          "license": "LICENSE.md", "license.txt": "LICENSE.md", "license.md": "LICENSE.md",
          "pet.webp": "pet.webp", "pet.json": "pet.json", MODEL: MODEL}


def _taken(found: Found, archive: zipfile.ZipFile, members: dict, root: PurePosixPath) -> dict[str, bytes]:
    """The files of the pack, by what they are."""
    raw: dict[str, bytes] = {}
    for path, (info, _) in members.items():
        if not store._under(path, root) or any(part.startswith((".", "__MACOSX")) for part in path.parts):
            continue
        inside = path.relative_to(root)
        name = _NAMES.get(inside.name.lower()) if len(inside.parts) == 1 else None
        if name is None or name in raw:
            found.left.append(str(inside))
            continue
        most = MAX_PACK if name == MODEL else store.MAX_SKILL_FILE if name.endswith((".md", ".json")) else store.MAX_MEMBER
        if info.file_size > most:
            found.unfit("file_large", file=str(inside), most=most // 1024)
            continue
        try:
            raw[name] = archive.read(info)
        except store._BROKEN:
            raise ValueError("character_no_archive") from None
    return raw


# -------------------------------------------------------------------- words

def plain(value) -> str:
    """Words from outside as the person sees them and the model reads them: nothing invisible, nothing that opens or closes
    a block of the prompt, no slot for the person's own name, and no gap of empty lines to hide what follows."""
    text = neutralize_markup_tags(_UNSEEN.sub("", scrub_third_party_text(clean_prompt_source(value))))
    text = "\n".join(one for one in text.split("\n") if not _OWNER.search(one))
    return re.sub(r"\n(?:[ \t]*\n){2,}", "\n\n", text).strip()


def line(value, most: int) -> str:
    """One line of plain text, at most `most` characters."""
    return " ".join(plain(value).split())[:most] if isinstance(value, (str, int, float)) else ""


def _words(found: Found, raw: dict[str, bytes]) -> None:
    for name in sorted(n for n in raw if characters.SPOKEN.match(n)):
        lang = characters.SPOKEN.match(name)[1] or ""
        try:
            head, text = characters.front(raw[name])
        except ValueError:
            found.unfit("front", file=name)
            continue
        title, text = line(head.get("title"), TITLE), plain(text)
        if not title:
            found.unfit("title", file=name)
        if not text:
            found.unfit("text", file=name)
        elif len(text) > PERSONA_LIMIT:
            found.unfit("text_long", file=name, most=PERSONA_LIMIT)
        about = line(head.get("description"), LINE)
        found.words[lang] = title, about, text
        said = {"title": title, "description": about}
        if not lang:
            found.key = str(head.get("name") or "").strip()
            tint = str(head.get("color") or "")
            found.head = {**said, "license": line(head.get("license"), NAMED), "author": line(head.get("author"), NAMED),
                          "source": line(head.get("source"), SOURCE), "color": tint if TINT.match(tint) else ""}
            said = {"name": found.key, **found.head}
        found.files[name] = characters.compose(said, text)
    if "" in found.words:
        if not store.NAME.match(found.key) or len(found.key) > store.MAX_NAME:
            found.unfit("name", most=store.MAX_NAME)
        elif found.key in characters.TAKEN:
            found.unfit("name_taken", name=found.key)
    if "LICENSE.md" in raw:
        found.files["LICENSE.md"] = raw["LICENSE.md"].decode("utf-8", "replace").encode("utf-8")


# ----------------------------------------------------------------- pictures

def _opened(data: bytes):
    """A picture in RGBA, upright; ValueError for one that is none of KINDS or past MOST_SIDE."""
    from PIL import Image, ImageOps  # noqa: PLC0415 heavy
    try:
        with Image.open(io.BytesIO(data), formats=KINDS) as source:
            # Measured from its header, before a pixel is decoded.
            large = max(source.size) > MOST_SIDE
            if not large:
                return ImageOps.exif_transpose(source).convert("RGBA")
    except Exception:
        # Pillow refuses outside bytes in many ways (not a picture, another type, cut short).
        raise ValueError("picture") from None
    raise ValueError("picture_large")


def _webp(picture) -> bytes:
    out = io.BytesIO()
    picture.save(out, "WEBP", quality=92, alpha_quality=100, method=4)
    return out.getvalue()


def _without_ground(picture):
    """An opaque picture with the flat ground round the figure cut away; ValueError when its edge is no flat colour."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat  # noqa: PLC0415 heavy
    picture = picture.convert("RGB")
    picture.thumbnail((CUT_SIDE, CUT_SIDE), Image.Resampling.LANCZOS)
    wide, high = picture.size
    sides = [picture.crop(box) for box in ((0, 0, wide, 2), (0, high - 2, wide, high), (0, 0, 2, high), (wide - 2, 0, wide, high))]
    edge = Image.new("RGB", (1, sum(side.width * side.height for side in sides)))
    edge.putdata([pixel for side in sides for pixel in side.getdata()])
    ground = tuple(ImageStat.Stat(edge).median)

    def off(image):
        """How far each pixel is from the ground, by the channel furthest from it, as black where it is the ground."""
        red, green, blue = ImageChops.difference(image, Image.new("RGB", image.size, ground)).split()
        return ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 0 if v <= FLAT else 255)

    if off(edge).histogram()[0] < FLAT_SHARE * edge.height:
        raise ValueError("ground")
    # One pixel of ground all round, so that the fill reaches it from every side.
    mask = Image.new("L", (wide + 2, high + 2), 0)
    mask.paste(off(picture), (1, 1))
    ImageDraw.floodfill(mask, (0, 0), 128)
    mask = mask.point(lambda v: 0 if v == 128 else 255).crop((1, 1, wide + 1, high + 1))
    # The outermost pixel is half ground already.
    picture.putalpha(mask.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.7)))
    return picture


def stood(data: bytes):
    """A figure's picture on the frame it is kept in: its ground cut away, standing in the middle, as large as fits."""
    from PIL import Image  # noqa: PLC0415 heavy
    picture = _opened(data)
    if picture.getchannel("A").getextrema()[0] > 250:
        picture = _without_ground(picture)
    box = picture.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
    if box is None or box[3] - box[1] < LEAST_TALL:
        raise ValueError("small")
    picture = picture.crop(box)
    scale = min((FRAME[0] - 2 * SPARE) / picture.width, (FEET - SPARE) / picture.height)
    picture = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.Resampling.LANCZOS)
    frame = Image.new("RGBA", FRAME, (0, 0, 0, 0))
    frame.paste(picture, ((FRAME[0] - picture.width) // 2, FEET - picture.height))
    return frame


def headed(frame):
    """The head of a figure `stood` on its frame, in a square."""
    from PIL import Image  # noqa: PLC0415 heavy
    alpha = frame.getchannel("A")
    _, top, _, _ = alpha.getbbox()
    tall = FEET - top
    rows = alpha.crop((0, top + round(tall * HEAD_ROWS[0]), FRAME[0], top + round(tall * HEAD_ROWS[1])))
    # The middle of what is drawn in the head's rows, by the weight of each column.
    columns = list(rows.resize((FRAME[0], 1), Image.Resampling.BOX).getdata())
    middle = sum(x * weight for x, weight in enumerate(columns)) / sum(columns)
    side = round(tall * HEAD)
    left = round(middle - side / 2)
    return frame.crop((left, top - SPARE // 2, left + side, top - SPARE // 2 + side)).resize((FACE, FACE), Image.Resampling.LANCZOS)


def _pictures(found: Found, raw: dict[str, bytes]) -> None:
    from PIL import Image, ImageOps  # noqa: PLC0415 heavy
    frame = None
    if "figure" in raw:
        try:
            frame = stood(raw["figure"])
            found.files["figure.webp"] = _webp(frame)
        except ValueError as error:
            found.unfit(f"figure_{error}", most=MOST_SIDE, least=LEAST_TALL)
    if "face" in raw:
        try:
            found.files["face.webp"] = _webp(ImageOps.fit(_opened(raw["face"]), (FACE, FACE), Image.Resampling.LANCZOS))
        except ValueError as error:
            found.unfit(f"face_{error}", most=MOST_SIDE)
    elif frame is not None:
        found.files["face.webp"] = _webp(headed(frame))


# --------------------------------------------------------------- the pet's poses

def _number(value, low: float = -FAR, high: float = FAR):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high or not math.isfinite(value):
        raise ValueError("pet")
    return value


def _whole(values, count: int, most: int) -> list[int]:
    if not isinstance(values, list) or len(values) != count or not all(type(v) is int and 0 <= v <= most for v in values):
        raise ValueError("pet")
    return values


def layout(data: bytes, size: tuple[int, int]) -> dict:
    """A pet.json as tools/figure_sheet.py writes it, with nothing in it but the numbers the page draws by, each pose inside
    its picture of `size` and inside the pet's cell; ValueError "pet" for any other."""
    given = strict_json(data, "pet")
    if not isinstance(given, dict) or given.get("cell") != CELL or given.get("box_at") != BOX_AT or given.get("scale") != 2:
        raise ValueError("pet")
    frames = given.get("frames")
    if not isinstance(frames, dict) or "rest" not in frames or not frames.keys() <= POSES:
        raise ValueError("pet")
    drawn = {}
    for name, pose in frames.items():
        if not isinstance(pose, dict):
            raise ValueError("pet")
        x, y, wide, high = _whole(pose.get("at"), 4, MOST_SIDE)
        left, top = _whole(pose.get("to"), 2, 2 * max(CELL))
        if not wide or not high or x + wide > size[0] or y + high > size[1] or left + wide > 2 * CELL[0] or top + high > 2 * CELL[1]:
            raise ValueError("pet")
        drawn[name] = {"at": [x, y, wide, high], "to": [left, top]}
        if "on" in pose:
            under = frames.get(pose["on"]) if isinstance(pose["on"], str) else None
            if not isinstance(under, dict) or "on" in under:
                raise ValueError("pet")
            drawn[name]["on"] = pose["on"]
        drawn[name].update({key: _number(pose[key]) for key in ("advance", "plant", "stop") if key in pose})
        if name.startswith("walk") and not {"advance", "plant"} <= drawn[name].keys():
            raise ValueError("pet")

    def part(key: str, names: tuple) -> dict:
        if not isinstance(given.get(key), dict):
            raise ValueError("pet")
        return {name: _number(given[key].get(name)) for name in names}

    face = (given.get("shape") or {}).get("face")
    if not isinstance(face, list) or len(face) != 4 or "on" in drawn["rest"]:
        raise ValueError("pet")
    face = [_number(value) for value in face]
    return {"cell": CELL, "box_at": BOX_AT, "scale": 2, "frames": drawn,
            "shape": {**part("shape", ("top", "bottom", "left", "right", "eyes")), "face": face},
            **({"peek": part("peek", ("top", "line"))} if "peek" in given else {})}


def _pet(found: Found, raw: dict[str, bytes]) -> None:
    parts = {"pet.webp", "pet.json"} & raw.keys()
    if not parts:
        return
    try:
        if len(parts) < 2:
            raise ValueError("pet")
        picture = _opened(raw["pet.webp"])
        drawn = layout(raw["pet.json"], picture.size)
    except ValueError:
        found.unfit("pet")
        return
    found.files["pet.webp"], found.files["pet.json"] = _webp(picture), json.dumps(drawn, separators=(",", ":")).encode()
