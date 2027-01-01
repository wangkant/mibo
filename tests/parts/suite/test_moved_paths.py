"""Modules move into packages while the floor files (harness/floorfiles.py) stay byte-identical, so the floors'
module paths live on under pytest (harness/moved.py): each is the very module at its new path, in every import
form the floors use and in either import order, and a patch through one path is seen through the other. Nothing
outside the floor files names a moved path, in code or in a string, and the plain strings that look like module
paths (the database file, the logger names) stay as they are."""
from __future__ import annotations

import ast
import functools
import importlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from harness import floorfiles, moved

from mibo import consoles
from mibo.store import db

ROOT = Path(consoles.__file__).parents[1]
PACKAGE = ROOT / "mibo"
# Every (module, name) a floor file reads or patches through a mibo module (floorfiles.scan, recorded).
FLOOR_NAMES: dict[str, list[str]] = json.loads(floorfiles.NAMES.read_text(encoding="utf-8"))
# The logger names in mibo/ as they are: names, never paths, so a move leaves every one alone.
LOGGERS = frozenset({
    "agent", "agent.awake", "agent.db", "agent.quiet", "agent.sources", "agent.storage", "agent.taste", "agent.tools",
    "mibo.cues", "mibo.desk", "mibo.desk.kind", "mibo.foryou", "mibo.installed_browser",
    "mibo.labels", "mibo.profile", "mibo.recommend", "mibo.rules", "mibo.see", "mibo.shell",
    "mibo.skills", "mibo.sources", "mibo.web",
    # The library's own (text/clock.py).
    "tzlocal",
})
ORDERS = ("old first", "new first")
# Some modules the floors read import on Windows alone (other programs' windows); the Windows job reads every one.
WHERE_ALL_IMPORT = pytest.mark.skipif(sys.platform != "win32", reason="some recorded modules import on Windows only")
DOTTED = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+")

# A toy package moved the way mibo's modules move: a module row and a package row.
TOY = r'''
import importlib, importlib.util, sys
from pathlib import Path
from unittest import mock

root, first = Path(sys.argv[1]), sys.argv[2]
files = {"toyroot/__init__.py": "", "toyroot/area/__init__.py": "", "toyroot/area/kit/__init__.py": "",
         "toyroot/area/leaf.py": "VALUE = 1\ndef read():\n    return VALUE\n",
         "toyroot/area/kit/part.py": "NAME = 'part'\n"}
for name, text in files.items():
    (root / name).parent.mkdir(parents=True, exist_ok=True)
    (root / name).write_text(text)
sys.path.insert(0, str(root))
from harness import moved

moved.MOVED.update({"toyroot.leaf": "toyroot.area.leaf", "toyroot.kit": "toyroot.area.kit"})
moved.install()
assert [type(finder) for finder in sys.meta_path].count(moved.Alias) == 1 and type(sys.meta_path[0]) is moved.Alias
if first == "new first":
    import toyroot.area.kit.part
    import toyroot.area.leaf
from toyroot import kit, leaf
from toyroot import leaf as named
import toyroot.leaf
import toyroot.leaf as dotted
from toyroot.leaf import VALUE, read
from toyroot.kit import part
from toyroot.kit.part import NAME
import toyroot.kit.part

new, new_part = sys.modules["toyroot.area.leaf"], sys.modules["toyroot.area.kit.part"]
assert leaf is named is dotted is toyroot.leaf is new is importlib.import_module("toyroot.leaf") is sys.modules["toyroot.leaf"]
assert kit is sys.modules["toyroot.area.kit"] and part is toyroot.kit.part is new_part
assert read is new.read and VALUE == 1 and NAME == "part"
assert (new.__name__, new.__spec__.name, new_part.__spec__.name) == ("toyroot.area.leaf", "toyroot.area.leaf", "toyroot.area.kit.part")
assert importlib.util.find_spec("toyroot.leaf") is new.__spec__
assert {id(m) for m in list(sys.modules.values()) if getattr(m, "__file__", None) == new_part.__file__} == {id(new_part)}
with mock.patch("toyroot.leaf.VALUE", 2):
    assert new.read() == 2
with mock.patch.object(new, "VALUE", 3):
    assert leaf.VALUE == 3 and leaf.read() == 3
assert leaf.VALUE == new.VALUE == 1 and new.read.__globals__ is vars(new)
assert importlib.reload(leaf) is new and new.__spec__.name == "toyroot.area.leaf"
print("held")
'''

