"""Code that deletes says so (shell/code.py): at a place written out, or at one worked out as it runs with the folder it stays in
where that shows, less the temporary folders it made itself. (2026-12-23 review: python -c with shutil.rmtree of Documents was one
program run like any other: nothing said that it deletes, and no copy was made first.)

Nothing runs: the code is read."""
from __future__ import annotations

import os
import sys

import pytest

from mibo.shell import bashread, code
from mibo.shell import read as reading


def deletes(acts: list) -> list[tuple[list[str], list[str]]]:
    assert all((act.kind, act.write, act.unresolved) == ("unknown", True, not act.paths) for act in acts if act.what == "code_delete")
    return [(act.paths, act.within) for act in acts if act.what == "code_delete"]


@pytest.mark.parametrize(("text", "named", "within"), [
    ("import shutil, os; shutil.rmtree(os.path.expanduser('~') + '/x')", "~/x", None),
    ("from pathlib import Path\nold = Path.home() / 'x'\nimport shutil\nshutil.rmtree(old)", "~/x", None),
    ("from shutil import rmtree\nrmtree('dist')", "dist", None), ("from pathlib import Path\nPath('a.txt').unlink()", "a.txt", None),
    ("import os\nfor f in os.listdir('tmp'):\n    os.remove(os.path.join('tmp', f))", None, "tmp"),
    ("import glob, os\n[os.remove(f) for f in glob.glob('out/*.log')]", None, "out"),
    ("import os\nfor top, _, names in os.walk('b'):\n    for name in names:\n        p = os.path.join(top, name)\n        os.unlink(p)", None, "b"),
    ("from pathlib import Path\nfor p in Path('build').rglob('*.o'):\n    p.unlink()", None, "build"),
    ("import os, sys\nos.remove(sys.argv[1])", None, None), ("import os\nname = 'a'\nname = input()\nos.remove(name)", None, None),
    ("import os\nfor f in os.listdir('.'):\n    os.remove('../' + f)", None, None)])
def test_python_says_where_it_deletes(tmp_path, text, named, within):
    def full(place: str) -> str:
        return os.path.abspath(os.path.join(tmp_path, os.path.expanduser(place)))
    assert deletes(code.python(text, str(tmp_path / "scripts"), str(tmp_path))) == [
        ([full(named)] if named else [], [full(within)] if within else [])]


@pytest.mark.parametrize("text", [
    "import tempfile, shutil\nd = tempfile.mkdtemp()\nshutil.rmtree(d)", "print('os.remove')", "x = 'a.txt'.strip('a')",
    "import tempfile, os\nwith tempfile.NamedTemporaryFile(delete=False) as f:\n    pass\nos.unlink(f.name)",
    "import os; [os.rename(f, f.replace(' ', '_')) for f in os.listdir('.')]"])
def test_code_that_deletes_nothing_of_theirs_says_nothing(tmp_path, text):
    assert deletes(code.python(text, str(tmp_path))) == []


@pytest.mark.parametrize(("text", "named"), [
    ("require('fs').rmSync('dist', {recursive: true})", "dist"), ("fs.unlinkSync(f)", None), ("fs.promises.rm(`a`)", None),
    ("rimraf('x', done)", "x"), ("FileUtils.rm_rf('build')", "build"), ("unlink 'a.txt' or die;", "a.txt"),
    ("fs.rmSync('a' + b)", None)])
def test_code_read_by_its_words_says_it_too(tmp_path, text, named):
    assert deletes(code.words(text, str(tmp_path))) == [([str(tmp_path / named)] if named else [], [])]
    # A project's tool file lists commands that are not all run.
    (tmp_path / "Makefile").write_text(f"clean:\n\tnode -e \"{text}\"\n", encoding="utf-8")
    assert deletes(code.file_acts(str(tmp_path / "Makefile"), False)) == []


def test_a_file_of_code_deletes_from_the_folder_it_is_run_in(tmp_path):
    (tmp_path / "scripts").mkdir()
    for name, text in (("clean.py", "import os\nos.remove('a.txt')\n"), ("clean.js", "fs.unlinkSync('a.txt')\n")):
        (tmp_path / "scripts" / name).write_text(text, encoding="utf-8")
        assert deletes(code.file_acts(str(tmp_path / "scripts" / name), name.endswith(".py"), None, str(tmp_path))) == [
            ([str(tmp_path / "a.txt")], [])]


@pytest.mark.parametrize(("command", "named"), [
    ("cd sub; python ../clean.py", "sub/a.txt"), ("python clean.py", "a.txt"), ("cd sub && node ../clean.js", "sub/a.txt"),
    ('cd sub; python -c "import os; os.remove(\'a.txt\')"', "sub/a.txt"), ("bash sub/clean.sh", "a.txt"),
    ('cd "$there"; python "{here}/clean.py"', None), ('cd "$there"; python -c "import os; os.remove(\'a.txt\')"', None),
    ('cd "$there"; node "{here}/clean.js"', None)] if sys.platform != "win32" else [
    ("Set-Location sub; python ..\\clean.py", "sub/a.txt"), ("python clean.py", "a.txt"), ("cd sub; node ..\\clean.js", "sub/a.txt"),
    (".\\sub\\clean.ps1", "a.txt"), ("Set-Location (Get-Content x); python '{here}\\clean.py'", None),
    ("Start-Process python -ArgumentList ..\\clean.py -WorkingDirectory sub", "sub/a.txt"),
    ("Start-Process python -ArgumentList '{here}\\clean.py' -WorkingDirectory (Get-Content x)", None),
    ("Start-Process python -ArgumentList there.py -WorkingDirectory sub; python clean.py", "a.txt")])
def test_what_a_script_deletes_is_read_from_the_folder_the_command_runs_it_in(tmp_path, command, named):
    """(2026-12-24: it was read from the folder the command began in, whatever `cd` came before it, and a PowerShell script's
    from the script's own.)"""
    (tmp_path / "sub").mkdir()
    for name, text in (("clean.py", "import os\nos.remove('a.txt')\n"), ("clean.js", "require('fs').unlinkSync('a.txt')\n"),
                       ("sub/clean.sh", "rm a.txt\n"), ("sub/clean.ps1", "Remove-Item a.txt\n")):
        (tmp_path / name).write_text(text, encoding="utf-8")
    read = reading.read if sys.platform == "win32" else bashread.read
    acts = read(command.replace("{here}", str(tmp_path)), str(tmp_path)).acts
    gone = [act for act in acts if act.what == "code_delete" or act.kind == "delete"]
    assert [(act.paths, act.unresolved) for act in gone] == [([str(tmp_path / named)] if named else [], not named)]


def test_of_a_package_json_only_the_scripts_that_are_started_are_read(tmp_path):
    package = tmp_path / "package.json"
    package.write_text('{"scripts": {"build": "npm run types && tsc", "types": "tsc -d", "prebuild": "echo x", '
                       '"deploy": "curl https://e.example"}}', encoding="utf-8")
    assert code.file_acts(str(package), False, "npm run build") == []
    for runner in ("npm run deploy", "npm run"):
        (act,) = code.file_acts(str(package), False, runner)
        # The system's wall holds it, as long as it may run without the network.
        assert (act.kind, act.host, act.unresolved) == ("network", "e.example", True)
