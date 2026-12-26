"""The file tools beyond Windows: a name kept decomposed is found by the composed one, a folder the system keeps closed
is said to be closed, a Keynote presentation is no key file, an older text file is read without an ANSI code page.
What a system answers is stood in for, so each part is read on every system."""
from __future__ import annotations

import errno
import os
import sys
import unicodedata
from types import SimpleNamespace

import pytest
from harness.folders import granted

from mibo.shell import filejob, files, paths, read
from mibo.shell.grants import Grants, norm
from mibo.store import situation
from mibo.text import i18n, langs

SHOT = "스크린샷 예산.txt"
KEYNOTE = b"PK\x03\x04" + b"\x00" * 60


def _decomposed(name: str) -> str:
    return unicodedata.normalize("NFD", name)


@pytest.fixture
def folder(app, tmp_path):
    return granted(app, _made(tmp_path / "work"))


def _made(place):
    place.mkdir()
    return place


def _grants(app) -> Grants:
    return Grants(app.workspace.desktop, app.home)


def _done(app, op: str, base, **args) -> str:
    grants = _grants(app)
    return filejob.perform(filejob.prepare(op, args, str(base), grants), grants, app.home)


def _judged(app, op: str, base, **args) -> str:
    job = filejob.prepare(op, args, str(base), _grants(app))
    return read.judge(read.Reading(files.call(job), str(base), files.acts(job, str(base)), []), _grants(app)).action


# ---------------------------------------------------------------- names in decomposed form

def test_a_name_kept_decomposed_is_found_listed_and_read_by_the_composed_one(app, folder):
    (folder / _decomposed(SHOT)).write_text("합계 " + _decomposed("예산") + " 100\n", encoding="utf-8")
    assert SHOT in _done(app, "list", folder, path="", pattern="스크린샷*")
    found = _done(app, "search", folder, path="", text="예산")
    assert f"{SHOT}: (the name holds it)" in found and f"{SHOT}:1: " in found
    # The name as the listing shows it reads the file, and as the model writes it back.
    assert "100" in _done(app, "read", folder, path=SHOT)
    assert "1 files hold it" in _done(app, "search", folder, path=SHOT, text="예산")


def test_a_folder_kept_decomposed_takes_what_goes_into_it_and_gets_no_twin(app, folder):
    kept = folder / _decomposed("예산")
    kept.mkdir()
    (folder / "a.txt").write_text("x\n", encoding="utf-8")
    _done(app, "move", folder, moves=[{"from": "a.txt", "to": "예산"}])
    _done(app, "write", folder, path=os.path.join("예산", "b.txt"), content="y\n")
    assert sorted(os.listdir(kept)) == ["a.txt", "b.txt"] and len(os.listdir(folder)) == 1


def test_a_decomposed_word_finds_a_composed_one(app, folder):
    (folder / "menu.txt").write_text("Crème brûlée\n", encoding="utf-8")
    assert "1 files hold it" in _done(app, "search", folder, path="", text=_decomposed("CRÈME"))


# ---------------------------------------------------------------- a folder the system keeps closed

@pytest.fixture
def shut(folder, monkeypatch):
    """A folder and one inside it that the system refuses to open; `shut(path)` closes one."""
    closed, scandir = set(), os.scandir

    def opened(path="."):
        if os.path.basename(str(path)) in closed:
            raise PermissionError(errno.EPERM, "Operation not permitted", str(path))
        return scandir(path)

    monkeypatch.setattr(files.os, "scandir", opened)
    return closed.add


@pytest.mark.parametrize("op", ["list", "search"])
def test_a_folder_the_system_keeps_closed_is_said_so_and_never_called_empty(app, folder, shut, monkeypatch, op):
    (folder / "Photos").mkdir()
    (folder / "Photos" / "a.txt").write_text("needle\n", encoding="utf-8")
    shut("Photos")
    monkeypatch.setattr(files.sys, "platform", "linux")
    args = {"path": "Photos", **({"text": "needle"} if op == "search" else {})}
    said = _done(app, op, folder, **args)
    assert said == f"{folder / 'Photos'} could not be opened (Operation not permitted)."
    assert not files.nothing(said)
    # On macOS, with where the person may open it.
    monkeypatch.setattr(files.sys, "platform", "darwin")
    assert "System Settings > Privacy & Security > Files and Folders" in files.closed(str(folder / "Photos"))


