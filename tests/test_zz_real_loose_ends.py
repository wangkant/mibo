import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("browser", ["edge", "chrome", "firefox"])
def test_real(browser):
    out = os.environ.get("OUT", "out")
    done = subprocess.run([sys.executable, "tools/hostile_moves.py", "--browser", browser, "--out", out, "--only", os.environ.get("ONLY", "97")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    print(done.stdout[-6000:], done.stderr[-3000:])
    assert done.returncode == 0, done.stdout[-3000:]


@pytest.mark.parametrize("browser", ["edge", "chrome"])
def test_probe(browser):
    done = subprocess.run([sys.executable, "tests/zz_probe.py", browser], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    print(done.stdout[-12000:], done.stderr[-4000:])
    assert 0
