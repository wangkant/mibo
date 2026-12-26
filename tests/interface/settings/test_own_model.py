"""The 3D model of a character, a VRM file from a pack or of one's own character (panels/vrm.py), read as outside
material: a VRM 0.x or 1.0 that keeps to GLB, glTF 2.0 and VRM is kept written anew, its pictures decoded and at most
2048 a side; anything outside them is refused and leaves what was there; what its meta says comes back as plain
text. The files here are built byte by byte (harness/vrmfile.py)."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import struct
import tracemalloc
from types import SimpleNamespace

import pytest
from harness import characters as made
from harness.app import TOKEN
from harness.vrmfile import CORNERS, META_ONE, META_ZERO, ON_PICTURE, doc, glb, kept, picture
from PIL import Image

from mibo.app import welcome
from mibo.panels import look, vrm
from mibo.skills import characters
from mibo.store import storage

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
SENT = {**HEADERS, "content-type": "application/octet-stream"}


def _changed(change) -> bytes:
    built, laid = doc()
    change(built)
    return glb(built, laid)


def _read(data: bytes) -> tuple[dict, bytes]:
    """A GLB as the test reads it on its own: header, the JSON chunk, the binary chunk."""
    magic, version, length = struct.unpack_from("<4sII", data)
    assert (magic, version, length) == (b"glTF", 2, len(data))
    size, kind = struct.unpack_from("<II", data, 12)
    assert kind == vrm.JSON_CHUNK and size % 4 == 0
    doc = json.loads(data[20:20 + size])
    at = 20 + size
    laid_size, laid_kind = struct.unpack_from("<II", data, at)
    assert laid_kind == vrm.BIN_CHUNK and laid_size % 4 == 0 and at + 8 + laid_size == len(data)
    laid = data[at + 8:]
    assert laid_size - 3 <= doc["buffers"][0]["byteLength"] <= laid_size
    for view in doc["bufferViews"]:
        assert view["byteOffset"] + view["byteLength"] <= doc["buffers"][0]["byteLength"]
    return doc, laid


def _view(doc: dict, laid: bytes, index: int) -> bytes:
    view = doc["bufferViews"][index]
    return laid[view["byteOffset"]:view["byteOffset"] + view["byteLength"]]


def _send(client, data: bytes) -> SimpleNamespace:
    """The file read and kept as a character's (vrm.read_in): what the page is then told, or the reason it is refused."""
    try:
        kept(client.app.state.workspace.desktop, data)
    except ValueError as error:
        told = {"error": str(error)}
        return SimpleNamespace(status_code=400, text=str(error), json=lambda: told)
    return client.get("/api/characters", headers=HEADERS)


def _refused(client, data: bytes) -> str:
    answer = _send(client, data)
    assert answer.status_code == 400, answer.text
    return answer.json()["error"]


@pytest.mark.parametrize("spec", ["1.0", "0.x"])
def test_a_vrm_is_kept_written_anew_and_comes_back_a_glb_the_page_can_load(client, workspace, spec):
    pictures = [("image/png", picture((32, 24))), ("image/jpeg", picture(kind="JPEG"))]
    answer = _send(client, glb(*doc(spec, pictures=pictures)))
    assert answer.status_code == 200, answer.text
    model = answer.json()["model"]
    assert model["kept"] is True and model["face"] is False
    assert model["meta"]["title"] == "Ami" and model["meta"]["spec"] == spec
    assert client.get("/api/characters", headers=HEADERS).json()["model"] == model
    served = client.get("/api/vrm/model.vrm", headers=HEADERS)
    assert served.headers["content-type"] == "model/gltf-binary" and served.headers["x-content-type-options"] == "nosniff"
    written, laid = _read(served.content)
    assert _view(written, laid, 0) == CORNERS
    for image, kind in zip(written["images"], ("PNG", "JPEG")):
        with Image.open(io.BytesIO(_view(written, laid, image["bufferView"]))) as kept:
            assert (kept.format, kept.size) == (kind, (32, 24) if kind == "PNG" else (16, 16))
    assert written["extensions"] == doc(spec)[0]["extensions"]


