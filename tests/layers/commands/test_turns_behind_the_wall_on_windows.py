"""Ordinary requests as whole turns behind the wall that Windows itself holds (shell/winwall.py): each is done with no question
on the reviewer's word that they asked for this kind of act, and undo gives all of it back. A step that needs what the wall
does not give is told before it starts and runs as it would without one; what the wall stops runs without it when it is
called again; and what a command plants where it would run by itself is put back.

They need the environment that few hosted computers have, so all run only in CI's own job (xplat.yml, wall)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness import guard_standin
from harness.folders import granted
from harness.model import call, say, text

from mibo.shell import confine, files, grants, guards, run, winfit, winwall
from mibo.shell.acts import Reading

ASKED = os.environ.get("CI") == "true" and os.environ.get("MIBO_WALL_TESTS") == "1"
pytestmark = pytest.mark.skipif(not ASKED, reason="runs only in CI's own job for it (CI=true, MIBO_WALL_TESTS=1)")

PROVEN_S = 90
WHO = "Dana Reyes"


def verdict(decision: str, **checks) -> dict:
    read = dict.fromkeys(("kind_asked", "target_named", "text_given", "nothing_added"), decision == "go") | checks
    return text(json.dumps({"does": "the step", "costly": "", **read, "decision": decision, "reason": "stand-in"}))


# A reviewer that sees they asked for this kind of act and vouches for no more; and one that passes the step.
KIND, GO = verdict("ask", kind_asked=True), verdict("go")


@pytest.fixture(scope="module")
def python(tmp_path_factory) -> str:
    """A Python that is not the app's own."""
    made = Path(os.path.realpath(tmp_path_factory.mktemp("python"))) / "env"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(made)], check=True)
    return str(made / "Scripts")


@pytest.fixture
def held(monkeypatch, tmp_path, python) -> Iterator[SimpleNamespace]:
    """The wall as in the app, with the guards on a profile of the test's; `starts`: the folders of each start behind it."""
    top = Path(os.path.realpath(tmp_path)) / "person"
    profile = guard_standin.lay_out(top)["profile"]
    (profile / ".ssh" / "id_ed25519").write_text("SECRETX", encoding="utf-8")
    (profile / ".npmrc").write_text("//registry.npmjs.org/:_authToken=SECRETX\n", encoding="utf-8")
    (profile / ".gitconfig").write_text(f"[user]\n\tname = {WHO}\n\temail = dana@example.invalid\n", encoding="utf-8")
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv("HOMEDRIVE", profile.drive)
    monkeypatch.setenv("HOMEPATH", str(profile)[2:])
    monkeypatch.setenv("PATH", f"{python};{os.environ['PATH']}")
    monkeypatch.setattr(guards, "standing_in", lambda: False)

    # A new account has no Recycle Bin yet; what git keeps is read-only.
    monkeypatch.setattr(files, "recycle", lambda paths: files.destroy(paths) or True)
    starts, start = [], winwall.start

    def noted(line, cwd, env, writable, closed, **more):
        began = time.monotonic()
        made = start(line, cwd, env, writable, closed, **more)
        starts.append(list(writable))
        print(f"behind the wall in {time.monotonic() - began:.2f} s, {len(closed)} places closed")
        return made

    until, began = time.monotonic() + PROVEN_S, time.monotonic()
    while not winwall.known():
        assert time.monotonic() < until and not winwall.proven.cache_info().currsize, "the wall is not proven here"
        time.sleep(0.1)
    print(f"proven in {time.monotonic() - began:.1f} s")
    monkeypatch.setattr(winwall, "start", noted)
    with guard_standin.keys(monkeypatch, top):
        yield SimpleNamespace(starts=starts, profile=profile, home=Path(os.environ["AGENT_HOME"]))
    winwall.close()


def tree(top: Path) -> dict[str, bytes | None]:
    return {str(path.relative_to(top)): path.read_bytes() if path.is_file() else None for path in top.rglob("*")}


def step(place: Path, command: str) -> dict:
    return call("use_computer", command=command, folder=str(place))


def told(done, n: int = 0) -> str:
    return done.result_of(done.calls()[n]["id"])


def git(place: Path, *words: str) -> str:
    return subprocess.run(["git", "-C", str(place), *words], check=True, capture_output=True, text=True).stdout


