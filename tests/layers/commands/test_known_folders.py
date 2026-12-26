"""One switch (MIBO_USER_DIRS) puts every known folder the app reads in a stand-in: Downloads, Documents, the
Desktop, Pictures, Music and Videos, as Settings lists them and a press grants them, so a test or a measuring
script's scratch home reads nothing of the computer it runs on; a folder the switch leaves out is none. On Linux the
folders are read from user-dirs.dirs as xdg-user-dirs reads it, in a stand-in home."""
from __future__ import annotations

import os

from mibo.shell import grants, tool


def test_one_switch_puts_every_known_folder_in_a_stand_in(monkeypatch, tmp_path):
    places = {key: tmp_path / key.title() for key in grants.DIRS}
    for place in places.values():
        place.mkdir()
    monkeypatch.setenv(grants.DIRS_ENV, os.pathsep.join(str(places[key]) for key in grants.DIRS))
    assert {row["key"]: row["path"] for row in grants.known_folders()} == {k: str(v) for k, v in places.items()}
    monkeypatch.setenv(grants.DIRS_ENV, os.pathsep.join(str(places[key]) for key in ("desktop", "documents")))
    assert [row["key"] for row in grants.known_folders()] == ["documents", "desktop"]


def test_a_folder_in_a_known_one_is_named_by_that_ones_name_first(monkeypatch, tmp_path):
    """(2026-12-24: "documents/site" was refused, and the model told to ask them which folder they meant.)"""
    (tmp_path / "Documents" / "site" / "src").mkdir(parents=True)
    monkeypatch.setenv(grants.DIRS_ENV, os.pathsep.join(str(tmp_path / key.title()) for key in ("desktop", "documents")))
    for said in ("documents/site", "Documents/site/", "documents\\site", "文档/site"):  # copy: voice
        assert tool._canon({"folder": said})["folder"].rstrip("\\/") == str(tmp_path / "Documents" / "site"), said
    assert tool._canon({"folder": "documents/none"}) == {"folder": "documents/none"}


def test_linux_reads_each_user_dir_as_xdg_user_dirs_does(monkeypatch, tmp_path):
    home, config = tmp_path / "home", tmp_path / "config"
    config.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setattr(grants, "MAC", False)
    # None written: the defaults of user-dirs.defaults.
    assert grants.user_dir("downloads") == os.path.join(str(home), "Downloads")
    (config / "user-dirs.dirs").write_text(
        '# XDG_MUSIC_DIR="$HOME/Commented"\n'
        'XDG_DOCUMENTS_DIR="$HOME/Old"\n'
        '  XDG_DOCUMENTS_DIR = "$HOME/Cost \\$ Notes"\n'
        'XDG_MUSIC_DIR="/srv/music"\n'
        'XDG_PICTURES_DIR="$HOME/"\n'
        'XDG_VIDEOS_DIR="Videos"\n'
        'XDG_DESKTOP_DIR="$HOME"\n', encoding="utf-8")
    # The last line of a name counts; a backslash takes the next character as it is.
    assert grants.user_dir("documents") == os.path.join(str(home), "Cost $ Notes")
    assert grants.user_dir("music") == "/srv/music"
    # The home folder itself turns one off; a value that is neither $HOME/ nor absolute is no value.
    assert grants.user_dir("pictures") == ""
    assert grants.user_dir("videos") == os.path.join(str(home), "Videos")
    assert grants.user_dir("desktop") == os.path.join(str(home), "Desktop")
    monkeypatch.setattr(grants, "MAC", True)
    assert grants.user_dir("videos") == os.path.join(str(home), "Movies")