def test_pictures_above_2048_a_side_come_out_at_2048_with_every_view_where_the_file_says(client):
    pictures = [("image/png", picture((3000, 1000))), ("image/jpeg", picture((2500, 2500), "JPEG")),
                ("image/png", picture((2048, 64)))]
    assert _send(client, glb(*doc(pictures=pictures))).status_code == 200
    written, laid = _read(client.get("/api/vrm/model.vrm", headers=HEADERS).content)
    sizes = []
    for image in written["images"]:
        with Image.open(io.BytesIO(_view(written, laid, image["bufferView"]))) as kept:
            kept.load()
            sizes.append(kept.size)
    assert sizes == [(2048, 683), (2048, 2048), (2048, 64)]
    assert _view(written, laid, 0) == CORNERS


def test_a_second_import_takes_the_place_of_the_first_and_its_face_goes_with_it(client, workspace):
    assert _send(client, glb(*doc(meta={**META_ONE, "name": "First"}))).status_code == 200
    assert client.post("/api/vrm/face", content=picture((320, 380)), headers=SENT).status_code == 200
    assert client.get("/api/characters", headers=HEADERS).json()["model"]["face"] is True
    answer = _send(client, glb(*doc("0.x", meta={**META_ZERO, "title": "Second"}))).json()
    assert answer["model"]["meta"]["title"] == "Second" and answer["model"]["face"] is False
    assert sorted(path.name for path in vrm.folder(workspace.desktop).iterdir()) == ["meta.json", "model.vrm"]
    assert sorted(path.name for path in workspace.desktop.iterdir() if path.name.startswith("model")) == ["model"]
    assert "VRM" in _read(client.get("/api/vrm/model.vrm", headers=HEADERS).content)[0]["extensions"]


def test_the_face_the_page_draws_is_kept_as_webp_and_anything_but_a_png_of_its_frame_is_refused(client):
    assert client.post("/api/vrm/face", content=picture((320, 380)), headers=SENT).json()["error"] == "model_bad_face"
    assert _send(client, glb()).status_code == 200
    for data in (picture((320, 380), "JPEG"), picture((2000, 380)), b"<svg/>", picture((320, 380))[:50]):
        assert client.post("/api/vrm/face", content=data, headers=SENT).json()["error"] == "model_bad_face"
    assert client.post("/api/vrm/face", content=picture((640, 760)), headers=SENT).status_code == 200
    served = client.get("/api/vrm/face.webp", headers=HEADERS)
    assert served.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(served.content)) as face:
        assert (face.format, face.size) == ("WEBP", vrm.FACE_SIZE)


def test_removing_the_model_leaves_mibos_drawing_and_its_face_goes_with_it(client, workspace):
    shipped = welcome.ASSETS / "figures"
    assert _send(client, glb()).status_code == 200
    assert client.post("/api/vrm/face", content=picture((320, 380)), headers=SENT).status_code == 200
    vrm.remove(workspace.desktop)
    gone = client.get("/api/characters", headers=HEADERS).json()
    assert gone["model"] == {"kept": False, "face": False, "meta": None}
    assert not vrm.folder(workspace.desktop).exists()
    for name in ("model.vrm", "meta.json", "face.webp"):
        assert client.get(f"/api/vrm/{name}", headers=HEADERS).status_code == 404
    assert client.get("/assets/figures/mibo.svg").content == (shipped / "mibo.svg").read_bytes()


def test_a_packed_figure_an_earlier_build_imported_is_left_on_disk_and_the_character_shows_mibo(client, workspace):
    # As a build of main from before this one kept a figure the person imported, and chose it for the pet.
    made.own(workspace)
    shipped = characters.carried() / "daxiaojie"
    earlier = workspace.desktop / "figure"
    earlier.mkdir(parents=True)
    for name, source in (("pet.webp", "pet.webp"), ("pet.json", "pet.json"), ("face.webp", "face.webp")):
        (earlier / name).write_bytes((shipped / source).read_bytes())
    before = {path.name: path.read_bytes() for path in earlier.iterdir()}
    welcome.save_app_settings(workspace.desktop, pet="custom")
    listed = client.get("/api/characters", headers=HEADERS).json()
    assert listed["chosen"] == "custom" and listed["figure"] == "mibo" and listed["custom"]["figure"] == "mibo"
    assert look.pet_figure(workspace.desktop, workspace.config()) == "mibo"
    for name in before:
        assert client.get(f"/api/figure/{name}", headers=HEADERS).status_code == 404
    assert client.post("/api/figure", content=b"PK", headers=SENT).status_code in (404, 405)
    assert {path.name: path.read_bytes() for path in earlier.iterdir()} == before


