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
    "mibo.abilities": "mibo.model.abilities",
    "mibo.acting": "mibo.safety.acting",
    "mibo.answered": "mibo.safety.answered",
    "mibo.asked": "mibo.safety.asked",
    "mibo.browsed": "mibo.web.browsed",
    "mibo.cardwait": "mibo.safety.cardwait",
    "mibo.chatlangs": "mibo.text.chatlangs",
    "mibo.chatlog": "mibo.recall.chatlog",
    "mibo.consolidate": "mibo.recall.consolidate",
    "mibo.crossing": "mibo.safety.crossing",
    "mibo.db": "mibo.store.db",
    "mibo.desk.uia": "mibo.system.uia",
    "mibo.desk.win32": "mibo.system.win32",
    "mibo.drafting": "mibo.model.drafting",
    "mibo.endpoints": "mibo.model.endpoints",
    "mibo.given": "mibo.safety.given",
    "mibo.i18n": "mibo.text.i18n",
    "mibo.ingestion": "mibo.web.ingestion",
    "mibo.installed_browser": "mibo.web.installed_browser",
    "mibo.library": "mibo.store.library",
    "mibo.mcp_client": "mibo.connectors.mcp_client",
    "mibo.mcp_floor": "mibo.connectors.mcp_floor",
    "mibo.mcp_hub": "mibo.connectors.mcp_hub",
    "mibo.mcp_market": "mibo.connectors.mcp_market",
    "mibo.mcp_schema": "mibo.connectors.mcp_schema",
    "mibo.mcp_tools": "mibo.connectors.mcp_tools",
    "mibo.memgate": "mibo.recall.memgate",
    "mibo.memtool": "mibo.recall.memtool",
    "mibo.modelcatalog": "mibo.model.modelcatalog",
    "mibo.openrouter_signin": "mibo.config.openrouter_signin",
    "mibo.pagefacts": "mibo.web.pagefacts",
    "mibo.person": "mibo.recall.person",
    "mibo.personview": "mibo.recall.personview",
    "mibo.players": "mibo.web.players",
    "mibo.prompts": "mibo.config.prompts",
    "mibo.review": "mibo.safety.review",
    "mibo.rules": "mibo.safety.rules",
    "mibo.runtimes": "mibo.connectors.runtimes",
    "mibo.secretstore": "mibo.store.secretstore",
    "mibo.secretwords": "mibo.text.secretwords",
    "mibo.settings": "mibo.config.settings",
    "mibo.settingsfile": "mibo.store.settingsfile",
    "mibo.setup_wizard": "mibo.config.setup_wizard",
    "mibo.situation": "mibo.store.situation",
    "mibo.standing": "mibo.safety.standing",
    "mibo.storage": "mibo.store.storage",
    "mibo.textproc": "mibo.text.textproc",
    "mibo.tooltrace": "mibo.recall.tooltrace",
    "mibo.turns": "mibo.model.turns",
}

# (file, text) string sites move.py rewrote: each file must hold its new text (code strings run in a
# subprocess, workflow filters).
SITES: tuple[tuple[str, str], ...] = (
    (".github/CONTRIBUTING.md", "`home.py`, `store/paths.py`"),
    (".github/CONTRIBUTING.md", "`system/quiet.py` |"),
    (".github/workflows/xplat.yml", "- mibo/connectors/**"),
    (".github/workflows/xplat.yml", "beside system/uia.py"),
    ("mibo/config/settings.py", ":class:`mibo.store.settingsfile.Settings`"),
    ("mibo/config/settings.py", ":mod:`mibo.store.config_env`"),
    ("mibo/guards/__init__.py", "\"mind\": \"mibo.safety.older\"}"),
    ("tests/layers/chat/test_turn_lines_order.py", "from mibo import agent\nfrom mibo.model import turnctx"),
    ("tests/layers/tool/test_calls_with_no_answer.py", "alone (system/win32.py)\""),
    ("tests/parts/packaging/test_the_engine_imports_without_the_interface.py", "\"mibo.agent\", \"mibo.model.llm\","),
    ("tests/test_welcome.py", "\\nimport mibo.text.langs\\n"),
    ("tools/bench/locomo/replay.py", "SCRIPTED = '''\nimport pathlib\nfrom mibo.model import llm"),
    ("tools/bench/locomo/replay.py", "UNASKED = '''\nfrom mibo.store import db"),
    ("tools/bench/toolchoice/run.py", "# mibo.store.paths binds"),
    ("tools/copy_check.py", "\"model/endpoints.py\", \"model/abilities.py\", \"model/spend.py\","),
    ("tools/copy_check.py", "\"safety/review.py\","),
    ("tools/copy_check.py", "\"web/browsed.py\","),
    ("tools/memory_life.py", "from mibo.model import llm"),
    ("tools/xplat/cua_check.py", "| system/uia.py\"]"),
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
