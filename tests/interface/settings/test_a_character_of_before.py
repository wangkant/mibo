"""A home whose character was one that 0.5.0 carried, or one the person wrote in it: after the update, a reinstall and a
backup put back it looks and speaks as it did, with no network, no question and nothing written over; and the character in
use is chosen, taken away and given back whole."""
from __future__ import annotations

import io
import json

import pytest
from harness.app import TOKEN
from harness.vrmfile import kept as model_kept
from harness.vrmfile import picture
from PIL import Image, ImageDraw

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.panels import look, packs
from mibo.skills import characters
from mibo.store import settingsfile
from mibo.store.appfiles import app_settings, save_app_settings
from mibo.text import i18n

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def _of_before(home, old: str, lang: str = "zh", name: str = "") -> str:
    """The home as 0.5.0 left it with the character it called `old`."""
    pack = characters.read(characters.carried() / characters.RENAMED[old])
    name = name or pack.said(lang)[0]
    words = characters.persona_text(pack, lang, name=name)
    (home / "persona.txt").write_text(words, encoding="utf-8")
    settingsfile.write(home, {"PERSONA_NAME": name, "PERSONA_AVATAR": old, "AGENT_LANG": lang, "UI_LANG": lang})
    save_app_settings(home / "runtime" / "desktop", pet=old, toured=True)
    return words


@pytest.mark.parametrize("old", characters.RENAMED)
def test_after_the_update_it_looks_and_speaks_as_before(workspace, client, old) -> None:
    words = _of_before(workspace.home, old, name="我的龙")
    characters.settle(workspace.home)
    key = characters.RENAMED[old]
    listed = client.get("/api/characters", headers=HEADERS).json()
    assert (listed["chosen"], listed["name"], listed["figure"]) == (key, "我的龙", key)
    assert (workspace.home / "persona.txt").read_text(encoding="utf-8") == words
    state = client.get("/api/state", headers=HEADERS).json()
    assert (state["name"], state["avatar"]) == ("我的龙", key)
    window = client.get("/api/window", headers=HEADERS).json()
    assert window["figure"] == key and window["color"] == characters.get(workspace.home, key).color
    # Its poses on the desktop and its pictures in the chat are the ones it had.
    assert client.get(f"/api/characters/{key}", headers=HEADERS).json()["files"] == ["face.webp", "figure.webp", "pet.json", "pet.webp"]
    served = client.get(f"/api/characters/{key}/pet.webp", headers=HEADERS)
    assert served.content == (characters.carried() / key / "pet.webp").read_bytes()
    # The next start finds nothing to do.
    before = characters.get(workspace.home, key).added
    characters.settle(workspace.home)
    assert characters.get(workspace.home, key).added == before


def test_a_backup_of_before_put_back_later_finds_its_character_again(workspace, client) -> None:
    _of_before(workspace.home, "claude", "en")
    characters.settle(workspace.home)
    look.remove(workspace, "daxiaojie")
    _of_before(workspace.home, "claude", "en")
    characters.settle(workspace.home)
    assert client.get("/api/characters", headers=HEADERS).json()["chosen"] == "daxiaojie"


def test_one_whose_words_were_edited_by_hand_keeps_its_figure_until_the_person_takes_it_away(workspace, client) -> None:
    _of_before(workspace.home, "chatgpt", "en", name="Smaug")
    (workspace.home / "persona.txt").write_text("Your name is Smaug.\nA dragon of my own.\n", encoding="utf-8")
    characters.settle(workspace.home)
    listed = client.get("/api/characters", headers=HEADERS).json()
    assert (listed["chosen"], listed["figure"], listed["custom"]["figure"]) == ("custom", "bailong", "bailong")
    client.post("/api/character", headers=HEADERS, json={"key": "mibo"})
    back = client.post("/api/character", headers=HEADERS, json={"key": "custom"}).json()
    assert (back["chosen"], back["figure"], back["name"]) == ("custom", "bailong", "Smaug")
    gone = client.post("/api/characters/remove", headers=HEADERS, json={"key": "bailong"}).json()
    assert (gone["chosen"], gone["figure"]) == ("custom", "mibo")
    # What the person took away does not come back at the next start.
    characters.settle(workspace.home)
    assert characters.kept(workspace.home) == []