def test_a_write_that_fails_halfway_leaves_the_earlier_model_whole(client, workspace, monkeypatch):
    assert _send(client, glb(*doc(meta={**META_ONE, "name": "Earlier"}))).status_code == 200
    there = vrm.folder(workspace.desktop)
    before = {path.name: path.read_bytes() for path in there.iterdir()}
    written = []
    real = type(there).write_bytes

    def write_bytes(path, data):
        written.append(path.name)
        if len(written) == 2:
            raise OSError("disk full")
        return real(path, data)

    monkeypatch.setattr(type(there), "write_bytes", write_bytes)
    with pytest.raises(OSError):
        kept(workspace.desktop, glb(*doc(meta={**META_ONE, "name": "Later"})))
    monkeypatch.undo()
    assert {path.name: path.read_bytes() for path in there.iterdir()} == before
    assert client.get("/api/characters", headers=HEADERS).json()["model"]["meta"]["title"] == "Earlier"


def test_a_swap_that_fails_puts_the_earlier_model_back(client, workspace, monkeypatch):
    assert _send(client, glb()).status_code == 200
    there = vrm.folder(workspace.desktop)
    before = {path.name: path.read_bytes() for path in there.iterdir()}
    real = storage.os.replace

    def replace(source, target):
        if str(source).endswith(".new"):
            raise OSError("in use")
        return real(source, target)

    monkeypatch.setattr(storage.os, "replace", replace)
    with pytest.raises(OSError):
        kept(workspace.desktop, glb(*doc("0.x")))
    monkeypatch.undo()
    assert {path.name: path.read_bytes() for path in there.iterdir()} == before


