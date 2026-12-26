"""The window package itself is empty: a module of it that a start needs alone (start at sign-in, the shortcut) loads
neither the app window nor what the window pulls in."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import mibo

ROOT = Path(mibo.__file__).resolve().parents[1]
WINDOW = ("mibo.web.signin", "webview")
# The only modules of the window package these two may load.
ALONE = ("mibo.window.autostart", "mibo.window.desktopentry", "mibo.window.shortcut")


def test_start_at_sign_in_and_the_shortcut_load_without_the_window() -> None:
    script = (f"import json, sys\nimport mibo.window.autostart, mibo.window.shortcut\n"
              f"print(json.dumps(sorted(n for n in sys.modules if n in {WINDOW!r}\n"
              f"    or n.startswith('mibo.window.') and n not in {ALONE!r})))")
    done = subprocess.run([sys.executable, "-c", script], cwd=ROOT,
                          env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"},
                          capture_output=True, text=True, encoding="utf-8",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == []
