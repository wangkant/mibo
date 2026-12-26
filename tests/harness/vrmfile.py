"""A VRM file built byte by byte, as the import (panels/vrm.py) and the pet's renderer take it: a GLB of version 2
whose JSON carries VRM 1.0 (VRMC_vrm) or 0.x (VRM), one textured quad the height of a person standing at the
origin, unlit so it shows without a light, and the humanoid bones VRM requires. `doc` gives its JSON and
binary chunk to change before `glb` lays them out."""
from __future__ import annotations

import io
import json
import struct

from PIL import Image

from mibo.panels import vrm
from mibo.store.storage import swap_in

JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
# Two triangles 0.6 wide and 1.6 tall, facing +Z, as float32 VEC3; and where each corner is on the picture.
CORNERS = struct.pack("<18f", -0.3, 0, 0, 0.3, 0, 0, 0.3, 1.6, 0, -0.3, 0, 0, 0.3, 1.6, 0, -0.3, 1.6, 0)
ON_PICTURE = struct.pack("<12f", 0, 1, 1, 1, 1, 0, 0, 1, 1, 0, 0, 0)
META_ONE = {"name": "Ami", "version": "1.2", "authors": ["Kei", "Sora"], "licenseUrl": "https://vrm.dev/licenses/1.0/",
            "avatarPermission": "onlyAuthor", "commercialUsage": "personalNonProfit", "creditNotation": "required",
            "allowRedistribution": False, "modification": "prohibited"}
META_ZERO = {"title": "Ami", "version": "0.9", "author": "Kei", "licenseName": "CC_BY_NC",
             "allowedUserName": "OnlyAuthor", "commercialUssageName": "Disallow"}
# Its bones, those VRM requires (VRMC_vrm-1.0, humanoid.md): node index, parent's index, where it is on its parent.
BONES = {
    "hips": (1, 0, [0, 0.9, 0]), "spine": (2, 1, [0, 0.15, 0]), "head": (3, 2, [0, 0.45, 0]),
    "leftUpperArm": (4, 2, [0.15, 0.3, 0]), "leftLowerArm": (5, 4, [0.25, 0, 0]), "leftHand": (6, 5, [0.25, 0, 0]),
    "rightUpperArm": (7, 2, [-0.15, 0.3, 0]), "rightLowerArm": (8, 7, [-0.25, 0, 0]),
    "rightHand": (9, 8, [-0.25, 0, 0]), "leftUpperLeg": (10, 1, [0.1, -0.05, 0]),
    "leftLowerLeg": (11, 10, [0, -0.4, 0]), "leftFoot": (12, 11, [0, -0.4, 0]),
    "rightUpperLeg": (13, 1, [-0.1, -0.05, 0]), "rightLowerLeg": (14, 13, [0, -0.4, 0]),
    "rightFoot": (15, 14, [0, -0.4, 0])}
BODY = len(BONES) + 1


def picture(size=(16, 16), kind="PNG", colour="#5a8cc8") -> bytes:
    out = io.BytesIO()
    Image.new("RGB" if kind == "JPEG" else "RGBA", size, colour).save(out, kind)
    return out.getvalue()


def doc(spec: str = "1.0", pictures=None, meta: dict | None = None) -> tuple[dict, bytes]:
    """Its JSON and binary chunk: view 0 the corners (accessor 0), view 1 where they are on the picture (accessor 1),
    then each picture (one small PNG unless given) in a view of its own; the quad's material shows the first."""
    pictures = pictures or [("image/png", picture())]
    laid = bytearray(CORNERS + ON_PICTURE)
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(CORNERS)},
             {"buffer": 0, "byteOffset": len(CORNERS), "byteLength": len(ON_PICTURE)}]
    images = []
    for kind, data in pictures:
        laid.extend(b"\0" * (-len(laid) % 4))
        views.append({"buffer": 0, "byteOffset": len(laid), "byteLength": len(data)})
        images.append({"bufferView": len(views) - 1, "mimeType": kind})
        laid.extend(data)
    name = "VRMC_vrm" if spec == "1.0" else "VRM"
    if spec == "1.0":
        kept = {"specVersion": "1.0", "meta": dict(meta or META_ONE),
                "humanoid": {"humanBones": {bone: {"node": index} for bone, (index, _, _) in BONES.items()}}}
    else:
        kept = {"meta": dict(meta or META_ZERO),
                "humanoid": {"humanBones": [{"bone": bone, "node": index} for bone, (index, _, _) in BONES.items()]}}
    nodes = [{"name": "root", "children": [BODY]}]
    for bone, (index, parent, at) in BONES.items():
        nodes.append({"name": bone, "translation": at})
        nodes[parent].setdefault("children", []).append(index)
    nodes.append({"name": "body", "mesh": 0})
    built = {
        "asset": {"version": "2.0", "generator": "test"}, "extensionsUsed": [name, "KHR_materials_unlit"],
        "extensions": {name: kept}, "buffers": [{"byteLength": len(laid)}], "bufferViews": views,
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 6, "type": "VEC3",
                       "min": [-0.3, 0, 0], "max": [0.3, 1.6, 0]},
                      {"bufferView": 1, "componentType": 5126, "count": 6, "type": "VEC2"}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}},
                       "extensions": {"KHR_materials_unlit": {}}, "doubleSided": True}],
        "textures": [{"source": 0}], "images": images, "nodes": nodes, "scenes": [{"nodes": [0]}], "scene": 0}
    return built, bytes(laid)


def glb(built: dict | None = None, laid: bytes | None = None, *, text: bytes | None = None,
        chunks: list[tuple[int, bytes]] | None = None, length: int | None = None, version: int = 2) -> bytes:
    """The file: its JSON (or `text` as it is) and binary chunk each padded to 4 bytes, or `chunks` as given."""
    if built is None and laid is None:
        built, laid = doc()
    if chunks is None:
        text = json.dumps(built).encode() if text is None else text
        text += b" " * (-len(text) % 4)
        chunks = [(JSON_CHUNK, text)] + ([(BIN_CHUNK, laid + b"\0" * (-len(laid) % 4))] if laid else [])
    body = b"".join(struct.pack("<II", len(data), kind) + data for kind, data in chunks)
    return struct.pack("<4sII", b"glTF", version, 12 + len(body) if length is None else length) + body


def kept(desktop, data: bytes = b"") -> None:
    """The model of the person's own character as a home of before 0.6.0 holds it."""
    swap_in(desktop, vrm.FOLDER, vrm.read_in(data or glb()))