REFUSALS = [
    pytest.param(b"PK\x03\x04" + b"\0" * 40, "model_not_vrm", id="a-zip"),
    pytest.param(b"glTF", "model_not_vrm", id="shorter-than-a-header"),
    pytest.param(glb(version=1), "model_not_vrm", id="glb-version-1"),
    pytest.param(glb()[:-4], "model_bad_file", id="shorter-than-its-length"),
    pytest.param(glb() + b"\0" * 4, "model_bad_file", id="longer-than-its-length"),
    pytest.param(glb(chunks=[(vrm.JSON_CHUNK, b'{"a":1}')]), "model_bad_file", id="chunk-not-a-multiple-of-4"),
    pytest.param(glb(chunks=[(vrm.BIN_CHUNK, b"\0" * 4), (vrm.JSON_CHUNK, b"{}  ")]), "model_bad_file",
                 id="binary-chunk-first"),
    pytest.param(glb()[:8] + struct.pack("<I", len(glb()) + 12) + glb()[12:] + struct.pack("<II", 4, vrm.BIN_CHUNK)
                 + b"\0" * 4, "model_bad_file", id="a-third-chunk"),
    pytest.param(glb()[:12] + struct.pack("<II", 1 << 20, vrm.JSON_CHUNK) + glb()[20:], "model_bad_file",
                 id="chunk-past-the-end"),
    pytest.param(glb(text=json.dumps(doc()[0]).replace('"count": 6', '"count": NaN').encode(), laid=doc()[1]),
                 "model_bad_file", id="nan"),
    pytest.param(glb(text=json.dumps(doc()[0])[:-1].encode() + b', "asset": {"version": "2.0"}}', laid=doc()[1]),
                 "model_bad_file", id="a-key-twice"),
    pytest.param(glb(text=b"[" * 100000, laid=doc()[1]), "model_bad_file", id="nested-thousands-deep"),
    pytest.param(glb(text=b"\xff\xfe{}", laid=doc()[1]), "model_bad_file", id="not-utf-8"),
    pytest.param(_changed(lambda d: d["asset"].update(version="1.0")), "model_not_vrm", id="gltf-1"),
    pytest.param(_changed(lambda d: d.update(extensionsUsed=[])), "model_not_vrm", id="plain-gltf"),
    pytest.param(_changed(lambda d: d["extensions"].update(VRMC_vrm=[])), "model_not_vrm", id="vrm-not-an-object"),
    pytest.param(_changed(lambda d: d.update(extensionsRequired=["EXT_unknown"])), "model_unsupported",
                 id="requires-an-unknown-extension"),
    pytest.param(_changed(lambda d: d["extensionsUsed"].append("KHR_draco_mesh_compression")), "model_unsupported",
                 id="draco"),
    pytest.param(_changed(lambda d: d.update(extensionsRequired=["EXT_meshopt_compression"])), "model_unsupported",
                 id="meshopt"),
    pytest.param(_changed(lambda d: d["extensionsUsed"].append("KHR_texture_basisu")), "model_unsupported",
                 id="basisu"),
    pytest.param(_changed(lambda d: d["buffers"][0].update(uri="model.bin")), "model_unsupported",
                 id="buffer-with-a-uri"),
    pytest.param(_changed(lambda d: d["buffers"][0].update(uri="data:application/octet-stream;base64,AAAA")),
                 "model_unsupported", id="buffer-with-a-data-uri"),
    pytest.param(_changed(lambda d: d["images"][0].update(uri="https://example.com/skin.png")), "model_unsupported",
                 id="picture-with-a-uri"),
    pytest.param(_changed(lambda d: d["extensions"]["VRMC_vrm"]["meta"].update(
        thumbnailImage={"uri": "file:///C:/Windows/win.ini"})), "model_unsupported", id="uri-in-an-extension"),
    pytest.param(_changed(lambda d: d["buffers"].append({"byteLength": 4})), "model_bad_file", id="two-buffers"),
    pytest.param(_changed(lambda d: d["bufferViews"][0].update(byteLength=1 << 20)), "model_bad_file",
                 id="view-past-the-chunk"),
    pytest.param(_changed(lambda d: d["bufferViews"][0].update(byteOffset=-4)), "model_bad_file", id="view-before-it"),
    pytest.param(_changed(lambda d: d["accessors"][0].update(count=7)), "model_bad_file", id="accessor-past-its-view"),
    pytest.param(_changed(lambda d: d["accessors"][0].update(bufferView=9)), "model_bad_file",
                 id="accessor-of-no-view"),
    pytest.param(_changed(lambda d: d["accessors"][0].update(
        sparse={"count": 2, "indices": {"bufferView": 0, "componentType": 5125, "byteOffset": 68},
                "values": {"bufferView": 0}})), "model_bad_file", id="sparse-past-its-view"),
    pytest.param(_changed(lambda d: d["accessors"].append({"bufferView": 2, "componentType": 5121, "count": 4,
                                                           "type": "SCALAR"})), "model_bad_file",
                 id="picture-bytes-read-as-an-accessor"),
    pytest.param(_changed(lambda d: d["accessors"][0].update(count=True)), "model_bad_file", id="count-a-bool"),
    pytest.param(glb(*doc(pictures=[("image/webp", picture(kind="WEBP"))])), "model_unsupported", id="webp-picture"),
    pytest.param(glb(*doc(pictures=[("image/ktx2", b"\xabKTX 20\xbb")])), "model_unsupported", id="ktx2-picture"),
    pytest.param(glb(*doc(pictures=[("image/png", b"<svg onload='alert(1)'/>")])), "model_bad_picture",
                 id="svg-as-png"),
    pytest.param(glb(*doc(pictures=[("image/png", picture(kind="JPEG"))])), "model_bad_picture",
                 id="jpeg-said-to-be-png"),
    pytest.param(glb(*doc(pictures=[("image/png", picture()[:40])])), "model_bad_picture", id="picture-cut-short"),
    pytest.param(glb(*doc(pictures=[("image/png", picture((4097, 2)))])), "model_bad_picture",
                 id="picture-above-4096"),
]


