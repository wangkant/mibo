"""The suite keeps its own shape: files in the folder of what they guard, named after behaviour, no
dead definitions, no reaching into the Agent's private methods, and every listed floor test present."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from harness import floorfiles

SUITE = Path(__file__).resolve().parents[2]
FOLDERS = ("layers", "floors", "parts", "interface", "harness")

# The files that stay at the root for good: the floor files import the two stand-ins by their top-level names
# (import mcp_standin, from roam_standin import ...), and test_mcp_tools.py is a floor file floors/manifest.json names.
AT_THE_ROOT = (
    "mcp_standin.py",
    "roam_standin.py",
    "test_mcp_tools.py",
)

# A name is about behaviour, not about when or why it was written: no round, fix, stage or date
# (20261120, 1120) among its words.
FORBIDDEN = re.compile(r"round\d*|fix|fixes|fixed|retired|legacy|old|s\d{1,2}|\d{8}|(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])")
PRIVATE = {"_call_llm", "_chat_dm", "_reply_with_tools"}
SLOW_CAP = 30
# How a wait on the page opens when it is a function: async or not, `function`, `(args) =>` or `arg =>`.
FUNCTION = re.compile(r"\s*(async\s+)?(function\b|\([^()]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)")


def _files() -> list[Path]:
    return sorted(path for path in SUITE.rglob("*.py") if "__pycache__" not in path.parts)


def _laid_out() -> list[Path]:
    """The suite's files under the layout: everything but the files that stay at the root."""
    return [path for path in _files() if path.relative_to(SUITE).as_posix() not in AT_THE_ROOT]


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _called_by_pytest(node: ast.AST) -> bool:
    """A test, a hook or an autouse fixture: pytest calls it without anything naming it."""
    return node.name.startswith(("test_", "Test", "pytest_")) or any(
        "autouse=True" in ast.unparse(decorator) for decorator in node.decorator_list)


def test_every_file_sits_in_the_folder_of_what_it_guards() -> None:
    stray = [path.relative_to(SUITE).as_posix() for path in _laid_out()
             if path.name != "conftest.py" and path.relative_to(SUITE).parts[0] not in FOLDERS]
    assert stray == [], f"put these under {', '.join(FOLDERS)}/"


def test_the_files_waiting_to_move_only_shrink() -> None:
    gone = [name for name in AT_THE_ROOT if not (SUITE / name).is_file()]
    assert gone == [], "strike these from AT_THE_ROOT: they have moved or gone"
    imported = {name.split(".")[0] for path in floorfiles.FILES if path.suffix == ".py"
                for node in ast.walk(_tree(path))
                for name in ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                             else [node.module] if isinstance(node, ast.ImportFrom) and node.module else [])}
    loose = [name for name in AT_THE_ROOT
             if not floorfiles.holds(SUITE / name) and name.removesuffix(".py") not in imported]
    assert loose == [], "no floor file holds these at the root: put them in the layout"


def test_names_say_the_behaviour_and_not_when_it_was_written() -> None:
    named = []
    for path in _laid_out():
        names = [path.stem] + [node.name for node in ast.walk(_tree(path))
                               if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        named += [f"{path.relative_to(SUITE).as_posix()}: {name}" for name in names
                  if any(FORBIDDEN.fullmatch(word.lower()) for word in name.strip("_").split("_"))]
    assert named == [], "name these after the behaviour they guard"


def test_every_function_and_class_the_suite_defines_is_used() -> None:
    used: dict[str, int] = {}
    for path in _files():
        for node in ast.walk(_tree(path)):
            name = (node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute)
                    else node.arg if isinstance(node, ast.arg) else node.value
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) else None)
            for word in [name] if name else ():
                used[word] = used.get(word, 0) + 1
    unused = [f"{path.relative_to(SUITE).as_posix()}: {node.name}"
              for path in _laid_out() for node in _tree(path).body
              if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                  and not _called_by_pytest(node) and not used.get(node.name))]
    assert unused == [], "delete these or use them"