def test_folders_inside_that_could_not_be_opened_are_counted_in_the_head(app, folder, shut):
    for name in ("open", "Mail", "Photos"):
        (folder / name).mkdir()
        (folder / name / "a.txt").write_text("needle\n", encoding="utf-8")
    shut("Mail")
    shut("Photos")
    listed = _done(app, "list", folder, path="").split("\n")[0]
    deep = _done(app, "list", folder, path="", recursive=True).split("\n")[0]
    searched = _done(app, "search", folder, path="", text="needle").split("\n")[0]
    assert all("2 folders could not be opened" in head for head in (listed, deep, searched)), (listed, deep, searched)
    assert searched.endswith("1 files hold it")


# ---------------------------------------------------------------- a Keynote presentation

def test_a_keynote_presentation_is_listed_read_moved_copied_and_given(app, folder):
    (folder / "Quarterly.key").write_bytes(KEYNOTE)
    (folder / "Older.key").mkdir()
    (folder / "Older.key" / "index.apxl").write_text("x", encoding="utf-8")
    found: list[str] = []
    listed = files.listing(str(folder), _grants(app).places, found=found)
    assert "Quarterly.key" in listed and "Older.key" in listed and str(folder / "Quarterly.key") in found
    assert _judged(app, "read", folder, path="Quarterly.key") == "run"
    for name in ("Quarterly.key", "Older.key"):
        for copy in (False, True):
            assert _judged(app, "move", folder, copy=copy, moves=[{"from": name, "to": f"Renamed {name}"}]) == "run", (
                name, copy)


def test_a_key_file_named_key_stays_closed(app, folder):
    der = b"\x30\x82\x04\xa4\x02\x01\x00"
    for name, body in (("server.key", b"-----BEGIN PRIVATE KEY-----\n"), ("der.key", der), ("empty.key", b""),
                       ("id_rsa.key", KEYNOTE), ("server.pem.key", KEYNOTE), (".env.key", KEYNOTE)):
        (folder / name).write_bytes(body)
        assert _judged(app, "read", folder, path=name) == "refuse", name
        assert _judged(app, "move", folder, moves=[{"from": name, "to": "slides.txt"}]) == "refuse", name
        assert not files._givable(str(folder / name)), name
    (folder / "Quarterly.key").write_bytes(KEYNOTE)
    # The new name is the presentation's own, or another key file's; and no key is written under a .key name.
    for name in ("id_rsa.key", "server.pem.key"):
        (folder / name).unlink()
        assert _judged(app, "move", folder, copy=True, moves=[{"from": "Quarterly.key", "to": name}]) == "refuse", name
    (folder / "notes.txt").write_text("x", encoding="utf-8")
    assert _judged(app, "move", folder, moves=[{"from": "notes.txt", "to": "new.key"}]) == "refuse"
    assert _judged(app, "write", folder, path="new.key", content="x") == "refuse"


def test_a_presentation_kept_online_only_is_not_downloaded_to_tell(app, folder, monkeypatch):
    from mibo.shell import grants
    (folder / "Quarterly.key").write_bytes(KEYNOTE)
    monkeypatch.setattr(grants, "online_only", lambda info: True)
    assert _grants(app).places.blocked(norm(folder / "Quarterly.key"), False) == "secrets"


# ---------------------------------------------------------------- older encodings

