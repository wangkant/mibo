"""A second `mibo start` while the app runs for the home decides before the app loads: it says where the running page
is and ends, loading neither the window, nor the page's app, nor the engine."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import mibo
from mibo.app import running

ROOT = Path(mibo.__file__).resolve().parents[1]
MARK = "@@second@@"
# The browser only takes notes: a start that ignored --no-browser must not open the developer's.
SCRIPT = f"""\
import json, sys, webbrowser
opened = []
webbrowser.open = lambda url, *a, **k: opened.append(url) or True
from mibo import cli
code = cli.main(["start", "--no-browser"])
heavy = ("mibo.window", "mibo.app.welcome", "mibo.engine", "fastapi", "uvicorn", "webview")
loaded = sorted(n for n in sys.modules if n.startswith(heavy))
print({MARK!r} + json.dumps({{"code": code, "loaded": loaded, "opened": opened}}))
"""


def test_a_second_start_hands_over_without_loading_the_app(tmp_path: Path) -> None:
    url = "http://127.0.0.1:4321/#token=abc"
    info = tmp_path / "runtime" / "desktop" / "welcome.json"
    info.parent.mkdir(parents=True)
    info.write_text(json.dumps({"url": url}), encoding="utf-8")
    # The first start's lock, held from this process as the running app holds it.
    lock = running.take(tmp_path, restart=False)
    assert lock is not None
    # PAGE_PORT is read only by the app (welcome._page_port): a start that wrongly got the lock refuses at once
    # instead of serving until the timeout.
    env = {**os.environ, "AGENT_HOME": str(tmp_path), "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8",
           "PAGE_PORT": "none"}
    try:
        done = subprocess.run([sys.executable, "-c", SCRIPT], cwd=tmp_path, env=env, capture_output=True, text=True,
                              encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
    finally:
        lock.release()
    assert done.returncode == 0, done.stderr
    lines = done.stdout.strip().splitlines()
    seen = json.loads(lines[-1].removeprefix(MARK))
    assert seen == {"code": 0, "loaded": [], "opened": []}
    assert lines[0] == url