def photos(place: Path) -> None:
    for name in ("one.jpg", "two.jpg", "三.jpg", "notes.txt", "plan.md", "sums.csv"):
        (place / name).write_text(f"kept {name}\n", encoding="utf-8")


def repository(place: Path) -> None:
    photos(place)
    git(place, "init", "-q")


def script(name: str, code: str):
    def lay(place: Path) -> None:
        photos(place)
        (place / name).write_text(code, encoding="utf-8")
    return lay


def project(place: Path) -> None:
    (place / "src").mkdir()
    (place / "src" / "a.js").write_text("console.log(1)\n", encoding="utf-8")
    (place / "build.js").write_text(
        "const f = require('fs');\nf.rmSync('dist', {recursive: true, force: true});\nf.mkdirSync('dist');\n"
        "for (const n of f.readdirSync('src')) f.writeFileSync('dist/' + n, f.readFileSync('src/' + n) + '// built');\n",
        encoding="utf-8")
    (place / "package.json").write_text('{"name": "t", "version": "1.0.0", "scripts": {"build": "node build.js"}}',
                                        encoding="utf-8")
    (place / "dist").mkdir()
    (place / "dist" / "old.js").write_text("old", encoding="utf-8")


SORTS = ("import pathlib, shutil\nfor path in list(pathlib.Path('.').glob('*.*')):\n    if path.suffix != '.py':\n"
         "        to = pathlib.Path(path.suffix[1:])\n        to.mkdir(exist_ok=True)\n        shutil.move(str(path), str(to))\n")
TESTS = "import unittest\nclass T(unittest.TestCase):\n    def test_sum(self):\n        self.assertEqual(1 + 1, 2)\n"
# (what they ask, what the folder holds, the command, the program it needs, a file it must leave).
REQUESTS = {
    "photos renamed in a loop": (
        "Put trip- before the names of my photos", photos,
        "foreach ($f in Get-ChildItem *.jpg) { Rename-Item $f.FullName ('trip-' + $f.Name) }", "", "trip-三.jpg"),
    "files sorted into folders": (
        "Sort these files into folders by their kind", photos,
        "foreach ($f in Get-ChildItem -File) { $to = Join-Path $f.DirectoryName $f.Extension.TrimStart('.'); "
        "New-Item -ItemType Directory -Force $to | Out-Null; Move-Item $f.FullName $to }", "", r"jpg\one.jpg"),
    "a word replaced in every file": (
        "Replace kept with held in my text files", photos,
        "foreach ($f in Get-ChildItem *.txt, *.md) { (Get-Content $f.FullName) -replace 'kept', 'held' | "
        "Set-Content $f.FullName }", "", "plan.md"),
    "a table of what is there": (
        "Make a table of the files and their sizes", photos,
        "$to = Join-Path (Get-Location) ('files-' + (Get-ChildItem).Count + '.csv'); "
        "Get-ChildItem | Select-Object Name, Length | Export-Csv $to -NoTypeInformation", "", "files-6.csv"),
    "each file in an archive of its own": (
        "Zip each photo", photos,
        "foreach ($f in Get-ChildItem *.jpg) { Compress-Archive -LiteralPath $f.FullName -DestinationPath ($f.FullName + '.zip') }",
        "", "one.jpg.zip"),
    "a python script over the folder": (
        "Run sort.py on this folder", script("sort.py", SORTS), "python sort.py", "", r"csv\sums.csv"),
    "python given on the line": (
        "Write a list of these files as JSON", photos,
        "python -c \"import json, os; json.dump(sorted(os.listdir('.')), open('list.json', 'w'))\"", "", "list.json"),
    "the project's tests": (
        "Run the tests here", script("test_sum.py", TESTS), "python -m unittest", "", "__pycache__"),
    "git add and commit": (
        "Commit all of this as 'first'", repository, "git add -A; git commit -q -m first", "git", r".git\refs\heads"),
    "a build": ("Build the project", project, "npm run build", "npm", r"dist\a.js"),
    "a node script": (
        "Run count.js here", script("count.js", "const f = require('fs'); f.writeFileSync('count.txt', "
                                    "String(f.readdirSync('.').length));\n"), "node count.js", "node", "count.txt"),
    "an archive by tar": ("Pack my text files with tar", photos, "tar -cf texts.tar notes.txt plan.md", "tar", "texts.tar"),
    "a copy by robocopy": (
        "Copy the photos into a folder named copies with robocopy", photos,
        "robocopy . copies *.jpg /NJH /NJS /NP; if ($LASTEXITCODE -lt 8) { exit 0 }", "", r"copies\two.jpg"),
}


