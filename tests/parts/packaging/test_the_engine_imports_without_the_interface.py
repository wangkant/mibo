"""The engine starts without the web framework or the Office preview libraries: they load only where the page is
served or a preview is drawn, so a turn, a command or the app's browser costs none of their import time."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import mibo

ROOT = Path(mibo.__file__).resolve().parents[1]
ENGINE = ("mibo.engine.agent", "mibo.model.llm", "mibo.shell.tool", "mibo.web.operate")
INTERFACE = ("fastapi", "starlette", "openpyxl", "pptx")


def test_the_engine_imports_none_of_the_interface_libraries():
    # A fresh interpreter: this suite's own process has long since loaded them.
    script = (f"import importlib, json, sys\nfor name in {ENGINE!r}: importlib.import_module(name)\n"
              f"print(json.dumps([n for n in {INTERFACE!r} if n in sys.modules]))")
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=env, capture_output=True, text=True,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == []
