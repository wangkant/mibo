"""A 3D model of one's own, for the person's own character: a VRM file (0.x or 1.0), the humanoid format of VRoid and
the VTuber programs, which is a glTF 2.0 binary (GLB) with the VRM extensions in it. It is imported from a file the
person picks and kept in the home.

All of it is outside material, read against the formats' own rules and refused at the first thing outside them:
  GLB:  https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#binary-gltf-layout
  glTF: https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html (buffers, bufferViews, accessors, images)
  VRM:  https://github.com/vrm-c/vrm-specification (specification/VRMC_vrm-1.0, specification/0.0)
The file is capped and read whole; its header, its two chunks, its JSON and every range in it are checked; nothing
it holds may point outside it (no `uri` anywhere, `data:` included), nor need a decoder the app does not take
(Draco, meshopt, Basis Universal). Every picture inside is decoded by Pillow, PNG or JPEG alone, and written again,
at most KEEP_SIDE a side; the binary chunk is laid out again around them and the file written anew, so the pictures
the page decodes are Pillow's and every offset is one the app wrote. What its meta says (title, authors, licence,
permissions) is kept as short plain strings beside it, shown as text and never fetched.

Kept as <home>/runtime/desktop/model/{model.vrm, meta.json} and, once the page has drawn it, face.webp: names the
app makes, served only behind the page's token (every answer carries nosniff: app/welcome.py).
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
import os
import shutil
import struct
import threading
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse

from mibo.store.appfiles import save_app_settings

TOO_LARGE = "model_too_large"
NOT_VRM = "model_not_vrm"
BAD_FILE = "model_bad_file"
UNSUPPORTED = "model_unsupported"
BAD_PICTURE = "model_bad_picture"
BAD_FACE = "model_bad_face"
ERRORS: frozenset[str] = frozenset({TOO_LARGE, NOT_VRM, BAD_FILE, UNSUPPORTED, BAD_PICTURE, BAD_FACE})
# The figure key the pet and the page know it by: the person's own character's (look.CUSTOM).
KEY = "custom"
# The header the pet names the model with whose face it sends.
MODEL_HEADER = "X-Mibo-Model"
FOLDER = "model"
# What the folder holds, and what each is served as: model/gltf-binary is GLB's registered type (glTF 2.0, GLB
# File Format Specification, MIME type); never a type a browser would run.
SERVED = {"model.vrm": "model/gltf-binary", "meta.json": "application/json", "face.webp": "image/webp"}
# Bytes [own choice]: VRoid Studio's exports and the VRM consortium's samples measured 3 to 42 MB.
MAX_FILE = 64 * 1024 * 1024
# Bytes [own choice]: a VRoid model's JSON is some hundreds of KB.
MAX_JSON = 4 * 1024 * 1024
# Pictures inside [own choice]: VRoid's exports carry some 10 to 40.
MAX_PICTURES = 128
# Pixels a side [own choice]: refused above REFUSE_SIDE; above KEEP_SIDE written again at KEEP_SIDE. A 4096 square
# texture is 64 MB in the GPU uncompressed, a 2048 one 16 MB, and VRoid exports at 2048 or below by default.
REFUSE_SIDE = 4096
KEEP_SIDE = 2048
# Pixels of all its pictures as kept [own choice]: 48 pictures of KEEP_SIDE square, above the 40 VRoid's largest
# exports carry; four bytes each in the page's memory once drawn.
MAX_PIXELS = 48 * KEEP_SIDE * KEEP_SIDE
# Bytes of accessors that have no view, zeros the page makes [own choice]: what a file may hold itself.
MAX_BLANK = MAX_FILE
# The face the page draws of it, a PNG: its 320 by 380 frame (faces.js) at most twice over [own choice].
MAX_FACE = 2 * 1024 * 1024
FACE_SIZE = (320, 380)
# Meta strings and lists, kept short for a line of text [own choice].
TEXT_MOST = 200
LIST_MOST = 8
URL_MOST = 2048

# GLB: magic "glTF", version 2, chunk types JSON and BIN.
MAGIC = 0x46546C67
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
# Extensions a file may require: what three.js's GLTFLoader reads itself (examples/jsm/loaders/GLTFLoader.js,
# EXTENSIONS) and needs no decoder fetched for, and VRM's own, which three-vrm reads.
REQUIRABLE = frozenset({
    "KHR_texture_transform", "KHR_materials_unlit", "KHR_mesh_quantization", "KHR_materials_emissive_strength",
    "VRM", "VRMC_vrm", "VRMC_materials_mtoon", "VRMC_springBone", "VRMC_node_constraint",
    "VRMC_materials_hdr_emissiveMultiplier"})
# Compressed meshes and textures need a decoder the page would have to fetch: refused wherever named.
REFUSED = frozenset({"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_meshopt_compression",
                     "KHR_texture_basisu"})
PICTURE_TYPES = {"image/png": "PNG", "image/jpeg": "JPEG"}
# glTF 2.0, Accessor Data Types: bytes a component, components an element.
COMPONENT_BYTES = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
TYPE_COMPONENTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}
WHOLE_MOST = 2 ** 32


def folder(desktop: Path) -> Path:
    return desktop / FOLDER


def kept_file(where: Path, name: str) -> Path | None:
    """A file the app wrote into `where`, never one a link leads to."""
    path = where / name
    return path if path.is_file() and not path.is_symlink() else None


# ---- reading it in, and keeping it

async def read_upload(request: Request, most: int, error: str) -> bytes:
    """A request's raw body, refused by its declared length or, read in, one byte past `most`."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > most:
        raise ValueError(error)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > most:
            raise ValueError(error)
    return bytes(raw)


def strict_json(data: bytes, error: str):
    """JSON from outside: UTF-8, no NaN or Infinity, no key given twice, no nesting deep enough to break the parser
    (json refuses brackets nested thousands deep with a RecursionError)."""
    def pairs(items: list) -> dict:
        if len({key for key, _ in items}) != len(items):
            raise ValueError(error)
        return dict(items)

    def constant(name: str):
        raise ValueError(error)

    def number(text: str) -> float:
        # 1e400 reads as infinity, which is written back as a word no JSON parser takes.
        value = float(text)
        if not math.isfinite(value):
            raise ValueError(error)
        return value

    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=pairs, parse_constant=constant,
                          parse_float=number)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError(error) from None


def swap_in(desktop: Path, name: str, files: dict[str, bytes]) -> None:
    """`files` kept as the folder `name`, in place of what was there: written whole beside it first, so a write that
    fails leaves the earlier folder as it was, then swapped in by two renames."""
    target, staged, aside = desktop / name, desktop / f"{name}.new", desktop / f"{name}.aside"
    if aside.exists() and not target.exists():
        # A swap stopped between its two renames: the earlier folder goes back before anything is cleared.
        os.replace(aside, target)
    for spare in (staged, aside):
        shutil.rmtree(spare, ignore_errors=True)
    staged.mkdir(parents=True)
    for file, content in files.items():
        (staged / file).write_bytes(content)
    if target.exists():
        os.replace(target, aside)
    try:
        os.replace(staged, target)
    except OSError:
        if aside.exists():
            os.replace(aside, target)
        raise
    shutil.rmtree(aside, ignore_errors=True)


def present(desktop: Path) -> bool:
    """Whether a model was imported and is whole."""
    return all(kept_file(folder(desktop), name) for name in ("model.vrm", "meta.json"))


