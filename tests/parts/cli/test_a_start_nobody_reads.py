"""A start whose output nobody reads keeps app.log and says a refusal in a dialog; the start after a reset or a restore
of an app opened by Explorer, which has no output of its own, is such a start, and it comes up (welcome.relaunch)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from mibo.app import running, welcome
from mibo.panels import compose
from mibo.text import langs
from mibo.window import app as window

ROOT = Path(__file__).resolve().parents[3]
windows = pytest.mark.skipif(sys.platform != "win32", reason="Windows' standard handles")

# What the next start does first with its output: says where its page is (welcome._serve).
PROBE = """import sys
from pathlib import Path
from mibo.text import langs
said = ["unheard" if langs.unheard() else "heard"]
try:
    print("Mibo is open at http://127.0.0.1:8765/", flush=True)
    said.append("printed")
except OSError as error:
    said.append(f"errno {error.errno}")
Path(sys.argv[1]).write_text(" ".join(said), encoding="utf-8")
"""


def _output(kind: str, tmp_path: Path):
    if kind == "file":
        return (tmp_path / "out.txt").open("w", encoding="utf-8")
    if kind == "nul":
        return open(os.devnull, "w", encoding="utf-8")
    read, write = os.pipe()
    if kind == "pipe nobody reads":
        os.close(read)
    return open(write, "w", encoding="utf-8")


@windows
@pytest.mark.parametrize(("kind", "nobody"), [("pipe nobody reads", True), ("nul", True), ("pipe", False),
                                              ("file", False)])
def test_output_that_reaches_nobody_goes_to_the_log_and_a_dialog(monkeypatch, tmp_path, kind, nobody):
    output = _output(kind, tmp_path)
    said: list[str] = []
    monkeypatch.setattr(window, "alert", said.append)
    monkeypatch.setattr(sys, "stdout", output)
    monkeypatch.setattr(sys, "stderr", output)
    assert langs.unheard() is nobody
    log, refuse = running.output(tmp_path / "desktop")
    assert refuse("Port 80 is in use.") == 1
    assert said == (["Port 80 is in use."] if nobody else [])
    if nobody:
        log.close()
        assert (tmp_path / "desktop" / "app.log").read_text(encoding="utf-8") == "Port 80 is in use.\n"


@pytest.fixture
def no_output(monkeypatch) -> None:
    """This process as Explorer opens a program: no standard output or error (subprocess asks _winapi too)."""
    import _winapi
    given = _winapi.GetStdHandle
    monkeypatch.setattr(_winapi, "GetStdHandle", lambda which: given(which) if which == _winapi.STD_INPUT_HANDLE else None)


@windows
def test_the_start_after_a_reset_of_an_app_explorer_opened_comes_up_and_keeps_its_log(monkeypatch, tmp_path, no_output):
    # 0.6.0: the new start was handed a pipe nobody reads, its first print failed with EINVAL, and nothing of it stayed.
    said, started = tmp_path / "said.txt", []
    popen = subprocess.Popen

    def instead(command, **given):
        given["creationflags"] |= subprocess.CREATE_NO_WINDOW
        started.append(popen([sys.executable, "-c", PROBE, str(said)], **given))

    monkeypatch.setattr(subprocess, "Popen", instead)
    welcome.relaunch(tmp_path, running.parser("mibo start", "en").parse_args([]))
    assert started[0].wait(60) == 0
    assert said.read_text(encoding="utf-8") == "unheard printed"


@windows
def test_the_start_after_a_second_reset_comes_up_too(monkeypatch, tmp_path):
    # The start a reset made holds NUL as its output (consoles.handed_output); its own restart inherits that.
    import _winapi
    import msvcrt
    nul = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 held for the test
    given = _winapi.GetStdHandle
    monkeypatch.setattr(_winapi, "GetStdHandle", lambda which: given(which) if which == _winapi.STD_INPUT_HANDLE
                        else msvcrt.get_osfhandle(nul.fileno()))
    said, started = tmp_path / "said.txt", []
    popen = subprocess.Popen

    def instead(command, **keywords):
        assert "stdout" not in keywords
        keywords["creationflags"] |= subprocess.CREATE_NO_WINDOW
        started.append(popen([sys.executable, "-c", PROBE, str(said)], **keywords))

    monkeypatch.setattr(subprocess, "Popen", instead)
    welcome.relaunch(tmp_path, running.parser("mibo start", "en").parse_args([]))
    assert started[0].wait(60) == 0
    nul.close()
    assert said.read_text(encoding="utf-8") == "unheard printed"


@windows
def test_the_screen_snip_of_an_app_explorer_opened_gets_nul_for_its_output(monkeypatch, no_output):
    given: dict = {}
    monkeypatch.setattr(subprocess, "Popen", lambda command, **keywords: given.update(keywords))
    compose._snipper()
    assert given["stdout"] == given["stderr"] == subprocess.DEVNULL and given["stdin"] == subprocess.PIPE


def test_the_release_resets_and_restores_the_installed_app_opened_as_from_its_icon():
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8"))
    runs = [step.get("run", "") for step in workflow["jobs"]["windows-installer"]["steps"]]
    assert any('tools/reset_e2e.py --mibo "$env:RUNNER_TEMP\\installed\\mibo.exe"' in run for run in runs)
    # As Explorer opens it: ShellExecute hands the app no standard handles.
    assert "os.startfile(program" in (ROOT / "tools" / "reset_e2e.py").read_text(encoding="utf-8")