def test_a_home_with_mibo_is_given_nothing(workspace) -> None:
    sw.write_persona(workspace.home, sw.MIBO, name="Mibo", lang="en")
    characters.settle(workspace.home)
    assert characters.kept(workspace.home) == [] and look.pet_figure(workspace.desktop, workspace.config()) == sw.MIBO


def _mira(workspace) -> None:
    """A character written in the app before 0.6.0, in use."""
    (workspace.home / "persona.txt").write_text("Your name is Mira.\nA sleepy ginger cat.\n", encoding="utf-8")
    (workspace.home / "avatar.png").write_bytes(picture((300, 300)))
    model_kept(workspace.desktop)
    (workspace.desktop / "model" / "face.webp").write_bytes(_webp())
    settingsfile.write(workspace.home, {"PERSONA_NAME": "Mira", "PERSONA_AVATAR": "own", "AGENT_LANG": "en"})
    save_app_settings(workspace.desktop, pet="custom", custom={"name": "Mira", "about": "A sleepy ginger cat."})


def _webp() -> bytes:
    out, still = io.BytesIO(), Image.new("RGBA", (320, 380), (0, 0, 0, 0))
    ImageDraw.Draw(still).ellipse((60, 40, 260, 370), fill="#5a8cc8")
    still.save(out, "WEBP")
    return out.getvalue()


def test_a_character_of_ones_own_goes_on_and_comes_back_whole(workspace, client) -> None:
    _mira(workspace)
    words = (workspace.home / "persona.txt").read_text(encoding="utf-8")
    characters.settle(workspace.home)
    listed = client.get("/api/characters", headers=HEADERS).json()
    assert (listed["chosen"], listed["figure"]) == ("custom", "custom")
    assert listed["custom"] == {"name": "Mira", "about": "A sleepy ginger cat.", "figure": "custom"}
    assert client.get("/api/state", headers=HEADERS).json()["avatar"] == "own"
    other = client.post("/api/character", headers=HEADERS, json={"key": "mibo"}).json()
    assert (other["chosen"], other["name"], other["figure"], other["custom"]["name"]) == ("mibo", "Mibo", "mibo", "Mira")
    back = client.post("/api/character", headers=HEADERS, json={"key": "custom"}).json()
    assert (back["chosen"], back["figure"]) == ("custom", "custom")
    assert (workspace.home / "persona.txt").read_text(encoding="utf-8") == words
    assert workspace.config()["PERSONA_AVATAR"] == "own"


def test_it_is_written_in_the_app_no_more(workspace, client) -> None:
    _mira(workspace)
    changed = client.post("/api/character", headers=HEADERS, json={"key": "custom", "name": "Ada", "about": "A dog."}).json()
    assert changed["custom"]["name"] == "Mira" and changed["custom"]["about"] == "A sleepy ginger cat."
    assert client.post("/api/avatar", headers=HEADERS, content=PNG).status_code == 405
    assert client.post("/api/vrm", headers=HEADERS, content=b"x").status_code in (404, 405)


def test_exported_it_is_a_pack_that_gives_the_same_character_back(workspace, client, monkeypatch) -> None:
    _mira(workspace)
    name, data = look.export(workspace)
    found = packs.ready(data)
    assert name == "mira.zip" and found.problems == [] and found.left == []
    assert found.words[""] == ("Mira", "A sleepy ginger cat.", "A sleepy ginger cat.")
    assert {"face.webp", "figure.webp", "model.vrm", "meta.json"} <= found.files.keys()
    monkeypatch.setenv("SHELL_OPEN_DRY", "1")
    first, second = (client.post("/api/characters/export", headers=HEADERS, json={}).json()["name"] for _ in range(2))
    assert (first, second) == ("mira.zip", "mira (2).zip")