@pytest.mark.parametrize(("data", "error"), REFUSALS)
def test_a_file_outside_glb_gltf_and_vrm_is_refused_and_leaves_the_model_there(client, workspace, data, error):
    assert _send(client, glb(*doc(meta={**META_ONE, "name": "Kept"}))).status_code == 200
    there = vrm.folder(workspace.desktop)
    before = {path.name: path.read_bytes() for path in there.iterdir()}
    assert _refused(client, data) == error
    assert {path.name: path.read_bytes() for path in there.iterdir()} == before


def test_a_file_past_the_cap_is_refused(client, monkeypatch):
    monkeypatch.setattr(vrm, "MAX_FILE", 4096)
    assert _refused(client, b"glTF" + b"\0" * 4096) == "model_too_large"


def test_a_json_chunk_past_the_cap_is_refused(client, monkeypatch):
    monkeypatch.setattr(vrm, "MAX_JSON", 64)
    assert _refused(client, glb()) == "model_too_large"


def _over_the_same_bytes(views: int) -> tuple[dict, bytes]:
    """A file whose binary chunk is 4 MB, and `views` views more each over the whole of it."""
    built, laid = doc()
    laid += b"\0" * (4 * 1024 * 1024)
    built["buffers"][0]["byteLength"] = len(laid)
    built["bufferViews"] += [{"buffer": 0, "byteOffset": 0, "byteLength": len(laid)} for _ in range(views)]
    return built, laid


def test_many_views_over_the_same_bytes_are_refused_at_once_with_little_memory_and_leave_the_model(client, workspace):
    assert _send(client, glb(*doc(meta={**META_ONE, "name": "Kept"}))).status_code == 200
    there = vrm.folder(workspace.desktop)
    before = {path.name: path.read_bytes() for path in there.iterdir()}
    # Laid out one after another, they would come to 200 GB.
    data = glb(*_over_the_same_bytes(50000))
    tracemalloc.start()
    try:
        assert _refused(client, data) == "model_bad_file"
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < vrm.MAX_FILE, peak
    assert {path.name: path.read_bytes() for path in there.iterdir()} == before
    assert sorted(path.name for path in workspace.desktop.iterdir() if path.name.startswith(vrm.FOLDER)) == ["model"]


def test_the_layout_stops_past_the_file_cap_whatever_got_past_the_check():
    built, laid = _over_the_same_bytes(50)
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="model_too_large"):
            vrm.rewrite(built, laid)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 2 * vrm.MAX_FILE, peak


@pytest.mark.parametrize(("room", "taken"), [(16, True), (0, False)])
def test_views_that_overlap_are_kept_while_their_lengths_add_up_to_no_more_than_the_binary_chunk(client, room, taken):
    built, laid = doc()
    # One view more, over the last 8 bytes of the corners and the first 8 of where they are on the picture.
    built["bufferViews"].append({"buffer": 0, "byteOffset": len(CORNERS) - 8, "byteLength": 16})
    laid += b"\0" * (-len(laid) % 4 + room)
    built["buffers"][0]["byteLength"] = len(laid)
    answer = _send(client, glb(built, laid))
    assert (answer.status_code == 200) is taken, answer.text
    if not taken:
        assert answer.json()["error"] == "model_bad_file"
    else:
        written, written_laid = _read(client.get("/api/vrm/model.vrm", headers=HEADERS).content)
        assert _view(written, written_laid, 0) == CORNERS
        assert _view(written, written_laid, len(written["bufferViews"]) - 1) == CORNERS[-8:] + ON_PICTURE[:8]


def test_more_pictures_than_the_cap_are_refused(client, monkeypatch):
    monkeypatch.setattr(vrm, "MAX_PICTURES", 2)
    assert _refused(client, glb(*doc(pictures=[("image/png", picture())] * 3))) == "model_unsupported"