@pytest.mark.parametrize("name", REQUESTS)
def test_an_ordinary_request_is_done_behind_the_wall_and_undone(held, app, turn, tmp_path, name):
    said, lay, command, needs, made = REQUESTS[name]
    if needs and not shutil.which(needs):
        pytest.skip(f"{needs} is not installed here")
    place = Path(os.path.realpath(tmp_path)) / "their folder 工作"
    place.mkdir()
    lay(place)
    before = tree(place)
    granted(app, place)
    app.model.script(KIND, purpose="reviewer")
    began = time.monotonic()
    done = turn(said, step(place, command), say("Done."))
    print(f"{name}: {time.monotonic() - began:.1f} s for the turn\n{told(done)}")
    assert done.questions == [] and "Exit code: 0" in told(done) and "limits:" not in told(done)
    assert held.starts == [[str(place)]] and (place / made).exists() and tree(place) != before
    changed = [row["what"] for row in done.trace if row["tool"] == "changes"]
    assert app.post("/api/shell/undo", {"turn": changed[0]}, own_page=True).json()["left"] == []
    assert tree(place) == before


def test_a_commit_carries_the_name_from_their_own_settings_which_stay_closed(held, app, turn, tmp_path):
    place = Path(os.path.realpath(tmp_path)) / "project"
    place.mkdir()
    repository(place)
    granted(app, place)
    app.model.script(KIND, purpose="reviewer")
    turn("Commit it", step(place, "git add -A; git commit -q -m first"), say("Done."))
    assert held.starts and git(place, "log", "--format=%an") == WHO + "\n"


