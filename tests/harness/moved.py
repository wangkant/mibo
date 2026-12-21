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
    "mibo.agent": "mibo.engine.agent",
    "mibo.agentchats": "mibo.engine.agentchats",
    "mibo.answered": "mibo.safety.answered",
    "mibo.appmap": "mibo.engine.appmap",
    "mibo.asked": "mibo.safety.asked",
    "mibo.browsed": "mibo.web.browsed",
    "mibo.cardwait": "mibo.safety.cardwait",
    "mibo.catalog": "mibo.engine.catalog",
    "mibo.chatlangs": "mibo.text.chatlangs",
    "mibo.chatlog": "mibo.recall.chatlog",
    "mibo.consolidate": "mibo.recall.consolidate",
    "mibo.crossing": "mibo.safety.crossing",
    "mibo.db": "mibo.store.db",
    "mibo.desk.uia": "mibo.system.uia",
    "mibo.desk.win32": "mibo.system.win32",
    "mibo.dm": "mibo.engine.dm",
    "mibo.drafting": "mibo.model.drafting",
    "mibo.endpoints": "mibo.model.endpoints",
    "mibo.given": "mibo.safety.given",
    "mibo.host": "mibo.window",
    "mibo.i18n": "mibo.text.i18n",
    "mibo.ingestion": "mibo.web.ingestion",
    "mibo.installed_browser": "mibo.web.installed_browser",
    "mibo.kepthelpers": "mibo.engine.kepthelpers",
    "mibo.library": "mibo.store.library",
    "mibo.life": "mibo.feed.life",
    "mibo.loop": "mibo.engine.loop",
    "mibo.mcp_client": "mibo.connectors.mcp_client",
    "mibo.mcp_floor": "mibo.connectors.mcp_floor",
    "mibo.mcp_hub": "mibo.connectors.mcp_hub",
    "mibo.mcp_market": "mibo.connectors.mcp_market",
    "mibo.mcp_schema": "mibo.connectors.mcp_schema",
    "mibo.mcp_tools": "mibo.connectors.mcp_tools",
    "mibo.memgate": "mibo.recall.memgate",
    "mibo.memtool": "mibo.recall.memtool",
    "mibo.messages": "mibo.engine.messages",
    "mibo.modelcatalog": "mibo.model.modelcatalog",
    "mibo.openrouter_signin": "mibo.config.openrouter_signin",
    "mibo.pagechat": "mibo.engine.pagechat",
    "mibo.pagefacts": "mibo.web.pagefacts",
    "mibo.panels.feed": "mibo.feed.reactions",
    "mibo.person": "mibo.recall.person",
    "mibo.personview": "mibo.recall.personview",
    "mibo.players": "mibo.web.players",
    "mibo.profile": "mibo.feed.profile",
    "mibo.prompt": "mibo.engine.prompt",
    "mibo.prompts": "mibo.config.prompts",
    "mibo.review": "mibo.safety.review",
    "mibo.rules": "mibo.safety.rules",
    "mibo.runtimes": "mibo.connectors.runtimes",
    "mibo.schedule": "mibo.engine.schedule",
    "mibo.schedule_tool": "mibo.engine.schedule_tool",
    "mibo.search": "mibo.engine.search",
    "mibo.secretstore": "mibo.store.secretstore",
    "mibo.secretwords": "mibo.text.secretwords",
    "mibo.settings": "mibo.config.settings",
    "mibo.settingsfile": "mibo.store.settingsfile",
    "mibo.setup_wizard": "mibo.config.setup_wizard",
    "mibo.shortcut": "mibo.window.shortcut",
    "mibo.signedread": "mibo.window.signedread",
    "mibo.situation": "mibo.store.situation",
    "mibo.sources": "mibo.feed.sources",
    "mibo.spill": "mibo.engine.spill",
    "mibo.standing": "mibo.safety.standing",
    "mibo.storage": "mibo.store.storage",
    "mibo.suggest": "mibo.feed.suggest",
    "mibo.surface": "mibo.engine.surface",
    "mibo.taste": "mibo.feed.taste",
    "mibo.textproc": "mibo.text.textproc",
    "mibo.today": "mibo.feed.today",
    "mibo.tooltrace": "mibo.recall.tooltrace",
    "mibo.turnon": "mibo.engine.turnon",
    "mibo.turns": "mibo.model.turns",
    "mibo.welcome": "mibo.app.welcome",
}