def test_what_the_meta_says_comes_back_as_short_plain_text_and_only_a_web_address_is_a_link(client):
    meta = {**META_ONE, "name": "<b>Ami</b>\u202e\n\tline", "authors": ["x" * 500] + ["Kei"] * 20,
            "licenseUrl": "javascript:alert(1)", "otherLicenseUrl": "https://example.com/terms",
            "avatarPermission": {"not": "text"}}
    shown = _send(client, glb(*doc(meta=meta))).json()["model"]["meta"]
    assert shown["title"] == "<b>Ami</b> line"
    assert len(shown["authors"]) == vrm.LIST_MOST and len(shown["authors"][0]) == vrm.TEXT_MOST
    assert shown["license"] == "javascript:alert(1)" and shown["licenseLink"] == ""
    assert shown["otherLicenseLink"] == "https://example.com/terms"
    assert shown["credit"] is True and shown["permissions"]["avatarPermission"] == ""
    assert shown["permissions"]["allowRedistribution"] == "false"


@pytest.mark.parametrize(("licence", "credit", "link"), [
    ("CC_BY", True, ""), ("CC_BY_NC_SA", True, ""), ("CC0", False, ""), ("Redistribution_Prohibited", False, ""),
    ("Other", False, "https://example.com/terms")])
def test_a_vrm_0_licence_is_shown_by_its_name_and_creative_commons_with_by_asks_for_credit(client, licence, credit,
                                                                                         link):
    meta = {**META_ZERO, "licenseName": licence, "otherLicenseUrl": "https://example.com/terms"}
    shown = _send(client, glb(*doc("0.x", meta=meta))).json()["model"]["meta"]
    assert shown["credit"] is credit and shown["licenseLink"] == link
    assert shown["license"] == (licence if licence != "Other" else "https://example.com/terms")
    assert shown["permissions"] == {"allowedUserName": "OnlyAuthor", "commercialUssageName": "Disallow"}


@pytest.mark.parametrize("name", ["settings.json", "..%2F..%2Fapp.json", "..%5Capp.json", "model.glb", "meta.html"])
def test_the_model_route_serves_its_files_only_and_only_with_the_token(client, name):
    assert _send(client, glb()).status_code == 200
    assert client.get(f"/api/vrm/{name}", headers=HEADERS).status_code == 404
    assert client.get("/api/vrm/model.vrm").status_code == 403


def test_a_model_kept_while_ones_own_character_is_chosen_is_the_pets_figure_until_it_is_removed(client, workspace):
    made.own(workspace)
    made.pack(workspace.home)
    assert client.get("/api/characters", headers=HEADERS).json()["figure"] == "mibo"
    listed = _send(client, glb()).json()
    assert listed["figure"] == "custom" and len(listed["model"]["meta"]["id"]) == 16
    assert client.post("/api/character", json={"key": "daxiaojie"}, headers=HEADERS).json()["figure"] == "daxiaojie"
    assert client.post("/api/character", json={"key": "custom"}, headers=HEADERS).json()["figure"] == "custom"
    vrm.remove(workspace.desktop)
    assert client.get("/api/characters", headers=HEADERS).json()["figure"] == "mibo"


def test_the_pages_import_map_is_the_one_text_the_csp_allows_by_hash_beside_the_pages_own_scripts(client):
    policy = client.get("/pet").headers["content-security-policy"]
    script = next(part.strip() for part in policy.split(";") if part.strip().startswith("script-src"))
    assert script == f"script-src 'self' '{welcome.IMPORT_MAP_HASH}'"
    digest = base64.b64encode(hashlib.sha256(welcome.IMPORT_MAP.encode()).digest()).decode()
    assert f"sha256-{digest}" == welcome.IMPORT_MAP_HASH
    for page in ("/pet", "/"):
        assert f'<script type="importmap">{welcome.IMPORT_MAP}</script>' in client.get(page).text
    assert "connect-src 'self';" in policy and "img-src 'self' data: blob:;" in policy


@pytest.mark.parametrize("path", ["three/three.module.js", "three/three.core.js", "three/loaders/GLTFLoader.js",
                                  "three/utils/BufferGeometryUtils.js", "three/utils/SkeletonUtils.js",
                                  "three-vrm/three-vrm.module.min.js"])