def state(desktop: Path) -> dict:
    """What the page says of it: whether one is kept, whether its face is drawn yet, and its meta."""
    if not present(desktop):
        return {"kept": False, "face": False, "meta": None}
    try:
        meta = json.loads((folder(desktop) / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = None
    return {"kept": True, "face": kept_file(folder(desktop), "face.webp") is not None,
            "meta": meta if isinstance(meta, dict) else None}


# ---- the file

def _whole(value, low: int = 0, high: int = WHOLE_MOST) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(BAD_FILE)
    return value


def _list(doc: dict, key: str) -> list:
    value = doc.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(BAD_FILE)
    return value


def read_glb(data: bytes) -> tuple[dict, bytes]:
    """The file's JSON and its binary chunk: a GLB of version 2, its length the bytes there are, a JSON chunk first
    and at most a binary chunk after it, each a whole number of 4 bytes and inside the file."""
    if len(data) > MAX_FILE:
        raise ValueError(TOO_LARGE)
    if len(data) < 12:
        raise ValueError(NOT_VRM)
    magic, version, length = struct.unpack_from("<III", data, 0)
    if magic != MAGIC or version != 2:
        raise ValueError(NOT_VRM)
    if length != len(data):
        raise ValueError(BAD_FILE)
    chunks, at = [], 12
    while at < length:
        if at + 8 > length:
            raise ValueError(BAD_FILE)
        size, kind = struct.unpack_from("<II", data, at)
        # Refused at the third chunk's header: a file of nothing but empty chunks is millions of them.
        if size % 4 or at + 8 + size > length or len(chunks) == 2:
            raise ValueError(BAD_FILE)
        chunks.append((kind, data[at + 8:at + 8 + size]))
        at += 8 + size
    if not chunks or chunks[0][0] != JSON_CHUNK or (len(chunks) == 2 and chunks[1][0] != BIN_CHUNK):
        raise ValueError(BAD_FILE)
    if len(chunks[0][1]) > MAX_JSON:
        raise ValueError(TOO_LARGE)
    doc = strict_json(chunks[0][1], BAD_FILE)
    if not isinstance(doc, dict):
        raise ValueError(BAD_FILE)
    return doc, chunks[1][1] if len(chunks) == 2 else b""


def _nowhere_else(doc: dict) -> None:
    """No `uri` anywhere in it: a buffer, a picture or an extension's file would be fetched from outside the file."""
    waiting = [doc]
    while waiting:
        value = waiting.pop()
        if isinstance(value, dict):
            if "uri" in value:
                raise ValueError(UNSUPPORTED)
            waiting.extend(value.values())
        elif isinstance(value, list):
            waiting.extend(value)


def check(doc: dict, chunk: bytes) -> None:
    """The JSON against glTF 2.0 and VRM: what it says it is, what it needs, and every range inside the binary chunk."""
    asset = doc.get("asset")
    if not isinstance(asset, dict) or asset.get("version") != "2.0":
        raise ValueError(NOT_VRM)
    used, required = doc.get("extensionsUsed", []), doc.get("extensionsRequired", [])
    if not all(isinstance(names, list) and all(isinstance(name, str) for name in names) for names in (used, required)):
        raise ValueError(BAD_FILE)
    extensions = doc.get("extensions", {})
    if not isinstance(extensions, dict) or not any(
            name in used and isinstance(extensions.get(name), dict) for name in ("VRMC_vrm", "VRM")):
        raise ValueError(NOT_VRM)
    if REFUSED & {*used, *required} or not set(required) <= REQUIRABLE:
        raise ValueError(UNSUPPORTED)
    _nowhere_else(doc)
    buffers = _list(doc, "buffers")
    # glTF 2.0, GLB-stored Buffer: the binary chunk is the first buffer, the only one without a uri.
    if len(buffers) > 1 or bool(buffers) != bool(chunk):
        raise ValueError(BAD_FILE)
    stored = _whole(buffers[0].get("byteLength"), 1, len(chunk)) if buffers else 0
    if len(chunk) - stored > 3:
        raise ValueError(BAD_FILE)
    views = _list(doc, "bufferViews")
    for view in views:
        _whole(view.get("buffer", -1), 0, 0)
        start, size = _whole(view.get("byteOffset", 0)), _whole(view.get("byteLength"), 1)
        if "byteStride" in view:
            _whole(view["byteStride"], 4, 252)
        if start + size > stored:
            raise ValueError(BAD_FILE)
    # [own choice] glTF 2.0 does not forbid views that overlap (Buffers and Buffer Views), and no exporter writes them,
    # so their lengths may add up to the binary chunk at most: rewrite() copies each view, and views laid over the same
    # bytes again and again would otherwise make it copy far more than the file holds.
    if sum(view["byteLength"] for view in views) > len(chunk):
        raise ValueError(BAD_FILE)
    blank = 0
    for accessor in _list(doc, "accessors"):
        component = COMPONENT_BYTES.get(accessor.get("componentType"))
        components = TYPE_COMPONENTS.get(accessor.get("type"))
        if not component or not components:
            raise ValueError(BAD_FILE)
        count = _whole(accessor.get("count"), 1)
        if "bufferView" in accessor:
            view = views[_whole(accessor["bufferView"], 0, len(views) - 1)]
            element = component * components
            stride = view.get("byteStride", element)
            if stride < element or _whole(accessor.get("byteOffset", 0)) + stride * (count - 1) + element > view["byteLength"]:
                raise ValueError(BAD_FILE)
        else:
            # An accessor with no view is that many zeros in the page's memory (glTF 2.0, Accessors), which the
            # file's size does not bound.
            blank += count * component * components
            if blank > MAX_BLANK:
                raise ValueError(UNSUPPORTED)
        sparse = accessor.get("sparse")
        if sparse is not None:
            _sparse(sparse, views, component * components, count)
    pictures = _list(doc, "images")
    if len(pictures) > MAX_PICTURES:
        raise ValueError(UNSUPPORTED)
    for picture in pictures:
        if picture.get("mimeType") not in PICTURE_TYPES:
            raise ValueError(UNSUPPORTED)
        _whole(picture.get("bufferView"), 0, len(views) - 1)


def _sparse(sparse, views: list, element: int, most: int) -> None:
    """A sparse accessor's indices and values inside their views, no more of them than the accessor's `most`
    elements (glTF 2.0, Sparse Accessors)."""
    if not isinstance(sparse, dict) or not all(isinstance(sparse.get(key), dict) for key in ("indices", "values")):
        raise ValueError(BAD_FILE)
    count = _whole(sparse.get("count"), 1, most)
    for part, size in ((sparse["indices"], COMPONENT_BYTES.get(sparse["indices"].get("componentType"))),
                       (sparse["values"], element)):
        if part is sparse["indices"] and part.get("componentType") not in (5121, 5123, 5125):
            raise ValueError(BAD_FILE)
        view = views[_whole(part.get("bufferView"), 0, len(views) - 1)]
        if _whole(part.get("byteOffset", 0)) + size * count > view["byteLength"]:
            raise ValueError(BAD_FILE)


# ---- the pictures inside

def read_picture(data: bytes, kind: str) -> tuple[bytes, int]:
    """A picture inside the file decoded as the type it says it is, at most KEEP_SIDE a side, and written again;
    with its pixels as kept."""
    from PIL import Image  # noqa: PLC0415 heavy
    try:
        source = Image.open(io.BytesIO(data), formats=(kind,))
    except Exception:
        # Pillow refuses outside bytes in many ways (not a picture, another type, cut short).
        raise ValueError(BAD_PICTURE) from None
    with source:
        # Measured from its header, before a pixel is decoded.
        if max(source.size) > REFUSE_SIDE:
            raise ValueError(BAD_PICTURE)
        try:
            picture = source.convert("RGB" if kind == "JPEG" else "RGBA")
        except Exception:
            raise ValueError(BAD_PICTURE) from None
    if max(picture.size) > KEEP_SIDE:
        picture.thumbnail((KEEP_SIDE, KEEP_SIDE), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    # [own choice] JPEG at quality 95, near what it was; PNG is lossless.
    picture.save(out, kind, **({"quality": 95} if kind == "JPEG" else {}))
    return out.getvalue(), picture.size[0] * picture.size[1]


def rewrite(doc: dict, chunk: bytes) -> bytes:
    """The file written anew: each picture as read_picture gave it, every other view's bytes as they were, the views
    laid out one after another (each at the same place modulo 4 as before, so an accessor that was aligned stays
    aligned: glTF 2.0, Data Alignment), and the header and both chunks measured afresh. One picture is decoded at a
    time, and the layout stops once it passes MAX_FILE, whatever the file's numbers say."""
    views = doc.get("bufferViews", [])
    pictured: dict[int, str] = {}
    for picture in doc.get("images", []):
        pictured.setdefault(picture["bufferView"], PICTURE_TYPES[picture["mimeType"]])
    # A view a picture is in is the picture's alone: nothing else reads those bytes, a sparse accessor's indices
    # and values neither.
    read = [accessor.get("bufferView") for accessor in doc.get("accessors", [])] + [
        accessor["sparse"][part].get("bufferView") for accessor in doc.get("accessors", [])
        if "sparse" in accessor for part in ("indices", "values")]
    if any(view in pictured for view in read):
        raise ValueError(BAD_FILE)
    laid, pixels = bytearray(), 0
    for index, view in enumerate(views):
        start = view.get("byteOffset", 0)
        data = chunk[start:start + view["byteLength"]]
        if index in pictured:
            data, drawn = read_picture(data, pictured[index])
            pixels += drawn
            if pixels > MAX_PIXELS:
                raise ValueError(UNSUPPORTED)
        laid.extend(b"\0" * ((start - len(laid)) % 4))
        if len(laid) + len(data) > MAX_FILE:
            raise ValueError(TOO_LARGE)
        view["byteOffset"], view["byteLength"] = len(laid), len(data)
        laid.extend(data)
    if views:
        doc["buffers"][0]["byteLength"] = len(laid)
    text = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    # Each chunk padded to 4 bytes: the JSON with spaces, the binary with zeros (Binary glTF Layout, Chunks).
    text += b" " * (-len(text) % 4)
    laid.extend(b"\0" * (-len(laid) % 4))
    body = struct.pack("<II", len(text), JSON_CHUNK) + text
    if views:
        body += struct.pack("<II", len(laid), BIN_CHUNK) + laid
    if 12 + len(body) > MAX_FILE:
        raise ValueError(TOO_LARGE)
    return struct.pack("<III", MAGIC, 2, 12 + len(body)) + body


# ---- what its meta says

def _text(value) -> str:
    """A string from the meta, as one line of plain text at most TEXT_MOST long; anything else is nothing."""
    if not isinstance(value, str):
        return ""
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:TEXT_MOST]


def _link(value) -> str:
    """An address the page may show as a link: http or https alone, else nothing."""
    if not isinstance(value, str) or len(value) > URL_MOST:
        return ""
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return ""
    return value.strip() if parts.scheme in ("http", "https") and parts.netloc and value.isprintable() else ""


def _texts(value) -> list[str]:
    values = value if isinstance(value, list) else [value]
    return [text for text in map(_text, values) if text][:LIST_MOST]


def read_meta(doc: dict) -> dict:
    """The meta of a VRM 1.0 (VRMC_vrm.meta) or 0.x (VRM.meta) as plain strings: shown, never a reason to refuse."""
    extensions = doc["extensions"]
    one = extensions.get("VRMC_vrm") if "VRMC_vrm" in doc["extensionsUsed"] else None
    meta = (one if one is not None else extensions.get("VRM", {})).get("meta")
    meta = meta if isinstance(meta, dict) else {}
    if one is not None:
        # VRMC_vrm-1.0, meta.md: the licence is the VRM Public License at licenseUrl, its terms the fields beside it.
        license_url = meta.get("licenseUrl")
        permissions = {key: _text(meta.get(key)) if not isinstance(meta.get(key), bool) else str(meta[key]).lower()
                       for key in ("avatarPermission", "commercialUsage", "creditNotation", "allowRedistribution",
                                   "modification", "allowExcessivelyViolentUsage", "allowExcessivelySexualUsage",
                                   "allowPoliticalOrReligiousUsage", "allowAntisocialOrHateUsage")
                       if key in meta}
        return {"spec": "1.0", "title": _text(meta.get("name")), "version": _text(meta.get("version")),
                "authors": _texts(meta.get("authors")), "copyright": _text(meta.get("copyrightInformation")),
                "license": _text(license_url), "licenseLink": _link(license_url),
                "otherLicense": _text(meta.get("otherLicenseUrl")), "otherLicenseLink": _link(meta.get("otherLicenseUrl")),
                "credit": meta.get("creditNotation") == "required", "permissions": permissions}
    # VRM 0.0, meta: licenseName names the licence, its otherLicenseUrl the licence when that is "Other"; the
    # Creative Commons ones with BY ask for credit.
    name = _text(meta.get("licenseName"))
    other = name == "Other"
    permissions = {key: _text(meta.get(key)) for key in (
        "allowedUserName", "violentUssageName", "sexualUssageName", "commercialUssageName") if key in meta}
    return {"spec": "0.x", "title": _text(meta.get("title")), "version": _text(meta.get("version")),
            "authors": _texts(meta.get("author")), "copyright": "",
            "license": _text(meta.get("otherLicenseUrl")) if other else name,
            "licenseLink": _link(meta.get("otherLicenseUrl")) if other else "", "otherLicense": "",
            "otherLicenseLink": "", "credit": name.startswith("CC_BY"), "permissions": permissions}


# ---- kept

# One change to the kept model at a time: two imports share the folders swap_in stages in.
_CHANGING = threading.Lock()


def install(desktop: Path, data: bytes) -> None:
    """Read the file, and keep what passed in place of any model imported before; its face is drawn again."""
    doc, chunk = read_glb(data)
    check(doc, chunk)
    written = rewrite(doc, chunk)
    # Which file it is, for the pet to know a model it could not draw from one imported since.
    meta = {"id": hashlib.sha256(written).hexdigest()[:16], **read_meta(doc)}
    files = {"model.vrm": written, "meta.json": json.dumps(meta, ensure_ascii=False).encode("utf-8")}
    with _CHANGING:
        swap_in(desktop, FOLDER, files)


def keep_face(desktop: Path, data: bytes, of: str = "") -> None:
    """The face the page drew of the kept model: a PNG of its frame, decoded and written again as WebP. `of`: the
    id of the model it was drawn of, when the page says; a face of a model replaced since is refused."""
    from PIL import Image  # noqa: PLC0415 heavy
    if not present(desktop):
        raise ValueError(BAD_FACE)
    if of and json.loads((folder(desktop) / "meta.json").read_text(encoding="utf-8")).get("id") != of:
        raise ValueError(BAD_FACE)
    if len(data) > MAX_FACE:
        raise ValueError(BAD_FACE)
    try:
        source = Image.open(io.BytesIO(data), formats=("PNG",))
    except Exception:
        raise ValueError(BAD_FACE) from None
    with source:
        if source.size[0] > FACE_SIZE[0] * 2 or source.size[1] > FACE_SIZE[1] * 2:
            raise ValueError(BAD_FACE)
        try:
            picture = source.convert("RGBA")
        except Exception:
            raise ValueError(BAD_FACE) from None
    out = io.BytesIO()
    picture.resize(FACE_SIZE, Image.Resampling.LANCZOS).save(out, "WEBP", lossless=True)
    with _CHANGING:
        staged = folder(desktop) / "face.webp.new"
        staged.write_bytes(out.getvalue())
        os.replace(staged, folder(desktop) / "face.webp")


def remove(desktop: Path) -> None:
    with _CHANGING:
        shutil.rmtree(folder(desktop), ignore_errors=True)


def mount(app, workspace, body) -> None:
    from mibo.panels import look  # noqa: PLC0415 cycle

    desktop = workspace.home / "runtime" / "desktop"

    def kept(lang: str) -> dict:
        # The pet draws it at once when the person's own character is the one in use.
        if look.chosen(workspace, workspace.config()) == look.CUSTOM:
            save_app_settings(desktop, pet=KEY)
        workspace.figure_changed()
        return look.characters(workspace, lang)

    @app.post("/api/vrm")
    async def import_model(request: Request, lang: str = ""):
        raw = await read_upload(request, MAX_FILE, TOO_LARGE)
        await asyncio.to_thread(install, desktop, raw)
        return await asyncio.to_thread(kept, lang)

    @app.post("/api/vrm/remove")
    async def remove_model(request: Request):
        lang = str((await body(request)).get("lang") or "")
        await asyncio.to_thread(remove, desktop)
        return await asyncio.to_thread(kept, lang)

    @app.post("/api/vrm/face")
    async def model_face(request: Request):
        raw = await read_upload(request, MAX_FACE, BAD_FACE)
        await asyncio.to_thread(keep_face, desktop, raw, request.headers.get(MODEL_HEADER, ""))
        return {"ok": True}

    @app.get("/api/vrm/{name}")
    async def model_file(name: str):
        path = kept_file(folder(desktop), name) if name in SERVED else None
        if path is None:
            raise HTTPException(404)
        return FileResponse(path, media_type=SERVED[name])