# Each row in a fresh interpreter: the floors' own import statements, then patches through either path.
ROWS = r'''
import ast, importlib, inspect, json, sys
from unittest import mock
from harness import moved

first, statements, names = json.loads(sys.stdin.read())
if first == "new first":
    for new in moved.MOVED.values():
        importlib.import_module(new)
for text in statements:
    node, space = ast.parse(text).body[0], {}
    exec(text, space)
    for alias in node.names:
        home, whole = moved.target(node.module, moved.MOVED), moved.target(f"{node.module}.{alias.name}", moved.MOVED)
        if home:
            want = getattr(importlib.import_module(home), alias.name)
        else:
            want = importlib.import_module(whole) if whole else getattr(importlib.import_module(node.module), alias.name)
        assert space[alias.asname or alias.name] is want, text
for old, new_name in moved.MOVED.items():
    new = importlib.import_module(new_name)
    parent, _, last = old.rpartition(".")
    assert importlib.import_module(old) is new is sys.modules[old] is getattr(importlib.import_module(parent), last), old
    assert new.__name__ == new.__spec__.name == new_name, old
    for name in names.get(old, ()):
        kept, stand_in = getattr(new, name), object()
        with mock.patch(f"{old}.{name}", stand_in):
            assert getattr(new, name) is stand_in, (old, name)
        with mock.patch.object(new, name, stand_in):
            assert getattr(sys.modules[old], name) is stand_in, (old, name)
        assert getattr(new, name) is kept, (old, name)
    # Unwrapped: a decorator's wrapper (contextlib's) keeps the module name but not the globals.
    assert all(inspect.unwrap(value).__globals__ is vars(new) for value in vars(new).values()
               if inspect.isfunction(value) and value.__module__ == new_name), old
for old, new_name in moved.MOVED.items():
    assert importlib.reload(importlib.import_module(old)) is sys.modules[new_name], old
print("held")
'''


def _run(script: str, *arguments: str, given: str = "") -> subprocess.CompletedProcess:
    paths = os.pathsep.join((str(ROOT), str(ROOT / "tests")))
    return subprocess.run([sys.executable, "-c", script, *arguments], input=given, capture_output=True, text=True,
                          timeout=120, cwd=ROOT, env={**os.environ, "PYTHONPATH": paths},
                          creationflags=consoles.NO_WINDOW)


def _moved(dotted: str) -> bool:
    return moved.target(dotted, moved.MOVED) is not None


@functools.cache
def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _sources(folder: Path) -> list[Path]:
    return sorted(path for path in folder.rglob("*.py") if "__pycache__" not in path.parts)


def _floor_statements() -> list[str]:
    """Every import statement in the floor files that names a moved path, as they write it."""
    found = {ast.unparse(node) for path in sorted(floorfiles.FILES) if path.suffix == ".py"
             for node in ast.walk(_tree(path))
             if isinstance(node, ast.ImportFrom) and node.module
             and (_moved(node.module) or any(_moved(f"{node.module}.{alias.name}") for alias in node.names))}
    return sorted(found)


