"""A home whose folder was moved keeps its keys (store/secretstore.py follow): the credential store names them by the
folder's path, and the home and the store share a mark that no folder from elsewhere has."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import keyring
import pytest
from keyring.errors import NoKeyringError, PasswordSetError

from mibo.panels import desk
from mibo.store import secretstore, settingsfile, storage

KEY = "sk-made-up"


def _home(path: Path) -> Path:
    path.mkdir()
    settingsfile.write(path, {"LLM_API_KEY": KEY, "PERSONA_NAME": "Mibo"})
    (path / "persona.txt").write_text("calm", encoding="utf-8")
    _start(path)
    return path


def _start(home: Path) -> str:
    """The key as the app finds it once a start has let the entries follow."""
    secretstore.forget()
    secretstore.follow(home, desk.key_names(home))
    return secretstore.get(home, "LLM_API_KEY")


def _stored(home: Path) -> str | None:
    return keyring.get_password(secretstore.service(home), "LLM_API_KEY")


def test_the_keys_go_with_a_home_moved_to_another_folder(tmp_path):
    old = _home(tmp_path / "old")
    was = secretstore.service(old)
    new = Path(shutil.move(old, tmp_path / "new"))
    assert secretstore.get(new, "LLM_API_KEY") == "", "by its new path alone the home has none"
    assert _start(new) == KEY and _stored(new) == KEY
    assert keyring.get_password(was, "LLM_API_KEY") is None, "nothing stays under the old one"
    assert _start(new) == KEY


def test_a_home_moved_with_a_link_left_in_its_place_keeps_them_too(tmp_path):
    old = _home(tmp_path / "old")
    new = Path(shutil.move(old, tmp_path / "new"))
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(new), str(old))
    else:
        old.symlink_to(new)
    assert _start(old) == KEY and secretstore.get(new, "LLM_API_KEY") == KEY


def test_a_folder_renamed_in_its_capitals_alone_keeps_them(tmp_path):
    """Windows and macOS take both names for one folder, and the store's entries are filed in lower case."""
    old = _home(tmp_path / "mibo")
    assert _start(old.rename(tmp_path / "Mibo")) == KEY and _stored(tmp_path / "Mibo") == KEY


def test_a_copy_has_them_and_so_does_the_home_it_was_copied_from(tmp_path):
    old = _home(tmp_path / "old")
    copy = Path(shutil.copytree(old, tmp_path / "copy"))
    assert _start(copy) == KEY and _stored(old) == KEY
    # A new home opened by the old shortcut where the moved one stood takes nothing from it.
    moved = Path(shutil.move(old, tmp_path / "moved"))
    old.mkdir()
    _start(old)
    assert _start(moved) == KEY


def test_a_start_goes_on_while_another_program_holds_the_place_and_the_next_brings_them(tmp_path, monkeypatch):
    new = Path(shutil.move(_home(tmp_path / "old"), tmp_path / "new"))
    place, real = new / secretstore.PLACE, Path.read_text
    before = place.read_bytes()

    def reading(path, *args, **kwargs):
        if path == place:
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    with monkeypatch.context() as held:
        held.setattr(Path, "read_text", reading)
        held.setattr(storage.time, "sleep", lambda seconds: None)
        assert _start(new) == "" and place.read_bytes() == before
    assert _start(new) == KEY


@pytest.mark.parametrize("mark", ["", "guessed"])
def test_a_folder_that_only_names_anothers_place_is_given_nothing(tmp_path, mark):
    old = _home(tmp_path / "old")
    other = tmp_path / "other"
    (other / "runtime" / "desktop").mkdir(parents=True)
    (other / secretstore.PLACE).write_text(json.dumps({"home": str(old.resolve()), "mark": mark}), encoding="utf-8")
    assert _start(other) == "" and _stored(old) == KEY


def test_the_place_stays_on_this_computer_and_a_reset_forgets_it(tmp_path):
    home = _home(tmp_path / "home")
    assert desk._left_out(secretstore.PLACE)
    assert keyring.get_password(secretstore.service(home), secretstore.MARK)
    desk._reset(home)
    assert not (home / secretstore.PLACE).exists()
    assert keyring.get_password(secretstore.service(home), secretstore.MARK) is None and _stored(home) is None


def test_a_store_that_takes_nothing_keeps_only_a_home_with_entries_to_bring_from_starting(tmp_path, monkeypatch):
    old = _home(tmp_path / "old")
    new = Path(shutil.move(old, tmp_path / "new"))

    def refuse(*_args):
        raise PasswordSetError

    monkeypatch.setattr(keyring, "set_password", refuse)
    secretstore.follow(tmp_path / "fresh", [])
    assert not (tmp_path / "fresh").exists()
    with pytest.raises(PasswordSetError):
        secretstore.follow(new, desk.key_names(new))


def test_without_a_credential_store_the_homes_own_file_moved_with_it(tmp_path, monkeypatch):
    def none(*_args):
        raise NoKeyringError

    for name in ("get_password", "set_password", "delete_password"):
        monkeypatch.setattr(keyring, name, none)
    new = Path(shutil.move(_home(tmp_path / "old"), tmp_path / "new"))
    assert _start(new) == KEY and not (new / secretstore.PLACE).exists()
