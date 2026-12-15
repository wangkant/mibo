"""The floor files, which stay byte-identical: every file under tests/floors and every test file its manifest
names. Also the scan of what they read through mibo modules, recorded in floor_names.json; to record it again,
run `python tests/harness/floorfiles.py` from the checkout."""
from __future__ import annotations

import ast
import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FLOORS = ROOT / "tests" / "floors"
NAMES = Path(__file__).with_name("floor_names.json")


def _nodes(value: object) -> Iterator[str]:
    if isinstance(value, str):
        if "::" in value:
            yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _nodes(item)
    elif isinstance(value, list):
        for item in value:
            yield from _nodes(item)


def files() -> frozenset[Path]:
    manifest = json.loads((FLOORS / "manifest.json").read_text(encoding="utf-8"))
    named = {ROOT / node.split("::")[0] for node in _nodes(manifest)}
    held = {path for path in FLOORS.rglob("*") if path.is_file() and "__pycache__" not in path.parts}
    return frozenset(held | named)


FILES = files()


def holds(path: Path) -> bool:
    return path.resolve() in FILES


def modules() -> set[str]:
    """Every mibo module path in the checkout, packages included."""
    found = set()
    for path in (ROOT / "mibo").rglob("*.py"):
        parts = list(path.relative_to(ROOT).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        found.add(".".join(parts))
    return found


def _bound(scope: ast.AST) -> set[str]:
    """Names a function binds itself: its parameters and every name it assigns."""
    args = scope.args
    names = {arg.arg for arg in (*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg) if arg}
    return names | {node.id for node in ast.walk(scope) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)}


def reads(tree: ast.Module, is_module: Callable[[str], bool]) -> set[tuple[str, str]]:
    """(module, name) pairs code reads or patches through a mibo module it imports, by the path it writes;
    a name a function binds is not the module."""
    held: dict[str, str] = {}
    rooted = False
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] == "mibo":
                    if alias.asname:
                        held[alias.asname] = alias.name
                    else:
                        rooted = True
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module \
                and node.module.split(".")[0] == "mibo":
            for alias in node.names:
                whole = f"{node.module}.{alias.name}"
                if is_module(whole):
                    held[alias.asname or alias.name] = whole
                elif alias.name != "*":
                    found.add((node.module, alias.name))

    def visit(node: ast.AST, local: frozenset[str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            local = local | _bound(node)
        if isinstance(node, ast.Attribute):
            inner, chain = node, []
            while isinstance(inner, ast.Attribute):
                chain.insert(0, inner.attr)
                inner = inner.value
            if isinstance(inner, ast.Name) and inner.id not in local:
                if isinstance(node.value, ast.Name) and node.value.id in held:
                    found.add((held[node.value.id], node.attr))
                elif rooted and inner.id == "mibo":
                    parts = ["mibo", *chain]
                    found.update((".".join(parts[:cut]), parts[cut]) for cut in range(2, len(parts))
                                 if is_module(".".join(parts[:cut])))
        elif isinstance(node, ast.Call) and len(node.args) >= 2 and isinstance(node.args[0], ast.Name) \
                and node.args[0].id in held and node.args[0].id not in local \
                and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
            found.add((held[node.args[0].id], node.args[1].value))
        for child in ast.iter_child_nodes(node):
            visit(child, local)

    visit(tree, frozenset())
    return found


def scan(table: dict[str, str]) -> dict[str, list[str]]:
    """What the floor files read through mibo modules; an old path of the table still counts as a module."""
    from harness import moved

    known = modules()

    def is_module(name: str) -> bool:
        return name in known or moved.target(name, table) in known

    found: set[tuple[str, str]] = set()
    for path in sorted(FILES):
        if path.suffix == ".py":
            found |= reads(ast.parse(path.read_text(encoding="utf-8"), filename=str(path)), is_module)
    names: dict[str, list[str]] = {}
    for module, name in sorted(found):
        names.setdefault(module, []).append(name)
    return names


def record() -> None:
    from harness import moved

    text = json.dumps(scan(moved.MOVED), indent=1, ensure_ascii=False) + "\n"
    NAMES.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tests"))
    record()
