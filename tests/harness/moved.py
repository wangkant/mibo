"""Old module paths for the floors: the floor files stay byte-identical while modules move into packages,
so under pytest each old dotted path imports as the very module at its new path. Loaded as a plugin by
the root conftest; never shipped, and a subprocess never sees it."""
from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys
from collections.abc import Mapping

# Old path -> new path. An exact row wins; a package row also maps its children by prefix.
# Only the old paths the floor files (harness/floorfiles.py) import, not every moved module.
MOVED: dict[str, str] = {
    "mibo.mcp_client": "mibo.connectors.mcp_client",
    "mibo.mcp_floor": "mibo.connectors.mcp_floor",
    "mibo.mcp_hub": "mibo.connectors.mcp_hub",
    "mibo.mcp_market": "mibo.connectors.mcp_market",
    "mibo.mcp_schema": "mibo.connectors.mcp_schema",
    "mibo.mcp_tools": "mibo.connectors.mcp_tools",
    "mibo.runtimes": "mibo.connectors.runtimes",
}

# (file, text) string sites move.py rewrote: each file must hold its new text (code strings run in a
# subprocess, workflow filters).
SITES: tuple[tuple[str, str], ...] = (
    (".github/workflows/xplat.yml", "- mibo/connectors/**"),
)


def target(name: str, table: Mapping[str, str]) -> str | None:
    """The new path of an old one, or None for a path that did not move."""
    if name in table:
        return table[name]
    cut = name.rfind(".")
    while cut > 0:
        if name[:cut] in table:
            return table[name[:cut]] + name[cut:]
        cut = name.rfind(".", 0, cut)
    return None


class Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self, table: Mapping[str, str]) -> None:
        self.table = table

    def find_spec(self, name, path=None, target_module=None):
        new = target(name, self.table)
        if new is None:
            return None
        real = importlib.import_module(new)
        return importlib.util.spec_from_loader(name, self, is_package=hasattr(real, "__path__"))

    def create_module(self, spec):
        # Never the real module: _init_module_attrs would overwrite its __spec__ with the old name.
        return None

    def exec_module(self, module) -> None:
        # The import system hands back whatever sys.modules holds under the old name once this returns.
        sys.modules[module.__spec__.name] = importlib.import_module(target(module.__spec__.name, self.table))


def install() -> None:
    # First on meta_path, so a package row's children never load twice; idempotent across plugin loads.
    if not any(isinstance(finder, Alias) for finder in sys.meta_path):
        sys.meta_path.insert(0, Alias(MOVED))


install()