def test_the_vendored_scripts_are_served_as_scripts_by_their_listed_paths(client, path):
    served = client.get(f"/assets/vendor/{path}")
    assert served.status_code == 200 and served.headers["content-type"].startswith("text/javascript")
    assert served.content == (welcome.ASSETS / "vendor" / path).read_bytes()


@pytest.mark.parametrize("path", ["three/LICENSE", "three/../../app.html", "three/three.webgpu.js", "..%2Fpet.html"])
def test_nothing_else_under_vendor_is_served(client, path):
    assert client.get(f"/assets/vendor/{path}").status_code == 404


def test_a_file_of_empty_chunks_is_refused_at_its_third_with_little_memory(client):
    # 200,000 chunks of no bytes after the header: each kept as it was read came to a tuple and a slice.
    body = struct.pack("<II", 0, vrm.BIN_CHUNK) * 200_000
    data = struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body
    tracemalloc.start()
    try:
        assert _refused(client, data) == "model_bad_file"
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 3 * len(data), peak


def test_zeros_an_accessor_without_a_view_asks_for_and_a_sparse_count_past_its_accessor_are_refused(client, monkeypatch):
    monkeypatch.setattr(vrm, "MAX_BLANK", 1024)

    def blank(built: dict) -> None:
        built["accessors"].append({"componentType": 5126, "type": "MAT4", "count": 17})
    assert _refused(client, _changed(blank)) == "model_unsupported"

    def sparse(built: dict) -> None:
        part = {"bufferView": 0, "byteOffset": 0}
        built["accessors"].append({"componentType": 5126, "type": "SCALAR", "count": 2, "sparse": {
            "count": 3, "indices": {**part, "componentType": 5121}, "values": part}})
    assert _refused(client, _changed(sparse)) == "model_bad_file"


def test_pictures_whose_pixels_as_kept_pass_the_cap_are_refused(client, monkeypatch):
    monkeypatch.setattr(vrm, "MAX_PIXELS", 16 * 16 * 2)
    assert _send(client, glb(*doc(pictures=[("image/png", picture())] * 2))).status_code == 200
    assert _refused(client, glb(*doc(pictures=[("image/png", picture())] * 3))) == "model_unsupported"


def test_a_number_too_large_to_be_one_and_a_picture_view_a_sparse_accessor_reads_are_refused(client):
    built, laid = doc()
    text = json.dumps(built).replace('"version": "2.0"', '"version": "2.0", "weight": 1e400')
    assert _refused(client, glb(text=text.encode("utf-8"), laid=laid)) == "model_bad_file"

    def shared(built: dict) -> None:
        part = {"bufferView": built["images"][0]["bufferView"], "byteOffset": 0}
        built["accessors"].append({"componentType": 5121, "type": "SCALAR", "count": 2, "sparse": {
            "count": 1, "indices": {**part, "componentType": 5121}, "values": part}})
    assert _refused(client, _changed(shared)) == "model_bad_file"


def test_a_face_drawn_of_a_model_replaced_since_is_refused_and_a_swap_cut_short_is_put_back(client, workspace,
                                                                                             monkeypatch):
    assert _send(client, glb(*doc(meta={**META_ONE, "name": "First"}))).status_code == 200
    first = client.get("/api/vrm/meta.json", headers=HEADERS).json()["id"]
    assert _send(client, glb(*doc("0.x", meta={**META_ZERO, "title": "Second"}))).status_code == 200
    late = client.post("/api/vrm/face", content=picture((320, 380)), headers={**SENT, vrm.MODEL_HEADER: first})
    assert late.json()["error"] == "model_bad_face"
    # Stopped between the two renames: the model is only in the folder set aside, and the next import fails to write.
    desktop = workspace.desktop
    vrm.folder(desktop).rename(desktop / "model.aside")

    def write_bytes(path, data):
        raise OSError("disk full")
    monkeypatch.setattr(type(desktop), "write_bytes", write_bytes)
    with pytest.raises(OSError):
        kept(desktop, glb(*doc(meta={**META_ONE, "name": "Third"})))
    monkeypatch.undo()
    assert client.get("/api/characters", headers=HEADERS).json()["model"]["meta"]["title"] == "Second"
