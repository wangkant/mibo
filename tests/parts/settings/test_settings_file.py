"""The home's settings.json (mibo/store/settingsfile.py): typed values as the environment spells them, a name it does
not know or a value that does not fit kept in the file and reported rather than dropped, the environment over the
file, and a .env from before moved in once with what it could not place kept beside."""
from __future__ import annotations

import base64
import json
import logging
import os

import pytest

from mibo.store import secretstore, settingsfile
from mibo.web import ingestion


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(settingsfile, "FROM_SETTINGS", set())
    monkeypatch.setattr(settingsfile, "_told", set())


def saved(home) -> dict:
    return json.loads(settingsfile.path(home).read_text(encoding="utf-8"))


def test_values_are_kept_typed_and_read_as_the_environment_spells_them(tmp_path):
    settingsfile.write(tmp_path, {"UPDATE_CHECK_ENABLED": "false", "LLM_MAX_RETRIES": "3", "PERSONA_TZ_OFFSET_HOURS": "5.5",
                                  "PERSONA_NAME": "Zed #1"})
    assert saved(tmp_path) == {"UPDATE_CHECK_ENABLED": False, "LLM_MAX_RETRIES": 3, "PERSONA_TZ_OFFSET_HOURS": 5.5,
                               "PERSONA_NAME": "Zed #1"}
    assert settingsfile.values(tmp_path) == {"UPDATE_CHECK_ENABLED": "false", "LLM_MAX_RETRIES": "3",
                                             "PERSONA_TZ_OFFSET_HOURS": "5.5", "PERSONA_NAME": "Zed #1"}
    settingsfile.write(tmp_path, {"PERSONA_NAME": ""})
    assert "PERSONA_NAME" not in saved(tmp_path)
    with pytest.raises(ValueError, match="LLM_MAX_RETRIES"):
        settingsfile.write(tmp_path, {"LLM_MAX_RETRIES": "soon"})


def test_the_largest_picture_accepted_follows_the_homes_setting_once_it_is_loaded(tmp_path, monkeypatch):
    monkeypatch.delenv("VISION_MAX_IMAGE_BYTES", raising=False)
    picture = b"\x89PNG\r\n\x1a\n" + bytes(3000)
    link = "base64://" + base64.b64encode(picture).decode()
    assert ingestion.fetch_image_bytes(link) == picture
    settingsfile.write(tmp_path, {"VISION_MAX_IMAGE_BYTES": "2000"})
    settingsfile.load(tmp_path)
    try:
        assert ingestion.fetch_image_bytes(link) is None
    finally:
        os.environ.pop("VISION_MAX_IMAGE_BYTES")


def test_an_unknown_name_and_a_value_that_does_not_fit_are_kept_and_reported(tmp_path, caplog):
    settingsfile.path(tmp_path).write_text(json.dumps(
        {"PERSONA_NAME": "Ann", "SERVER_PORT": 8000, "PAGE_PORT": "not a port", "UPDATE_CHECK_ENABLED": "maybe"}),
        encoding="utf-8")
    with caplog.at_level(logging.WARNING, logger="agent"):
        assert settingsfile.values(tmp_path) == {"PERSONA_NAME": "Ann"}
        settingsfile.values(tmp_path)
    assert settingsfile.problems(tmp_path) == {"invalid": ["PAGE_PORT", "UPDATE_CHECK_ENABLED"],
                                               "unknown": ["SERVER_PORT"], "broken": None}
    told = [r.getMessage() for r in caplog.records]
    assert sum("SERVER_PORT" in line for line in told) == 1, "said once, not on every read"
    # A later save keeps what it does not use.
    settingsfile.write(tmp_path, {"ADMIN_NAME": "Kai"})
    assert saved(tmp_path) == {"PERSONA_NAME": "Ann", "SERVER_PORT": 8000, "PAGE_PORT": "not a port",
                               "UPDATE_CHECK_ENABLED": "maybe", "ADMIN_NAME": "Kai"}


def test_a_setting_that_is_gone_is_not_reported_and_leaves_the_file_on_its_next_write(tmp_path, caplog):
    settingsfile.path(tmp_path).write_text(json.dumps(
        {"PERSONA_NAME": "Ann", "MEMORY_TIDY_EVERY": 8, "MEMORY_MAX_PER_CONVERSATION": 50, "MEMORY_EPISODES_MAX": 120,
         "ROAM_ENABLED": False, "ROAM_WALKS_A_DAY": 3, "ROAM_AT": "08:30", "ROAM_GAP_HOURS": 3.0,
         "ROAM_PAGES_PER_WALK": 8, "ROAM_SITE_PAGES_A_DAY": 30}))
    with caplog.at_level(logging.WARNING, logger="agent"):
        assert settingsfile.values(tmp_path) == {"PERSONA_NAME": "Ann"}
    assert not any(settingsfile.problems(tmp_path).values()) and not caplog.records
    settingsfile.write(tmp_path, {"UPDATE_CHECK_ENABLED": "false"})
    assert saved(tmp_path) == {"PERSONA_NAME": "Ann", "UPDATE_CHECK_ENABLED": False}


