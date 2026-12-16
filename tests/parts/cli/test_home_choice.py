"""`mibo --home H` runs on H: nothing the command line does before it reads --home binds the paths of
another home (store/paths.py computes ROOT once, at import)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import mibo

ROOT = Path(mibo.__file__).resolve().parents[1]

SCRIPT = """
import json, sys, types
from mibo import cli
from mibo.text import i18n, langs
langs.utf8_console()
i18n.lang()
early = "mibo.store.paths" in sys.modules
seen = {}
def main(argv, prog):
    from mibo.store import paths
    seen["root"] = str(paths.ROOT)
    return 0
probe = types.ModuleType("mibo_probe_command")
probe.main = main
sys.modules[probe.__name__] = probe
cli.COMMANDS["probe"] = (probe.__name__, "main", "start.command")
code = cli.main(["--home", sys.argv[1], "probe"])
print(json.dumps({"early": early, "code": code, **seen}))
"""


def test_the_chosen_home_is_the_one_paths_are_bound_to(tmp_path: Path) -> None:
    before, chosen = tmp_path / "before", tmp_path / "chosen"
    before.mkdir()
    chosen.mkdir()
    # A fresh interpreter: this suite's own process bound paths long ago.
    env = {**os.environ, "PYTHONPATH": str(ROOT), "AGENT_HOME": str(before)}
    done = subprocess.run([sys.executable, "-c", SCRIPT, str(chosen)], cwd=ROOT, env=env, capture_output=True,
                          text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120)
    assert done.returncode == 0, done.stderr
    seen = json.loads(done.stdout.strip().splitlines()[-1])
    assert seen["early"] is False
    assert seen["code"] == 0
    assert Path(seen["root"]).resolve() == chosen.resolve()
