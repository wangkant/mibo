"""The package keeps its layers, read from the source alone: no module imports a higher unit at the top (the package
itself imports only consoles), the top-level imports form no cycle, the late imports and the importlib reads that
reach up are the known ones and each late one is marked up, and every import inside a function says why it is late
in one true word (`# noqa: PLC0415 <word>`)."""
from __future__ import annotations

import ast
import functools
import io
import re
import sys
import tokenize
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[3] / "mibo"
# Folders directly under mibo/ that hold no Python of the package.
NOT_SOURCE = {"static", "electron"}
# All the package itself imports at its top.
ROOT_TOP = frozenset({"mibo.consoles"})

# The units, lowest first; a unit is the second part of a module's dotted name ("mibo" is the package itself).
ORDER = (
    "mibo", "home", "consoles", "notices", "store", "text", "system", "cues", "model", "toolcounts", "config",
    "guards", "safety", "web", "see", "skills", "shell", "desk", "recall", "feed", "connectors", "engine", "window",
    "ed25519", "updates", "panels", "app", "cli", "snip", "__main__",
)

# Every (importer, imported) pair, without "mibo.", whose late import reaches a higher unit; a new one is a decision.
PINNED = frozenset({
    ("desk.names", "engine.resolve"),
    ("guards", "safety.review"),
    ("model.abilities", "see.profile"),
    ("model.spend", "config.setup_wizard"),
    ("model.turns", "engine.lookups"),
    ("recall.memory", "feed.profile"),
    ("recall.memtool", "feed.profile"),
    ("safety.acting", "recall.person"),
    ("safety.acting", "recall.personview"),
    ("safety.crossing", "engine.resolve"),
    ("safety.crossing", "shell.bashtables"),
    ("safety.crossing", "web.platforms"),
    ("safety.crossing", "web.signin"),
    ("safety.crossing", "web.sites"),
    ("safety.given", "engine.resolve"),
    ("safety.given", "feed.today"),
    ("safety.given", "web.browsed"),
    ("safety.given", "web.ingestion"),
    ("safety.given", "web.platforms"),
    ("safety.given", "web.signin"),
    ("shell.tool", "engine.mcp_offer"),
    ("skills.tool", "engine.catalog"),
    ("store.db", "feed.sources.weights"),
    ("store.db", "model.embeddings"),
    ("store.db", "recall.chatlog"),
    ("store.situation", "feed.profile"),
    ("store.situation", "feed.reactions"),
    ("store.situation", "feed.sources.catalog"),
    ("store.situation", "feed.sources.weights"),
    ("system.win32", "shell.grants"),
    ("web.browsed", "feed.reactions"),
    ("web.signin", "feed.reactions"),
})
# Tables of module names a module reads through importlib, by the table's name; their upcalls are pinned too.
TABLES = {"mibo.guards": "OLDER"}
PINNED_READS = frozenset({
    ("guards", "desk.older"),
    ("guards", "safety.older"),
    ("guards", "shell.older"),
    ("guards", "web.older"),
})

WORDS = ("up", "cycle", "start", "heavy", "patched", "platform")
# Other codes may come before or after PLC0415 (F401 on the pythonnet imports); `start:` reads as start.
MARK = re.compile(r"#\s*noqa:[\w\s,]*?PLC0415(?:[\s,]+[a-z]+\d+)*[\s,]+(" + "|".join(WORDS) + r")\b", re.IGNORECASE)


class Imp:
    """One import statement: where it is, the modules it reaches and its mark."""

    def __init__(self, module: str, node: ast.Import | ast.ImportFrom, late: bool, marks: dict[int, str]):
        self.importer, self.node, self.late = module, node, late
        self.where = f"{_path_of(module)}:{node.lineno}"
        # Ruff reads the mark on the statement's first line only.
        self.word = marks.get(node.lineno)
        self.library = any(_library(name) for name in _named(node))
        self.targets = sorted({target for name in _named(node) for target in _resolve(name, node)})


def _named(node: ast.Import | ast.ImportFrom) -> list[str]:
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    return [f"{node.module}.{alias.name}" for alias in node.names]


def _library(name: str) -> bool:
    """A third-party library, or tkinter: never mibo, never another module of the standard library."""
    top = name.split(".")[0]
    return top != "mibo" and (top not in sys.stdlib_module_names or top == "tkinter")


def _resolve(name: str, node: ast.Import | ast.ImportFrom) -> list[str]:
    """The mibo module a dotted name lands on: `from mibo.x import y` is mibo.x.y when that is a module, else mibo.x."""
    if not (name == "mibo" or name.startswith("mibo.")):
        return []
    if isinstance(node, ast.ImportFrom) and name not in _modules():
        name = name.rpartition(".")[0]
    return [name]


