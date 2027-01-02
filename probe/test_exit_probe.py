"""Probe: the windowed app asked to exit right as its window shows, as tools/update_e2e.py asks it."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROUNDS = int(os.environ.get("PROBE_ROUNDS", "16"))


def _windows(pid: int) -> int:
    user32 = ctypes.windll.user32
    seen = []

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if owner.value == pid and user32.IsWindowVisible(hwnd) and min(rect.right - rect.left, rect.bottom - rect.top) > 50:
            seen.append(hwnd)
        return True
    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0)
    return len(seen)


def _call(url: str, path: str, payload=None, timeout=30):
    parsed = urlsplit(url)
    token = parse_qs(parsed.fragment)["token"][0]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(f"{parsed.scheme}://{parsed.netloc}{path}",
                                     data=None if payload is None else json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", "X-Mibo-Setup-Token": token})
    with opener.open(request, timeout=timeout) as answer:
        return json.loads(answer.read())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_exit_answers_right_as_the_window_shows(tmp_path):
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "py-spy"], check=False)
    late = []
    for n in range(ROUNDS):
        home = tmp_path / f"h{n}"
        info = home / "runtime" / "desktop" / "welcome.json"
        env = {**os.environ, "AGENT_HOME": str(home), "UPDATE_CHECK_ENABLED": "false", "PYTHONFAULTHANDLER": "1"}
        log = (tmp_path / f"app{n}.log").open("w", encoding="utf-8")
        app = subprocess.Popen([sys.executable, "-m", "mibo", "start", "--home", str(home), "--restart"], env=env,
                               stdout=log, stderr=subprocess.STDOUT)
        t0 = time.monotonic()
        url = ""
        while time.monotonic() - t0 < 90 and not url:
            try:
                url = json.loads(info.read_text(encoding="utf-8")).get("url", "")
            except (OSError, ValueError):
                time.sleep(0.05)
        assert url, f"round {n}: no page"
        while True:
            try:
                _call(url, "/api/runtime", timeout=5)
                break
            except OSError:
                time.sleep(0.05)
        while not _windows(app.pid) and time.monotonic() - t0 < 90:
            time.sleep(0.05)
        shown = time.monotonic() - t0
        delay = (0, 0.1, 0.3, 0.6, 1.0, 2.0, 4.0, 8.0)[n % 8]
        time.sleep(delay)
        asked = time.monotonic()
        try:
            said = _call(url, "/api/exit", {}, timeout=25)
            took = time.monotonic() - asked
        except OSError as error:
            said, took = repr(error), None
            dump = subprocess.run([sys.executable, "-m", "py_spy", "dump", "--pid", str(app.pid), "--locals"],
                                  capture_output=True, text=True)
            if dump.returncode:
                dump = subprocess.run(["py-spy", "dump", "--pid", str(app.pid)], capture_output=True, text=True)
            print(f"=== round {n} HUNG; py-spy:\n{dump.stdout}\n{dump.stderr}", flush=True)
            late.append(n)
        try:
            code = app.wait(timeout=30)
        except subprocess.TimeoutExpired:
            dump = subprocess.run(["py-spy", "dump", "--pid", str(app.pid)], capture_output=True, text=True)
            print(f"=== round {n} did not end; py-spy:\n{dump.stdout}\n{dump.stderr}", flush=True)
            app.kill()
            code = "killed"
            late.append(n)
        log.close()
        print(f"round {n}: window at {shown:.1f}s, +{delay}s, exit said {said} in {took}, ended {code}", flush=True)
        if n in late:
            print((tmp_path / f"app{n}.log").read_text(encoding="utf-8", errors="replace")[-4000:], flush=True)
    assert not late, late