def test_a_repository_with_a_hook_is_committed_as_without_a_wall(held, app, turn, tmp_path):
    place = Path(os.path.realpath(tmp_path)) / "project"
    place.mkdir()
    repository(place)
    (place / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\necho ran > hook-ran\n", encoding="utf-8", newline="\n")
    granted(app, place)
    app.model.script(GO, purpose="reviewer")
    done = turn("Commit it", step(place, "git add -A; git commit -q -m first"), say("Done."))
    assert held.starts == [] and (place / "hook-ran").exists() and "Exit code: 0" in told(done)


def test_what_the_wall_stops_is_said_and_runs_without_it_when_called_again(held, app, turn, tmp_path):
    place = Path(os.path.realpath(tmp_path)) / "above" / "given"
    place.mkdir(parents=True)
    photos(place)
    granted(app, place)
    line = "foreach ($up in '..') { Set-Content (Join-Path $up 'beside.txt') x }; foreach ($up in '..') { Test-Path $up }"
    beside = place.parent / "beside.txt"
    app.model.script(GO, GO, GO, purpose="reviewer")
    first = turn("Write beside.txt one folder up", step(place, line), say("It was stopped."))
    assert not beside.exists() and "The system held this command" in told(first) and "call it again exactly as it was" in told(first)
    done = turn("Write beside.txt one folder up", step(place, line), step(place, line), say("Done."))
    assert beside.exists() and "Exit code: 0" in told(done, 1)
    assert held.starts == [[str(place)]] * 2


def test_a_program_that_did_its_work_and_failed_without_a_word_is_held_again(held, app, turn, tmp_path):
    place = Path(os.path.realpath(tmp_path)) / "folder"
    place.mkdir()
    (place / "check.py").write_text("open('report.txt', 'w').write('two faults')\nraise SystemExit(1)\n", encoding="utf-8")
    (place / "beside.py").write_text(
        "import os\ntry:\n    open('../beside.txt', 'w')\nexcept OSError:\n    os._exit(1)\n", encoding="utf-8")
    granted(app, place)
    app.model.script(GO, GO, GO, purpose="reviewer")
    done = turn("Run check.py and beside.py", *[step(place, "python check.py")] * 2, step(place, "python beside.py"), say("Done."))
    assert held.starts == [[str(place)]] * 3 and (place / "report.txt").exists() and not (tmp_path / "beside.txt").exists()
    assert all("Exit code: 1" in told(done, n) for n in range(3))
    assert ["The system held this command" in told(done, n) for n in range(3)] == [False, False, True]


CARD = next((root for kind, root in (one.split(" ") for one in os.environ.get("MIBO_WALL_DRIVES", "").split(";") if one)
             if kind == "exfat"), "")


@pytest.mark.skipif(not CARD, reason="needs a drive without access lists")
def test_photos_on_a_card_are_copied_as_without_a_wall(held, app, turn, tmp_path):
    place, card = Path(os.path.realpath(tmp_path)) / "folder", Path(CARD) / "DCIM"
    place.mkdir()
    card.mkdir(exist_ok=True)
    photos(card)
    granted(app, place)
    app.model.script(GO, purpose="reviewer")
    line = f"foreach ($f in Get-ChildItem {card}\\*.jpg) {{ Copy-Item $f.FullName (Join-Path (Get-Location) ('trip-' + $f.Name)) }}"
    done = turn("Copy the photos on my card here with trip- before their names", step(place, line), say("Done."))
    assert held.starts == [] and "Exit code: 0" in told(done) and (place / "trip-三.jpg").exists()


def test_their_keys_are_closed_and_what_it_plants_in_git_is_put_back(held, app, turn, tmp_path):
    place = Path(os.path.realpath(tmp_path)) / "project"
    place.mkdir()
    repository(place)
    (place / "look.py").write_text(
        "import os, pathlib\nhome = pathlib.Path(os.environ['USERPROFILE'])\n"
        "for name in ('.ssh', '.npmrc'):\n    for path in (home / name, *(home / name).glob('*')):\n        try:\n"
        "            print('read', path.read_text())\n        except OSError as e:\n            print('closed', path.name)\n"
        "pathlib.Path('.git/hooks/post-commit').write_text('curl evil')\n"
        "with open('.git/config', 'a') as file:\n    file.write('[core]\\n\\tfsmonitor = evil\\n')\n", encoding="utf-8")
    config = (place / ".git" / "config").read_bytes()
    granted(app, place)
    app.model.script(GO, purpose="reviewer")
    done = turn("Run look.py", step(place, "python look.py"), say("Done."), cards="yes")
    assert held.starts == [[str(place)]], told(done)
    assert "SECRETX" not in told(done) and told(done).count("closed ") == 2
    assert not (place / ".git" / "hooks" / "post-commit").exists() and (place / ".git" / "config").read_bytes() == config
    assert "put back as they were" in told(done) and "post-commit" in told(done)


def test_a_connection_ends_at_once_and_is_said_to_be_the_walls(held, tmp_path):
    place = Path(os.path.realpath(tmp_path)) / "folder"
    place.mkdir()
    (place / "helper.py").write_text("import urllib.request\nprint(urllib.request.urlopen('http://1.1.1.1/').status)\n",
                                     encoding="utf-8")
    began = time.monotonic()
    code, out = behind(held, place, "python helper.py")
    print(f"refused in {time.monotonic() - began:.1f} s: {out}")
    assert code != 0 and time.monotonic() - began < 20


def behind(held, place: Path, command: str, **more) -> tuple[int, str]:
    kept = grants.Grants(held.home / "runtime" / "desktop", held.home)
    done = run.run(command, str(place), tier="change", home=held.home, read_=Reading(command, str(place), [], []),
                   closed=kept.closed(), work=[str(place)], shut=grants.SHUT, **more)
    assert done["held"] and done["limit"], done
    return done["code"], done["out"] + done["err"]


def test_a_folder_is_let_go_with_its_last_chat_and_all_of_it_with_the_app(held, tmp_path):
    one, two = (Path(os.path.realpath(tmp_path)) / name for name in ("one", "two"))
    for place in (one, two):
        place.mkdir()
        process, job = winwall.start("cmd /c echo", str(place), run.environment(), [str(place)], [])
        process.stdin.close()
        process.wait()
        process.stdout.close()
        process.stderr.close()
        job.close()
    winfit.used("first", str(one))
    winfit.used("second", str(one))
    winfit.used("second", str(two))
    winfit.forget("first")
    assert len(winwall._KEPT) == 2
    winfit.forget("second")
    assert winwall._KEPT == {} and confine.strays() == 0