def _path_of(module: str) -> str:
    return _modules()[module].relative_to(PACKAGE.parent).as_posix()


def unit(module: str) -> str:
    return module.split(".")[1] if "." in module else module


def rank(module: str) -> int:
    return ORDER.index(unit(module))


def _short(module: str) -> str:
    return module.removeprefix("mibo.")


@functools.cache
def _modules() -> dict[str, Path]:
    found = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = path.relative_to(PACKAGE.parent).with_suffix("").parts
        if parts[1] not in NOT_SOURCE and "__pycache__" not in parts:
            found[".".join(parts[:-1] if parts[-1] == "__init__" else parts)] = path
    return found


def _marks(source: bytes) -> dict[int, str]:
    marks = {}
    for token in tokenize.tokenize(io.BytesIO(source).readline):
        if token.type == tokenize.COMMENT and (match := MARK.search(token.string)):
            marks[token.start[0]] = match.group(1).lower()
    return marks


def _type_checking(node: ast.AST) -> bool:
    return isinstance(node, ast.If) and ast.unparse(node.test).rpartition(".")[2] == "TYPE_CHECKING"


def _walk(node: ast.AST, late: bool, found: list[tuple[ast.AST, bool]]) -> None:
    """Every import under node, and whether a function holds it; TYPE_CHECKING blocks never run."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.Import, ast.ImportFrom)):
            found.append((child, late))
        elif _type_checking(child):
            _walk(ast.Module(body=child.orelse, type_ignores=[]), late, found)
        else:
            _walk(child, late or isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)), found)


@functools.cache
def imports() -> tuple[Imp, ...]:
    every = []
    for module, path in _modules().items():
        # Bytes, so a BOM or a coding cookie is read as Python reads it.
        source = path.read_bytes()
        found: list[tuple[ast.AST, bool]] = []
        _walk(ast.parse(source, filename=str(path)), False, found)
        marks = _marks(source)
        every += [Imp(module, node, late, marks) for node, late in found]
    return tuple(every)


def _edges_of(imp: Imp) -> list[str]:
    """What hoisting or running the import reaches: each module and each package above it the importer is outside,
    never a package's own children, save the package itself's."""
    reached = []
    for target in imp.targets:
        parts = target.split(".")
        for size in range(2, len(parts) + 1):
            here = ".".join(parts[:size])
            inside = imp.importer == here or imp.importer.startswith(here + ".")
            own = target.startswith(imp.importer + ".") and imp.importer != "mibo"
            if (size == len(parts) or not inside) and not own:
                reached.append(here)
    return [module for module in reached if module != imp.importer and module in _modules()]


@functools.cache
def graph() -> dict[str, frozenset[str]]:
    edges: dict[str, set[str]] = {module: set() for module in _modules()}
    for imp in imports():
        if not imp.late:
            edges[imp.importer].update(_edges_of(imp))
    return {module: frozenset(to) for module, to in edges.items()}


def _reads() -> dict[tuple[str, str], str]:
    """Each (importer, module) pair a table in TABLES names, without "mibo.", and where the table is."""
    found = {}
    for module, table in TABLES.items():
        for node in ast.parse(_modules()[module].read_bytes()).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == table for t in node.targets):
                for name in ast.literal_eval(node.value).values():
                    found[_short(module), _short(name)] = f"{_path_of(module)}:{node.lineno}"
    return found


def _reaches(start: str, goal: str) -> bool:
    seen, todo = {start}, [start]
    while todo:
        for nxt in graph()[todo.pop()]:
            if nxt == goal:
                return True
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return start == goal


def _components() -> list[list[str]]:
    """Tarjan's strongly connected components, without recursion."""
    index, low, stack, on, found, count = {}, {}, [], set(), [], 0
    for root in graph():
        if root in index:
            continue
        work = [(root, iter(sorted(graph()[root])))]
        index[root] = low[root] = count
        count += 1
        stack.append(root)
        on.add(root)
        while work:
            node, children = work[-1]
            for child in children:
                if child not in index:
                    index[child] = low[child] = count
                    count += 1
                    stack.append(child)
                    on.add(child)
                    work.append((child, iter(sorted(graph()[child]))))
                    break
                if child in on:
                    low[node] = min(low[node], index[child])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    part = []
                    while True:
                        member = stack.pop()
                        on.discard(member)
                        part.append(member)
                        if member == node:
                            break
                    found.append(sorted(part))
    return found


def test_every_unit_of_the_package_has_its_place_in_the_order():
    unplaced = sorted({f"{_path_of(module)} ({unit(module)})" for module in _modules() if unit(module) not in ORDER})
    assert unplaced == [], "place these units in ORDER"