@pytest.fixture
def elsewhere(monkeypatch):
    """A system with no ANSI code page, its locale in UTF-8; `elsewhere(interface, *system)` sets the languages."""
    monkeypatch.setattr(files.sys, "platform", "linux")
    monkeypatch.setattr(files, "ansi", lambda: "UTF-8")

    def speaks(interface: str, *system: str) -> None:
        monkeypatch.setattr(i18n, "lang", lambda values=None: interface)
        monkeypatch.setattr(langs, "detect", lambda: "en")
        monkeypatch.setattr(situation, "os_languages", lambda: frozenset(system))
    return speaks


@pytest.mark.parametrize(("interface", "system", "text", "encoding"), [
    ("zh", (), "预算：一百元\n", "gb18030"), ("en", ("zh",), "预算：一百元\n", "gb18030"),
    ("zh-TW", ("zh",), "預算：一百元\n", "cp950"), ("ja", (), "会議、明日\r\n", "cp932"),
    ("ko", (), "예산 백 원\n", "cp949"), ("ru", (), "Привет, как дела\n", "cp1251"),
    ("fr", (), "crème brûlée\n", "cp1252"), ("en", ("en",), "naïve café\n", "cp1252"),
])
def test_an_older_text_file_is_read_in_the_usual_encoding_of_their_languages(elsewhere, tmp_path, interface, system,
                                                                             text, encoding):
    elsewhere(interface, *system)
    old = tmp_path / "old.txt"
    old.write_bytes(text.encode(encoding))
    assert files.decode(old.read_bytes()) == (text, encoding)
    # And changed in it, byte for byte.
    assert files.read_for_change(str(old))[1:] == (encoding, text.encode(encoding))


def test_an_older_file_in_another_language_is_told_by_what_it_holds(elsewhere):
    elsewhere("en")
    text = "会議、明日の予定です。資料を確認してください。よろしくお願いします。\n" * 4
    got, encoding = files.decode(text.encode("cp932"))
    assert got == text and encoding in ("cp932", "shift_jis", "shift_jis_2004", "shift_jisx0213")


def test_a_utf8_file_with_a_damaged_byte_stays_utf8(elsewhere):
    elsewhere("zh")
    text, encoding = files.decode("下周的预算 ".encode() + b"\xff" + " 一共是一百元\n".encode())
    assert text == "下周的预算 \ufffd 一共是一百元\n" and encoding == "utf-8"


def test_a_locale_in_an_older_encoding_is_asked_first(elsewhere, monkeypatch):
    elsewhere("en")
    monkeypatch.setattr(files, "ansi", lambda: "EUC-JP")
    assert files.decode("会議、明日\n".encode("euc_jp")) == ("会議、明日\n", "EUC-JP")


def test_python_3_10_names_its_encoding_too_and_a_search_goes_on(app, folder, monkeypatch):
    monkeypatch.setattr(files, "locale", SimpleNamespace(getpreferredencoding=lambda do_setlocale: "cp1252"))
    assert files.ansi() == "cp1252"
    (folder / "old.txt").write_bytes("预算 budget\n".encode("gb18030"))
    (folder / "z.txt").write_text("budget\n", encoding="utf-8")
    assert "2 files hold it" in _done(app, "search", folder, path="", text="budget")


@pytest.mark.skipif(sys.platform == "win32", reason="Windows names an ANSI code page")
def test_this_system_reads_an_older_file_with_its_own_answers(tmp_path):
    assert files._usual()[-1] == langs.WESTERN
    assert files.decode(b"caf\xe9\n")[0].startswith("caf")


def test_what_is_closed_between_listing_and_looking_ends_no_walk(tmp_path, monkeypatch):
    """/dev/fd holds the app's own open files, which come and go."""
    def closed(**_more):
        raise OSError(errno.EBADF, "Bad file descriptor", "/dev/fd/3")

    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.txt").write_text("x", encoding="utf-8")
    listed = os.scandir
    monkeypatch.setattr(paths.os, "scandir", lambda place: [
        SimpleNamespace(path="/dev/fd/3", is_dir=closed), *listed(place)])
    assert {str(tmp_path / "sub" / "a.txt"), "/dev/fd/3"} <= set(paths._walk(str(tmp_path)))