# (file, text) string sites move.py rewrote: each file must hold its new text (code strings run in a
# subprocess, workflow filters).
SITES: tuple[tuple[str, str], ...] = (
    (".github/CONTRIBUTING.md", "`home.py`, `store/paths.py`"),
    (".github/CONTRIBUTING.md", "`system/quiet.py` |"),
    (".github/workflows/ci.yml", "from mibo.engine.agent import Agent"),
    (".github/workflows/window.yml", "- mibo/app/**"),
    (".github/workflows/xplat.yml", "- mibo/connectors/**"),
    (".github/workflows/xplat.yml", "- mibo/window/launch.py\n      - mibo/window/etab.py"),
    (".github/workflows/xplat.yml", "beside system/uia.py"),
    ("mibo/app/welcome.py", "f\"mibo.panels.{name}\""),
    ("mibo/cli.py", "(\"mibo.app.running\", \"main\","),
    ("mibo/config/settings.py", ":class:`mibo.store.settingsfile.Settings`"),
    ("mibo/config/settings.py", ":mod:`mibo.store.config_env`"),
    ("mibo/guards/__init__.py", "\"mind\": \"mibo.safety.older\"}"),
    ("tests/interface/page_chat/test_page_record_and_files.py", "\\nimport mibo.text.langs\\n"),
    ("tests/interface/window/test_start.py", "monkeypatch.setitem(sys.modules, \"mibo.app.welcome\", None)"),
    ("tests/layers/chat/test_turn_lines_order.py", "(\"mibo.engine.mcp_offer\", \"mibo.engine.places\","),
    ("tests/layers/chat/test_turn_lines_order.py", "[\"mibo.engine.mcp_offer.turn_lines\", \"mibo.engine.places.turn_lines\","),
    ("tests/layers/chat/test_turn_lines_order.py", "from mibo.engine import agent"),
    ("tests/layers/chat/test_turn_lines_order.py", "from mibo.engine import agent\nfrom mibo.model import turnctx"),
    ("tests/layers/tool/test_calls_with_no_answer.py", "alone (system/win32.py)\""),
    ("tests/layers/web_operate/test_electron_tab.py", "(mibo.window.etab.ElectronTab)"),
    ("tests/parts/packaging/test_the_engine_imports_without_the_interface.py", "\"mibo.engine.agent\", \"mibo.model.llm\","),
    ("tools/measure/bench/locomo/replay.py", "SCRIPTED = '''\nimport pathlib\nfrom mibo.model import llm"),
    ("tools/measure/bench/locomo/replay.py", "UNASKED = '''\nfrom mibo.store import db"),
    ("tools/measure/bench/mcpmark/run.py", "import sys; from mibo.app import welcome;"),
    ("tools/measure/bench/miniwob/report.py", "act, mibo/engine/surface.py;"),
    ("tools/measure/bench/miniwob/run.py", "(\"engine/loop.py\", \"engine/surface.py\","),
    ("tools/measure/bench/toolchoice/run.py", "# mibo.store.paths binds"),
    ("tools/measure/bench/toolchoice/run.py", "(mibo.engine.agent.Agent)"),
    ("tools/copy_check.py", "\"model/endpoints.py\", \"model/abilities.py\", \"model/spend.py\","),
    ("tools/copy_check.py", "\"safety/review.py\","),
    ("tools/copy_check.py", "\"web/browsed.py\","),
    ("tools/copy_check.py", "\"window/browser.py\","),
    ("tools/measure/firstday.py", "import sys; from mibo.app import welcome;"),
    ("tools/measure/mcp_runtimes_check.py", "import sys; from mibo.app import welcome;"),
    ("tools/measure/mcpbench.py", "import sys; from mibo.app import welcome;"),
    ("tools/measure/memory_life.py", "c.__module__ == \"mibo.engine.agent\""),
    ("tools/measure/memory_life.py", "from mibo.model import llm"),
    ("tools/measure/memory_life.py", "import sys; from mibo.app import welcome;"),
    ("tools/measure/offline.py", "offline.on(); from mibo.app import welcome;"),
    ("tools/measure/recsbench.py", "import sys; from mibo.app import welcome;"),
    ("tools/measure/shell_undo.py", "import sys; from mibo.app import welcome;"),
    ("tools/xplat/cua_check.py", "| system/uia.py\"]"),
    ("tools/xplat/epane_check.py", "mibo.window.etab.ElectronTab."),
    ("tools/xplat/epane_check.py", "through mibo.window.launch:"),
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