def test_no_test_reaches_into_the_agents_private_methods_or_the_group_bot_helpers() -> None:
    reaching = []
    for path in _laid_out():
        where = path.relative_to(SUITE).as_posix()
        for node in ast.walk(_tree(path)):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                reaching += [f"{where}: imports {module}" for module in modules
                             if module in ("helpers", "tests.helpers")]
            elif isinstance(node, ast.Call) and ast.unparse(node.func).endswith("setattr"):
                strings = [arg.value for arg in node.args
                           if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
                reaching += [f"{where}: replaces {text}" for text in strings
                             if text.rsplit(".", 1)[-1] in PRIVATE]
            elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                reaching += [f"{where}: replaces {target.attr}" for target in targets
                             if isinstance(target, ast.Attribute) and target.attr in PRIVATE]
    assert reaching == [], "enter through the page's API or the model's wire (harness), not the Agent's insides"


def _missing(listed: dict[str, list[str]]) -> list[str]:
    """The listed test ids (a file, or a file and its test) that do not exist."""
    missing = []
    for where, nodes in listed.items():
        for node in nodes:
            file, *names = node.split("[")[0].split("::")
            path = SUITE.parent / file
            scope = _tree(path).body if path.is_file() else []
            for name in names:
                found = [part for part in scope if getattr(part, "name", None) == name]
                scope = found[0].body if found and isinstance(found[0], ast.ClassDef) else found
            if not scope:
                missing.append(f"{where}: {node}")
    return missing


def test_every_floor_test_the_manifest_names_exists() -> None:
    manifest = json.loads((SUITE / "floors" / "manifest.json").read_text(encoding="utf-8"))
    assert _missing(manifest["floors"]) == [],         "a floor test moved or went: change floors/manifest.json in the same change"


def test_every_test_a_guardrail_set_list_names_exists() -> None:
    sets = json.loads((SUITE / "floors" / "manifest.json").read_text(encoding="utf-8"))["sets"]
    listed = {key: sets[key] for key in ("full_only", "lean_only", "once")}
    assert _missing(listed) == [], "a test a set list names moved or went: change its list in the same change"


def test_few_tests_are_marked_slow() -> None:
    slow = 0
    for path in _files():
        tree = _tree(path)
        whole = any(isinstance(node, ast.Assign) and "pytestmark" in ast.unparse(node.targets[0])
                    and "slow" in ast.unparse(node.value) for node in tree.body)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                slow += whole or any("mark.slow" in ast.unparse(d) for d in node.decorator_list)
    assert slow <= SLOW_CAP, f"{slow} tests are marked slow; make some quicker before marking more"


def _takes_tmp(node: ast.AST) -> bool:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return (node.name.startswith("test_") or any("fixture" in ast.unparse(d) for d in node.decorator_list)) and (
            "tmp" in [arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)])
    return (isinstance(node, ast.Call) and ast.unparse(node.func).endswith(("getfixturevalue", "usefixtures"))
            and any(isinstance(arg, ast.Constant) and arg.value == "tmp" for arg in node.args))


def test_only_the_floor_files_take_the_tmp_alias() -> None:
    # The floor files stay byte-identical, so the alias stays for them; one name for the folder everywhere else.
    taking = [f"{path.relative_to(SUITE).as_posix()}:{node.lineno}"
              for path in _files() if not floorfiles.holds(path)
              for node in ast.walk(_tree(path)) if _takes_tmp(node)]
    assert taking == [], "take tmp_path here: the tmp alias is kept for the floor files alone"


def test_a_wait_on_the_page_is_written_as_a_function() -> None:
    # Playwright polls a bare expression through eval, which the page's content policy refuses after the first look:
    # such a wait passes only while the page is quick.
    bare = []
    for path in _files():
        for node in ast.walk(_tree(path)):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "wait_for_function"):
                continue
            first = (node.args or [k.value for k in node.keywords if k.arg == "expression"])[0]
            opening = first.values[0] if isinstance(first, ast.JoinedStr) else first
            written = opening.value if isinstance(opening, ast.Constant) else None
            if not (isinstance(written, str) and FUNCTION.match(written)):
                bare.append(f"{path.relative_to(SUITE).as_posix()}:{node.lineno}")
    assert bare == [], "write the wait as a literal () => ...: a bare expression fails once the page is slow"
