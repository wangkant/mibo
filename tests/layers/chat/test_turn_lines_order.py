"""The lines modules add to a turn's context are registered by the engine when it starts, in one order: importing
their modules registers nothing, so the order never depends on which of them some other import loaded first."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from mibo import consoles

ROOT = Path(consoles.__file__).parents[1]

MODULES = ("mibo.engine.mcp_offer", "mibo.engine.places", "mibo.shell.instructions", "mibo.skills.tool")
ORDER = ["mibo.engine.mcp_offer.turn_lines", "mibo.engine.places.turn_lines", "mibo.shell.instructions.turn_lines",
         "mibo.skills.tool.turn_lines"]
# A fresh interpreter: `first` imported before anything else, then the engine started.
SCRIPT = """
import importlib, sys
importlib.import_module(sys.argv[1])
from mibo.engine import agent
from mibo.model import turnctx
names = lambda: [f"{p.__module__}.{p.__name__}" for p in turnctx._PROVIDERS]
imported = names()
agent.add_turn_lines()
agent.add_turn_lines()
print(imported, names())
"""


@pytest.mark.parametrize("first", MODULES)
def test_the_turn_lines_come_in_one_order_whichever_module_is_imported_first(first):
    done = subprocess.run([sys.executable, "-c", SCRIPT, first], capture_output=True, text=True, timeout=120,
                          cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)}, creationflags=consoles.NO_WINDOW)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == f"[] {ORDER}"