def named_paths(tree: ast.Module, module: str, table: dict[str, str]) -> list[int]:
    """The lines where code names a path of the table: an import, or an attribute chain rooted at a name an
    `import mibo...` binds. Strings are never read: "mibo.db" is also the database's file name."""
    package = module.split(".")[:-1]
    bound: dict[str, str] = {}
    lines = []
    for node in ast.walk(tree):
        dotted: list[str] = []
        if isinstance(node, ast.Import):
            dotted = [alias.name for alias in node.names]
            bound.update({alias.asname or alias.name.split(".")[0]: alias.name if alias.asname
                          else alias.name.split(".")[0] for alias in node.names})
        elif isinstance(node, ast.ImportFrom):
            base = ".".join([*package[:len(package) + 1 - node.level], node.module or ""]).strip(".") \
                if node.level else node.module
            dotted = [base, *(f"{base}.{alias.name}" for alias in node.names)]
        if any(moved.target(name, table) for name in dotted):
            lines.append(node.lineno)
    for node in ast.walk(tree):
        chain, inner = [], node
        while isinstance(inner, ast.Attribute):
            chain.insert(0, inner.attr)
            inner = inner.value
        if chain and isinstance(inner, ast.Name) and inner.id in bound \
                and moved.target(".".join([bound[inner.id], *chain]), table):
            lines.append(node.lineno)
    return sorted(set(lines))