@pytest.mark.parametrize("days, on", [(0, False), (30, True), ("0", False)])
def test_the_record_days_setting_reads_as_the_record_on_or_off_and_takes_its_new_name(tmp_path, days, on):
    settingsfile.path(tmp_path).write_text(json.dumps({"PERSONA_NAME": "Ann", "MEMORY_LOG_DAYS": days}))
    assert settingsfile.values(tmp_path) == {"PERSONA_NAME": "Ann", "MEMORY_LOG": "true" if on else "false"}
    assert not any(settingsfile.problems(tmp_path).values())
    settingsfile.write(tmp_path, {"UPDATE_CHECK_ENABLED": "false"})
    assert saved(tmp_path) == {"PERSONA_NAME": "Ann", "MEMORY_LOG": on, "UPDATE_CHECK_ENABLED": False}
    # The new name wins where a file has both.
    settingsfile.path(tmp_path).write_text(json.dumps({"MEMORY_LOG": True, "MEMORY_LOG_DAYS": 0}))
    assert settingsfile.values(tmp_path) == {"MEMORY_LOG": "true"}


SLIPS = {"a comma after the last line": lambda text: text.replace('"\n}', '",\n}'),
         "cut short": lambda text: text[:len(text) // 2],
         "zeroed": lambda text: "\0" * len(text), "emptied": lambda text: "",
         "another encoding": lambda text: text.replace("Zoé", "Zo\udce9")}


@pytest.mark.parametrize("slip", SLIPS)
def test_a_slip_in_the_file_leaves_the_settings_it_last_held_whole(tmp_path, slip):
    """(2026-12-24: it left the key alone, which went to the default address, and only the log said so.)"""
    key = "sk-of-another-service-0123456789"
    settingsfile.write(tmp_path, {"LLM_API_KEY": key, "LLM_BASE_URL": "https://api.example.com/v1", "LLM_MODEL": "m",
                                  "PERSONA_NAME": "Zoé"})
    held = settingsfile.values(tmp_path)
    file = settingsfile.path(tmp_path)
    whole = file.read_text(encoding="utf-8")
    broken = SLIPS[slip](whole).encode("utf-8", "surrogateescape")
    file.write_bytes(broken)
    assert settingsfile.values(tmp_path) == held and held["LLM_BASE_URL"] == "https://api.example.com/v1"
    told = settingsfile.problems(tmp_path)
    assert told["broken"]["kept"] is True and not told["invalid"] and not told["unknown"]
    if slip in ("a comma after the last line", "another encoding"):
        # Python names the comma's line or that of the bracket after it.
        assert told["broken"]["line"] in (4, 5)
    # What is changed in the app then is added to them, and the file with the slip stays beside.
    settingsfile.write(tmp_path, {"ADMIN_NAME": "Kai"})
    assert settingsfile.values(tmp_path) == {**held, "ADMIN_NAME": "Kai"}
    assert settingsfile.problems(tmp_path)["broken"] is None
    assert (tmp_path / "settings.json.unreadable").read_bytes() == broken
    assert not [path for path in tmp_path.rglob("*") if path.is_file() and key.encode() in path.read_bytes()]


@pytest.mark.parametrize("left", [None, "{", "\0\0"], ids=["no file", "cut short", "zeroed"])
def test_a_key_whose_address_is_not_known_connects_no_model(tmp_path, left):
    secretstore.put(tmp_path, "LLM_API_KEY", "sk-of-another-service-0123456789")
    if left is not None:
        settingsfile.path(tmp_path).write_text(left, encoding="utf-8")
    values = settingsfile.values(tmp_path)
    assert not settingsfile.connected(values) and set(values) <= {"LLM_API_KEY"}
    assert settingsfile.problems(tmp_path)["broken"] == (None if left is None else {"line": 1, "kept": False})
    whole = {"LLM_API_KEY": "k", "LLM_BASE_URL": "https://api.example.com/v1", "LLM_MODEL": "m"}
    assert settingsfile.connected(whole)
    assert not any(settingsfile.connected({**whole, name: ""}) for name in whole)


def test_a_key_alone_in_a_env_from_before_names_the_service_it_was_for_as_it_moves(tmp_path):
    (tmp_path / ".env").write_text("LLM_API_KEY=sk-alone-0123456789\n", encoding="utf-8")
    assert settingsfile.connected(settingsfile.values(tmp_path))
    assert saved(tmp_path) == {"LLM_BASE_URL": "https://api.deepseek.com", "LLM_MODEL": "deepseek-flash"}
    # Taken out of the file since, the address is not put back.
    settingsfile.path(tmp_path).write_text("{}", encoding="utf-8")
    assert not settingsfile.connected(settingsfile.values(tmp_path))


def test_a_file_that_is_not_an_object_is_set_aside_before_a_save(tmp_path):
    settingsfile.path(tmp_path).write_text("PERSONA_NAME=Ann\n", encoding="utf-8")
    assert settingsfile.values(tmp_path) == {}
    settingsfile.write(tmp_path, {"PERSONA_NAME": "Ann"})
    assert saved(tmp_path) == {"PERSONA_NAME": "Ann"}
    assert (tmp_path / "settings.json.unreadable").read_text(encoding="utf-8") == "PERSONA_NAME=Ann\n"


def test_the_environment_wins_over_the_file(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "from-the-shell")
    monkeypatch.delenv("PERSONA_NAME", raising=False)
    settingsfile.write(tmp_path, {"LLM_MODEL": "from-the-file", "PERSONA_NAME": "Ann"})
    settingsfile.load(tmp_path)
    assert (os.environ["LLM_MODEL"], os.environ["PERSONA_NAME"]) == ("from-the-shell", "Ann")
    # A setting the file no longer holds goes back to unset; one the shell set stays.
    settingsfile.write(tmp_path, {"LLM_MODEL": "", "PERSONA_NAME": ""})
    settingsfile.load(tmp_path)
    assert "PERSONA_NAME" not in os.environ and os.environ["LLM_MODEL"] == "from-the-shell"
    monkeypatch.delenv("PERSONA_NAME", raising=False)


def test_a_key_typed_into_the_file_moves_to_the_credential_store(tmp_path):
    key = "sk-typed-by-hand-0123456789"
    settingsfile.path(tmp_path).write_text(json.dumps({"LLM_API_KEY": key, "LLM_MODEL": "m"}), encoding="utf-8")
    assert settingsfile.values(tmp_path)["LLM_API_KEY"] == key
    assert saved(tmp_path) == {"LLM_MODEL": "m"}
    assert secretstore.get(tmp_path, "LLM_API_KEY") == key


def test_a_env_from_before_is_moved_in_once_and_what_it_cannot_place_stays_beside(tmp_path, caplog):
    key = "sk-from-the-old-file-0123456789"
    (tmp_path / ".env").write_text(
        "# written by an older Mibo\n"
        f"LLM_API_KEY={key}\n"
        "PERSONA_NAME='Zed #1'\n"
        'ADMIN_NAME="say \\"hi\\""\n'
        "LLM_BASE_URL=https://api.example.com/v1\n"
        "LLM_MODEL=m\n"
        "LLM_DM_MODEL=${LLM_MODEL}\n"
        "ROAM_ENABLED=false\n"
        "ROAM_WALKS_A_DAY=3\n"
        "SERVER_PORT=8000\n"
        "this line is not a setting\n"
        "EMPTY=\n", encoding="utf-8")
    # What the old writer left beside it: its lock, and a copy an interrupted save did not rename.
    (tmp_path / "..env.lock").write_text("", encoding="utf-8")
    (tmp_path / "..env.k2x9.tmp").write_text(f"LLM_API_KEY={key}\n", encoding="utf-8")
    with caplog.at_level(logging.INFO, logger="agent"):
        values = settingsfile.values(tmp_path)
    # As the app read the .env: quotes taken off, ${VAR} filled in, a blank value unset.
    assert values == {"LLM_API_KEY": key, "PERSONA_NAME": "Zed #1", "ADMIN_NAME": 'say "hi"',
                      "LLM_BASE_URL": "https://api.example.com/v1", "LLM_MODEL": "m", "LLM_DM_MODEL": "m"}
    assert saved(tmp_path)["SERVER_PORT"] == "8000", "an unknown name moves with the rest, kept and reported"
    assert settingsfile.problems(tmp_path)["unknown"] == ["SERVER_PORT"], "a retired walks setting is not reported"
    assert key not in settingsfile.path(tmp_path).read_text(encoding="utf-8")
    assert secretstore.get(tmp_path, "LLM_API_KEY") == key
    assert sorted(p.name for p in tmp_path.iterdir() if "env" in p.name) == [".env.unmoved"]
    assert (tmp_path / ".env.unmoved").read_text(encoding="utf-8") == "this line is not a setting\n"
    assert any("moved .env into settings.json" in r.getMessage() for r in caplog.records)
    # Once: the next read finds nothing to move.
    caplog.clear()
    assert settingsfile.values(tmp_path) == values
    assert not any("moved" in r.getMessage() for r in caplog.records)


def test_a_move_that_does_not_read_back_leaves_the_env_as_it_was(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("LLM_API_KEY=sk-kept-in-place-0123456789\nLLM_MODEL=m\n", encoding="utf-8")
    monkeypatch.setattr(secretstore, "get", lambda home, name: "")
    settingsfile.values(tmp_path)
    assert (tmp_path / ".env").read_text(encoding="utf-8").startswith("LLM_API_KEY=")
    assert not settingsfile.path(tmp_path).exists()