def test_taken_away_it_leaves_nothing_and_the_one_before_is_back(workspace, client) -> None:
    _of_before(workspace.home, "deepseek", "en")
    characters.settle(workspace.home)
    _mira(workspace)
    save_app_settings(workspace.desktop, before="dafeiyu")
    gone = client.post("/api/characters/remove", headers=HEADERS, json={"key": "custom"}).json()
    assert (gone["chosen"], gone["custom"], gone["name"]) == ("dafeiyu", None, "Big Fish")
    assert not (workspace.home / "avatar.png").exists() and not (workspace.desktop / "model").exists()
    assert client.post("/api/characters/remove", headers=HEADERS, json={"key": "custom"}).json() == {"error": "character_gone"}


def test_put_on_and_taken_away_a_pack_leaves_the_character_before_it(workspace, client) -> None:
    for key in ("bailong", "daxiaojie"):
        characters.keep(workspace.home, key, {name: (characters.carried() / key / name).read_bytes()
                                              for name in characters.listed()[key]["files"]}, characters.OURS)
    worn = client.post("/api/character", headers=HEADERS, json={"key": "bailong"}).json()
    assert (worn["chosen"], worn["name"], worn["figure"], worn["color"]) == ("bailong", "White Dragon", "bailong", "#7a4fb0")
    assert workspace.persona()["text"].startswith("Your name is White Dragon.\nYou are the GPT dragon girl")
    client.post("/api/character", headers=HEADERS, json={"key": "daxiaojie"})
    back = client.post("/api/characters/remove", headers=HEADERS, json={"key": "daxiaojie"}).json()
    assert back["chosen"] == "bailong"
    assert [row["key"] for row in back["characters"]] == ["mibo", "bailong"]
    assert client.post("/api/character", headers=HEADERS, json={"key": "daxiaojie"}).json() == {"error": "invalid_character"}
    assert client.post("/api/characters/remove", headers=HEADERS, json={"key": "mibo"}).json() == {"error": "character_gone"}


def test_a_name_the_person_gave_stays_while_it_is_in_use(workspace, client) -> None:
    client.post("/api/character", headers=HEADERS, json={"key": "mibo"})
    settingsfile.write(workspace.home, {"PERSONA_NAME": "Zed"})
    assert client.post("/api/character", headers=HEADERS, json={"key": "mibo"}).json()["characters"][0]["name"] == "Zed"


def test_another_language_before_a_model_is_connected_gives_the_character_its_name_there(workspace, client) -> None:
    _of_before(workspace.home, "claude", "en")
    characters.settle(workspace.home)
    look.speak(workspace, "zh")
    assert client.get("/api/characters", headers=HEADERS).json()["name"] == "大小姐"
    assert characters.origin(workspace.home, (workspace.home / "persona.txt").read_text(encoding="utf-8"))[1] == "zh"


def test_the_pets_menu_names_the_characters_there_are_and_no_choice_in_a_new_home(workspace) -> None:
    assert look.names(workspace, "en") == [{"key": "mibo", "name": "Mibo"}]
    characters.keep(workspace.home, "bailong", {name: (characters.carried() / "bailong" / name).read_bytes()
                                                for name in characters.listed()["bailong"]["files"]}, characters.OURS)
    assert [one["key"] for one in look.names(workspace, "en")] == ["mibo", "character:bailong"]
    assert look.face(workspace.desktop, "character:bailong") == characters.folder(workspace.home) / "bailong" / "face.webp"


def test_what_is_put_on_goes_with_a_backup(workspace) -> None:
    """The packs lie under runtime/desktop, which every backup takes (panels/desk.py)."""
    from mibo.panels import desk

    member = "runtime/desktop/characters/bailong/CHARACTER.md"
    assert not desk._never(member) and not desk._here(member)


def test_the_line_about_mibo_is_said_in_every_language(workspace, client) -> None:
    for lang in i18n.CODES:
        listed = client.get(f"/api/characters?lang={lang}", headers=HEADERS).json()
        assert listed["characters"] == [{"key": "mibo", "name": "Mibo", "line": i18n.t("characters.miboLine", lang)}]
        assert [one["name"] for one in listed["offered"]] == [pack.said(lang)[0] for pack in characters.offered()]
    assert app_settings(workspace.desktop).get("custom") is None and json.dumps(listed)