def test_no_module_imports_a_higher_unit_at_the_top():
    upward = [f"{imp.where} imports {_short(target)} at the top, above {unit(imp.importer)}"
              for imp in imports() if not imp.late and imp.importer != "mibo"
              for target in _edges_of(imp) if rank(target) > rank(imp.importer)]
    assert upward == [], "import these late, marked up, or move the code to the right unit"


def test_the_package_itself_imports_only_consoles_at_the_top():
    more = [f"{imp.where} imports {_short(target)} at the top" for imp in imports()
            if imp.importer == "mibo" and not imp.late for target in _edges_of(imp) if target not in ROOT_TOP]
    assert more == [], "the package itself imports only consoles at its top: import these where they are used"


def test_the_top_level_imports_form_no_cycle():
    cycles = []
    for part in _components():
        if len(part) > 1:
            closing = [imp.where for imp in imports() if not imp.late and imp.importer in part
                       and set(_edges_of(imp)) & set(part)]
            cycles.append(f"{', '.join(_short(module) for module in part)} through {', '.join(closing)}")
    assert cycles == [], "these modules import each other at the top"


def test_the_late_imports_that_reach_a_higher_unit_are_the_pinned_ones():
    places: dict[tuple[str, str], list[str]] = {}
    for imp in imports():
        for target in imp.targets if imp.late else ():
            if rank(target) > rank(imp.importer):
                places.setdefault((_short(imp.importer), _short(target)), []).append(imp.where)
    new = [f"{where} reaches up to {pair[1]}" for pair in sorted(set(places) - PINNED) for where in places[pair]]
    gone = sorted(f"{importer} -> {imported}" for importer, imported in PINNED - set(places))
    assert new == [], "a new upcall: put the code in its unit, or pin the pair in PINNED"
    assert gone == [], "these pinned upcalls are gone: strike them from PINNED"


def test_the_importlib_reads_that_reach_a_higher_unit_are_the_pinned_ones():
    read = _reads()
    new = [f"{where} names {pair[1]}" for pair, where in sorted(read.items()) if pair not in PINNED_READS]
    gone = sorted(f"{importer} -> {imported}" for importer, imported in PINNED_READS - set(read))
    down = sorted(f"{importer} -> {imported}" for importer, imported in PINNED_READS
                  if rank(f"mibo.{imported}") <= rank(f"mibo.{importer}"))
    assert new == [], "a new upcall through importlib: put the code in its unit, or pin the pair in PINNED_READS"
    assert gone == [], "these pinned reads are gone: strike them from PINNED_READS"
    assert down == [], "these reads reach no higher unit: strike them from PINNED_READS"


def test_every_late_import_that_reaches_a_higher_unit_is_marked_up():
    wrong = [f"{imp.where} {ast.unparse(imp.node)} ({imp.word})" for imp in imports() if imp.late
             and imp.word != "up" and any(rank(target) > rank(imp.importer) for target in imp.targets)]
    assert wrong == [], "these reach a higher unit: mark them up"


def test_every_import_inside_a_function_says_why_it_is_late():
    bare = [f"{imp.where} {ast.unparse(imp.node)}" for imp in imports() if imp.late and imp.word is None]
    assert bare == [], f"mark each `# noqa: PLC0415 <word>`, word one of {', '.join(WORDS)}, or import it at the top"


def test_every_up_mark_imports_a_higher_unit():
    untrue = [f"{imp.where} {ast.unparse(imp.node)}" for imp in imports() if imp.word == "up"
              and not any(rank(target) > rank(imp.importer) for target in imp.targets)]
    assert untrue == [], "these reach no higher unit: import them at the top or give them their true word"


def test_every_cycle_mark_would_close_a_cycle_at_the_top():
    untrue = [f"{imp.where} {ast.unparse(imp.node)}" for imp in imports() if imp.word == "cycle"
              and not any(_reaches(target, imp.importer) for target in _edges_of(imp))]
    assert untrue == [], "nothing these import reaches back at the top: import them at the top"


def test_every_heavy_mark_imports_a_library_and_no_late_word_sits_at_the_top():
    light = [f"{imp.where} {ast.unparse(imp.node)}" for imp in imports() if imp.word == "heavy" and not imp.library]
    top = [f"{imp.where} {ast.unparse(imp.node)} ({imp.word})" for imp in imports()
           if not imp.late and imp.word in ("start", "heavy", "platform")]
    assert light == [], "heavy is for a third-party library or tkinter: give these their true word"
    assert top == [], "these marks say late on an import at the top"
