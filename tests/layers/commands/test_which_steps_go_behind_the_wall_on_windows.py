"""Which steps the wall on Windows is put up for (shell/winfit.py), told before they start by the programs they name, as those
are on the disk, and by git's own settings: one that needs what the wall does not give keeps the way it has without it, and
so does one of which it cannot be told."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from harness.folders import stand_in_program

from mibo.shell import grants, guards, read, run, wall, winfit, winwall
from mibo.shell.acts import Act

pytestmark = [pytest.mark.skipif(sys.platform != "win32", reason="the wall on Windows"),
              pytest.mark.usefixtures("kept_powershells")]


@pytest.fixture
def told(tmp_path, monkeypatch):
    """`told(command)`: whether it goes behind the wall, run in `told.place`, on drives that a folder there may be on."""
    monkeypatch.setattr(winwall, "gives", lambda folder: True)
    monkeypatch.setattr(winwall, "reads", lambda places: not any(place.startswith("Q:") for place in places))
    place = Path(os.path.realpath(tmp_path)) / "work"
    place.mkdir()

    def goes(command: str) -> bool:
        acts = read.read(command, str(place)).acts
        return winfit.fits(acts, str(place), str(place), grants.Grants(tmp_path / "desktop", tmp_path / "home"),
                           tmp_path / "home")
    goes.place = place
    return goes


def test_loops_console_programs_and_scripts_go_behind_it(told):
    (told.place / "tidy.ps1").write_text("Get-ChildItem", encoding="utf-8")
    stand_in_program(told.place / "tools" / "convert.exe")
    for command in ("foreach ($f in Get-ChildItem *.jpg) { Rename-Item $f.FullName ('a' + $f.Name) }", "tar -cf a.tar .",
                    "robocopy . copies", ".\\tidy.ps1", ".\\tools\\convert.exe a b", "cmd /c tar -cf a.tar ."):
        assert told(command), command


def test_a_program_with_windows_one_that_cannot_be_read_and_one_of_another_kind_do_not(told, monkeypatch):
    stand_in_program(told.place / "tools" / "editor.exe", windows=True)
    stand_in_program(told.place / "msys" / "sort.exe").with_name("msys-2.0.dll").write_bytes(b"")
    (told.place / "tools" / "broken.exe").write_bytes(b"MZ")
    (told.place / "tools" / "viewer.cmd").write_text("start x", encoding="utf-8")
    for command in (".\\tools\\editor.exe a", ".\\msys\\sort.exe a", ".\\tools\\broken.exe",
                    "Start-Process tar", "sh -c ls"):
        assert not told(command), command
    # A batch file found by a bare name may start anything, a runner's own is known for what it runs.
    monkeypatch.setenv("PATH", f"{told.place / 'tools'};{os.environ['PATH']}")
    assert not told("viewer a")


def test_one_that_names_a_place_the_wall_does_not_let_it_read_does_not(told):
    (told.place / "get.py").write_text("import sys\nprint(sys.argv)\n", encoding="utf-8")
    python = stand_in_program(told.place / "tools" / "python.exe")
    for drive, goes in (("Q:", False), (str(told.place), True)):
        for command in (f"foreach ($f in Get-ChildItem '{drive}\\photos') {{ Copy-Item $f.FullName ('a' + $f.Name) }}",
                        f"tar -cf a.tar '{drive}\\photos'", f"& '{python}' get.py '{drive}\\photos'",
                        f"& '{python}' get.py '--from={drive}\\photos'", f"robocopy . copies '/LOG:{drive}\\x.log'",
                        f"tar -cf a.tar -C:'{drive}\\photos'"):
            assert told(command) is goes, command


def test_an_alias_of_an_app_package_and_an_environment_made_from_one_do_not(told, monkeypatch):
    base, made = stand_in_program(told.place / "base" / "python.exe"), stand_in_program(told.place / "env" / "Scripts" / "python.exe")
    (told.place / "env" / "pyvenv.cfg").write_text(f"home = {base.parent}\nversion = 3.14\n", encoding="utf-8")
    assert told("& .\\env\\Scripts\\python.exe -m timeit")
    monkeypatch.setattr(winwall, "packaged", lambda file, path: Path(file) == base)
    assert not told("& .\\env\\Scripts\\python.exe -m timeit") and not told("& .\\base\\python.exe -m timeit")
    made.unlink()


@pytest.mark.skipif(not shutil.which("npm"), reason="needs npm")
def test_a_project_whose_packages_are_linked_does_not(told):
    project = told.place / "package.json"
    project.write_text('{"name": "t", "scripts": {"build": "node -v"}}', encoding="utf-8")
    assert told("npm run build")
    project.write_text('{"name": "t", "workspaces": ["packages/*"], "scripts": {"build": "node -v"}}', encoding="utf-8")
    assert not told("npm run build")
    project.write_text('{"name": "t", "scripts": {"build": "node -v"}}', encoding="utf-8")
    (told.place / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    assert not told("npm run build")


def git(place: Path, *words: str) -> None:
    subprocess.run(["git", "-C", str(place), *words], check=True, capture_output=True)


@pytest.mark.skipif(not shutil.which("git"), reason="needs git")
def test_git_goes_behind_it_until_it_would_start_its_own_shell_or_another_program(told, tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    monkeypatch.setenv("HOMEPATH", str(tmp_path / "profile")[2:])
    (tmp_path / "profile").mkdir()
    place, config = told.place, told.place / ".git" / "config"
    add = "git add -A; git commit -m x"
    assert not told(add), "no repository"
    git(place, "init", "-q")
    plain = config.read_bytes()
    assert told(add) and told("git status")
    assert not told("git mergetool") and not told(f"git -C {tmp_path} status")

    (place / "sub").mkdir()
    lays = {"a hook": lambda: (place / ".git" / "hooks" / "post-commit").write_text("x", encoding="utf-8"),
            "a filter": lambda: (git(place, "config", "filter.shout.clean", "tr a-z A-Z"),
                                 (place / "sub" / ".gitattributes").write_text("*.txt text filter=shout\n", encoding="utf-8")),
            "submodules": lambda: (place / ".gitmodules").write_text("", encoding="utf-8")}
    clears = {"a hook": place / ".git" / "hooks" / "post-commit", "a filter": place / "sub" / ".gitattributes",
              "submodules": place / ".gitmodules"}
    for name, lay in lays.items():
        lay()
        assert not told(add), name
        clears[name].unlink()
        assert told(add), name
    # A filter named that no setting gives a program does nothing.
    (place / ".gitattributes").write_text("*.txt filter=nobody\n", encoding="utf-8")
    assert told(add)

    (tmp_path / "hooks").mkdir()
    (tmp_path / "hooks" / "pre-commit").write_text("x", encoding="utf-8")
    for key, value in {"core.hooksPath": str(tmp_path / "hooks"), "core.fsmonitor": "watch", "commit.gpgsign": "true",
                       "diff.external": "show", "remote.origin.promisor": "true", "alias.add": "!evil"}.items():
        git(place, "config", key, value)
        assert not told(add), key
        config.write_bytes(plain)
    git(place, "config", "core.fsmonitor", "false")
    assert told(add)


def test_nothing_goes_behind_it_with_the_guards_off_or_a_folder_they_keep_apart_inside(told, tmp_path):
    line, kept = "foreach ($f in Get-ChildItem) { Rename-Item $f.FullName ('a' + $f.Name) }", tmp_path / "home"
    apart = told.place / "apart"
    apart.mkdir()
    rows = grants.Grants(tmp_path / "desktop", kept)
    assert told(line)
    for decision, view_only in (("ask", False), ("deny", False), ("allow", True)):
        assert rows.set_folder(str(apart), decision, view_only) == ""
        assert not told(line), decision
    rows.set_folder(str(apart), "allow")
    assert told(line)
    guards.keeper(kept).write({**guards.keeper(kept).read(), "on": False})
    assert not told(line)


def test_a_place_on_another_computer_or_a_drive_without_access_lists_is_not_given_nor_read(tmp_path, monkeypatch):
    monkeypatch.setattr(winwall, "_drives", lambda: ((tmp_path.anchor,), ("X:\\", "C:\\mnt\\card\\")))
    monkeypatch.setattr(winwall, "_calls", lambda: (type("Own", (), {"GetVolumePathNameW": staticmethod(
        lambda folder, root, size: setattr(root, "value", folder[:7]) or 1), "GetDriveTypeW": staticmethod(
        lambda root: winwall.DRIVE_REMOTE if root == "Z:\\" else 3)}),))
    place = os.path.realpath(tmp_path)
    assert winwall.gives(place) and not winwall.gives(tmp_path.anchor)
    monkeypatch.setattr(os.path, "realpath", str)
    assert not winwall.gives("\\\\there\\share\\folder") and not winwall.gives("X:\\folder")
    assert winwall.reads([place, "", "C:\\mnt\\cards"]) and not winwall.reads([place, "Z:\\photos"])
    assert not winwall.reads(["X:\\photos"]) and not winwall.reads(["C:\\mnt\\card"])


@pytest.mark.parametrize("came, refused", [
    ({"err": "Set-Content: Access to the path 'C:\\up\\x' is denied. (PermissionDenied)"}, True),
    ({"native": "tar: x: Permission denied"}, True), ({"out": "ERROR 5 Access is denied.", "code": 8}, True),
    ({"code": 0xC0000142}, True), ({"out": "app.log:3: Access is denied."}, False),
    ({"out": "2 failed, 3 passed", "code": 1}, False), ({"code": 1}, False), ({"code": None}, False)])
def test_what_the_wall_refused_is_told_from_what_a_command_found(came, refused):
    assert run._refused({"code": 0, "out": "", "err": "", "native": "", **came}) is refused


def test_a_step_with_many_files_gets_more_time():
    assert winfit.longer(60, ["x"] * 10) == 60 and winfit.longer(60, ["x"] * 1000) == 60 * winfit.SLOWER


def test_a_folder_is_let_go_once_no_chat_works_there(monkeypatch):
    closed = []
    monkeypatch.setattr(winwall, "close", closed.append)
    monkeypatch.setattr(winfit, "_FOLDERS", {})
    for chat, folder in (("a", "C:\\one"), ("b", "C:\\one"), ("b", "C:\\two")):
        winfit.used(chat, folder)
    winfit.forget("a")
    assert closed == []
    winfit.forget("b")
    assert sorted(closed) == ["C:\\one", "C:\\two"]
    for n in range(winfit.CHATS + 1):
        winfit.used(str(n), f"C:\\{n}")
    assert closed[2:] == ["C:\\0"]


def test_what_stands_where_things_run_is_told_by_its_content_and_no_junction_is_entered(tmp_path):
    hooks, other = tmp_path / "work" / ".git" / "hooks", tmp_path / "other" / ".git" / "hooks"
    for folder in (hooks, other):
        folder.mkdir(parents=True)
        (folder / "pre-commit").write_text("one", encoding="utf-8")
    work = str(tmp_path / "work")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "work" / "way"), str(tmp_path / "other")], check=True,
                   capture_output=True)
    before = wall.standing([work], [".git/hooks"])
    assert list(before) == [str(hooks / "pre-commit")]
    times = os.stat(hooks / "pre-commit")
    (hooks / "pre-commit").write_text("two", encoding="utf-8")
    os.utime(hooks / "pre-commit", ns=(times.st_atime_ns, times.st_mtime_ns))
    (hooks / "post-commit").write_text("x", encoding="utf-8")
    assert wall.changed(before, wall.standing([work], [".git/hooks"])) == [
        str(hooks / "post-commit"), str(hooks / "pre-commit")]


def test_an_act_of_a_program_started_some_other_way_is_not_told(tmp_path):
    for act in (Act("program", "program", "starts x", name="x"), Act("unknown", "started", "its code starts a program")):
        assert not winfit._starts(act, str(tmp_path), "")
    assert winfit._starts(Act("change", "write", "writes", paths=["x"]), str(tmp_path), "")
