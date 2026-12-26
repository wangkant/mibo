"""Reading the nodes parse.ps1 hands back: a value or a list, a bound parameter, a switch, a command's name
after aliases and its arguments as plain words."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mibo.shell.paths import Paths


def _items(value) -> list:
    """A field that holds one value or a list, as a list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _bound(node: dict, name: str):
    """The argument bound to the parameter `name`, or None."""
    got = (node.get("bound") or {}).get(name)
    return got.get("el") if isinstance(got, dict) else None


def _switch(node: dict, name: str) -> bool:
    got = (node.get("bound") or {}).get(name)
    return isinstance(got, dict) and str(got.get("cv") or "True").lower() != "false"


def _named(node: dict) -> tuple[str, str, str]:
    """(canonical lowercased name, command type, program path) of a command after aliases."""
    res = node.get("res") or {}
    name = str(res.get("n") or node.get("name") or "")
    return name.lower(), str(res.get("ct") or ""), str(res.get("path") or "")


def _values(node: dict) -> list:
    """A command's arguments; of an option written with its value (-name:value) the value."""
    return [el.get("given") or el if isinstance(el, dict) else el for el in _items(node.get("args"))]


def _plain_args(node: dict, paths: Paths) -> list[str] | None:
    """A command's arguments as written (parameters with their dash), or None when one is computed."""
    args = _args(node, paths)
    return None if None in args else args


def _args(node: dict, paths: Paths) -> list[str | None]:
    """A command's arguments as written, None for each that is computed."""
    out: list[str | None] = []
    for el, value in zip(_items(node.get("args")), _values(node), strict=True):
        option = "-" + str(el.get("v") or "") if isinstance(el, dict) and el.get("k") == "p" else ""
        if option and value is el:
            out.append(option)
            continue
        got = paths.strings(value)
        out += [None] if got is None else [f"{option}:{' '.join(got)}"] if option else got
    return out
