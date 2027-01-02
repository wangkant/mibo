"""Probe only: the dictation test many times, with what the page shows when it fails."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

from mibo.model import speech

_spec = importlib.util.spec_from_file_location("probe_dictation", Path(__file__).with_name("test_chat_dictation.py"))
d = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(d)
pytestmark = pytest.mark.browser
OUT = Path(os.environ.get("OUT", "."))


@pytest.fixture(autouse=True)
def nothing_installed(monkeypatch):
    monkeypatch.setattr(speech, "installed", lambda: False)


@pytest.mark.parametrize("n", range(int(os.environ.get("PROBE_N", "60"))))
def test_dictation_again(app, model, browser, n):
    typed, heard, then = "Remind me", "to water the plants.", "Remind me to water the plants."
    page = d._chat(app, browser)
    p = page.page
    p.evaluate("""() => { window.phases = []; const node = document.querySelector('.chat-voice');
      new MutationObserver(() => window.phases.push([node.dataset.phase, performance.now() | 0,
        document.querySelector('.chat-input:not([hidden])') && [...document.querySelectorAll('.chat-input')].map(b => b.value)]))
        .observe(node, {attributes: true}); }""")
    box = p.locator(".chat-input:visible")
    box.fill(typed)
    d._recorded(p)
    model.hears(heard)
    p.locator(".chat-mic:visible").click()
    try:
        p.wait_for_function("([box, then]) => box.value === then", arg=[box.element_handle(), then], timeout=10_000)
    except Exception:
        seen = p.evaluate("""() => ({phase: document.querySelector('.chat-voice').dataset.phase, phases: window.phases,
          fetched: window.fetched, values: [...document.querySelectorAll('.chat-input')].map(b => [b.value, b.getClientRects().length]),
          told: [...document.querySelectorAll('.chat-told, .chat-note, [role=status]')].map(e => e.className + ':' + e.textContent),
          active: document.activeElement && document.activeElement.className})""")
        with (OUT / "dictation.txt").open("a", encoding="utf-8") as out:
            out.write(json.dumps({"n": n, "seen": seen, "errors": page.errors, "asked": [
                {k: v for k, v in one.items() if k != "audio"} for one in model.asked("transcription")]}, default=str) + "\n")
        raise