def named_strings(tree: ast.Module, table: dict[str, str], kept: frozenset[str]) -> list[tuple[int, str]]:
    """The (line, token) of every string, docstrings aside, holding a dotted token that is a path of the table
    or reaches inside one; a token in `kept` is a plain name that only looks like a path."""
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
            and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    return sorted({(node.lineno, token) for node in ast.walk(tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
                   for token in DOTTED.findall(node.value) if token not in kept
                   and any(token == old or token.startswith(f"{old}.") for old in table)})


def _outside() -> list[Path]:
    """The checkout's code and tests outside the floor files, and outside moved.py, which holds the old paths."""
    return [path for path in (*_sources(PACKAGE), *_sources(ROOT / "tools"), *_sources(ROOT / "packaging"),
                              *_sources(ROOT / "tests"))
            if not floorfiles.holds(path) and path != Path(moved.__file__)]


@pytest.mark.parametrize("first", ORDERS)
def test_a_toy_package_reads_the_same_through_its_moved_paths(first, tmp_path):
    done = _run(TOY, str(tmp_path), first)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "held"


@WHERE_ALL_IMPORT
@pytest.mark.parametrize("first", ORDERS)
def test_every_moved_path_the_floors_import_is_the_module_at_its_new_path(first):
    if not moved.MOVED:
        pytest.skip("no module has moved")
    given = json.dumps([first, _floor_statements(), FLOOR_NAMES])
    done = _run(ROWS, given=given)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "held"


@WHERE_ALL_IMPORT
def test_every_name_a_floor_reads_or_patches_is_there_through_the_path_the_floor_names():
    missing = [f"{module}.{name}" for module, names in FLOOR_NAMES.items()
               for name in names if not hasattr(importlib.import_module(module), name)]
    assert missing == []


def test_the_recorded_floor_names_are_a_fresh_scan_of_the_floor_files():
    assert floorfiles.scan(moved.MOVED) == FLOOR_NAMES, "record again: python tests/harness/floorfiles.py"


def test_the_floor_files_are_the_floors_folder_and_every_test_file_the_manifest_names():
    files = {path.relative_to(ROOT).as_posix() for path in floorfiles.FILES}
    assert "tests/floors/manifest.json" in files and "tests/test_mcp_tools.py" in files
    assert all(path.is_file() for path in floorfiles.FILES), "a node in the manifest names a file that is gone"


def test_no_moved_path_is_left_as_a_file_or_folder():
    # git leaves an ignored __pycache__ behind when a package folder goes; that folder holds nothing.
    left = [old for old in moved.MOVED if ROOT.joinpath(*old.split(".")).with_suffix(".py").exists()
            or any(child.name != "__pycache__" for child in ROOT.joinpath(*old.split(".")).glob("*"))]
    assert left == [], "a package or module at a moved path would take over its children"


def may_name(table: dict[str, str]) -> re.Pattern:
    """What a file that names a path of the table holds: the path as written, or an import that binds its package. The
    AST, slow over a thousand files, decides on those alone."""
    written = "|".join(re.escape(old) for old in table)
    packages = "|".join(sorted({re.escape(old.rpartition(".")[0]) for old in table}))
    return re.compile(rf"\b(?:{written})\b|\bfrom\s+(?:{packages}|\.+[\w.]*)\s+import\b|\bimport\b.*\b(?:{packages})(?:\s+as\b|\s*[,;#]|\s*$)",
                      re.MULTILINE)


def test_nothing_outside_the_floor_files_names_a_moved_path():
    if not moved.MOVED:
        pytest.skip("no module has moved")
    held = may_name(moved.MOVED)
    files = [path for path in _outside() if held.search(path.read_text(encoding="utf-8"))]
    named = [f"{path.relative_to(ROOT).as_posix()}:{line}" for path in files
             for line in named_paths(_tree(path), ".".join(path.relative_to(ROOT).with_suffix("").parts), moved.MOVED)]
    assert named == []
    unwritten = [f"{file}: {text}" for file, text in moved.SITES if text not in (ROOT / file).read_text(encoding="utf-8")]
    assert unwritten == []


def test_no_string_outside_the_floor_files_names_a_moved_path():
    if not moved.MOVED:
        pytest.skip("no module has moved")
    # A string a module path is built from (cli.COMMANDS, import_module) imports under pytest through the finder
    # alone, and fails in the app.
    kept = frozenset({db.FILE, *LOGGERS})
    files = [path for path in _outside() if any(old in path.read_text(encoding="utf-8") for old in moved.MOVED)]
    named = [f"{path.relative_to(ROOT).as_posix()}:{line}: {token}" for path in files
             for line, token in named_strings(_tree(path), moved.MOVED, kept)]
    assert named == []


def test_the_scan_reads_imports_and_attribute_chains_and_never_strings():
    table = {"mibo.oldkit": "mibo.area.oldkit"}
    code = ("import mibo\nfrom mibo import oldkit\nfrom . import oldkit as c\nimport mibo.web as w\n"
            "FILE = 'mibo.oldkit'\nmibo.oldkit.doing\nw.oldkit\nfrom mibo.area import oldkit\n")
    assert named_paths(ast.parse(code), "mibo.page", table) == [2, 3, 6]
    for one in ("from mibo import oldkit", "from . import oldkit", "import mibo.oldkit", "import mibo as m\nm.oldkit",
                "import os, mibo as m\nm.oldkit", "import mibo\nmibo.oldkit.doing", "from mibo.oldkit import doing"):
        assert named_paths(ast.parse(one), "mibo.page", table) and may_name(table).search(one), one


def test_the_string_scan_reads_every_string_but_docstrings_and_kept_names():
    table = {"mibo.oldkit": "mibo.area.oldkit"}
    code = ('"""mibo.oldkit, in words."""\nCOMMANDS = {"kit": ("mibo.oldkit", "main")}\n'
            'def f():\n    """mibo.oldkit.run"""\n    return import_module(f"mibo.oldkit.{name}"), "mibo.oldkitten"\n'
            'patch("mibo.oldkit.FILE")\nLOG = "mibo.oldkit"\n')
    assert named_strings(ast.parse(code), table, frozenset()) == [
        (2, "mibo.oldkit"), (5, "mibo.oldkit"), (6, "mibo.oldkit.FILE"), (7, "mibo.oldkit")]
    assert named_strings(ast.parse(code), table, frozenset({"mibo.oldkit"})) == [(6, "mibo.oldkit.FILE")]


def test_every_folder_of_the_package_holding_code_is_a_package():
    loose = sorted({path.parent.relative_to(ROOT).as_posix() for path in _sources(PACKAGE)
                    if not (path.parent / "__init__.py").is_file()})
    assert loose == [], "the frozen build leaves out a folder without __init__.py"


def test_the_database_file_and_the_logger_names_stay_as_they_are():
    assert db.FILE == "mibo.db"
    calls = [node.args[0] for path in _sources(PACKAGE) for node in ast.walk(_tree(path))
             if isinstance(node, ast.Call) and ast.unparse(node.func).endswith("getLogger")]
    assert all(isinstance(name, ast.Constant) for name in calls), "a logger is named in words, never by __name__"
    assert {name.value for name in calls} == LOGGERS
