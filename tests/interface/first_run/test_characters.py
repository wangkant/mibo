"""The character a home has as the first-run page saves it, with the picture and the colours an earlier version let the
person give it."""
from __future__ import annotations

import pytest
from harness import characters
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.store import settingsfile

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
pytestmark = pytest.mark.usefixtures("key_accepted")


def test_a_model_connected_for_mibo_writes_its_words_and_leaves_any_others_as_they_are(client, workspace):
    def save(**form) -> dict:
        return client.post("/api/config", headers=HEADERS, json={"apiKey": "k", "lang": "en", **form}).json()

    state = save()
    assert (state["name"], state["character"], state["avatar"]) == ("Mibo", "mibo", "")
    characters.pack(workspace.home)
    client.post("/api/character", headers=HEADERS, json={"key": "daxiaojie"})
    state = client.get("/api/state", headers=HEADERS).json()
    # The page sends back what it was told: "custom", a text the form leaves alone.
    assert (state["name"], state["character"], state["avatar"]) == ("Milady", "custom", "daxiaojie")
    words = (workspace.home / "persona.txt").read_text(encoding="utf-8")
    state = save(character=state["character"], name=state["name"])
    assert (state["name"], state["avatar"]) == ("Milady", "daxiaojie")
    assert (workspace.home / "persona.txt").read_text(encoding="utf-8") == words
    assert save(character="mibo")["avatar"] == ""
    assert save(character="daxiaojie") == {"error": "invalid_character"}


def test_a_picture_given_before_is_shown_while_it_is_there(client, workspace):
    (workspace.home / "avatar.png").write_bytes(PNG)
    settingsfile.write(workspace.home, {"LLM_API_KEY": "k", "AGENT_LANG": "en", "PERSONA_AVATAR": "own"})
    state = client.get("/api/state", headers=HEADERS).json()
    assert state["avatar"] == "own" and state["ownAvatar"]
    served = client.get("/api/avatar", headers=HEADERS)
    assert served.content == PNG and served.headers["content-type"] == "image/png"
    assert client.get("/api/avatar").status_code == 403
    # Mibo keeps it when it is saved again.
    saved = client.post("/api/config", headers=HEADERS, json={"apiKey": "k", "character": "mibo", "lang": "en"}).json()
    assert saved["avatar"] == "own"
    (workspace.home / "avatar.png").unlink()
    state = client.get("/api/state", headers=HEADERS).json()
    assert (state["avatar"], state["ownAvatar"]) == ("", "")
    assert client.get("/api/avatar", headers=HEADERS).status_code == 404


def test_a_picture_setting_that_names_nothing_shows_mibo(client, workspace):
    sw.write_persona(workspace.home, sw.MIBO, name="Mibo", lang="en")
    for named in ("../claude", "nobody", "bailong"):
        settingsfile.write(workspace.home, {"PERSONA_AVATAR": named})
        assert client.get("/api/state", headers=HEADERS).json()["avatar"] == ""


def test_colours_an_earlier_version_kept_are_ignored_and_mibo_is_drawn_in_its_own(client, workspace):
    # As 0.1.0 to 0.3.0 kept a colour choice in app.json, from the chooser this version no longer has.
    desktop = workspace.desktop
    welcome.save_app_settings(desktop, colors={"accent": "#7f5ad6", "shell": "#e8e4f4"}, pet="mibo")
    drawn = client.get("/assets/figures/mibo.svg")
    assert drawn.status_code == 200 and drawn.content == (welcome.ASSETS / "figures" / "mibo.svg").read_bytes()
    assert drawn.headers["content-type"].startswith("image/svg+xml")
    assert client.get("/api/characters", headers=HEADERS).json()["figure"] == "mibo"
    assert client.get("/api/look/colors", headers=HEADERS).status_code in (404, 405)
    assert client.post("/api/look/colors", json={"accent": "#3e9ce0", "shell": "#dbecfa"},
                       headers=HEADERS).status_code in (404, 405)
    assert welcome.app_settings(desktop)["colors"] == {"accent": "#7f5ad6", "shell": "#e8e4f4"}
