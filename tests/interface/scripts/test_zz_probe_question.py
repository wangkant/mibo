"""Probe only: the every-question test many times, with what the page holds when two lines say the reply."""
from __future__ import annotations

import importlib.util
import itertools
import json
import os
import time
from pathlib import Path

import pytest
from harness import drawn
from harness.model import call, say

from mibo.window import petchat

_spec = importlib.util.spec_from_file_location("probe_question", Path(__file__).with_name("test_every_question.py"))
q = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(q)
app = q.app
pytestmark = pytest.mark.browser
OUT = Path(os.environ.get("OUT", "."))
SEEN = """(end) => [...document.querySelectorAll("p")].filter((p) => p.textContent.trim() === end).map((p) => {
  const chain = []; for (let n = p; n && n !== document.body; n = n.parentElement) chain.push(n.tagName + "." + [...n.classList].join("."));
  return {chain, html: p.outerHTML.slice(0, 300), shown: p.getClientRects().length > 0}; })"""


@pytest.mark.parametrize("n", range(int(os.environ.get("PROBE_N", "12"))))
def test_question_again(app, model, browser, n):
    whole = browser.open(app, before=q.AT_ONCE, settle=False)
    small = browser.open(app, "/compact", bridge=True, before=q.AT_ONCE, settle=False, width=petchat.SIZE[0],
                         height=petchat.SIZE[1])
    ways = itertools.cycle([(True, "mouse"), (False, "keys"), (True, "keys"), (False, "mouse")])
    for k, (row, (yes, by)) in enumerate(zip(q.ROWS, ways)):
        question = drawn.put(row, q.LANG)
        end = f"Dann nicht {k}." if question["tier"] == "plain" and not yes else f"Antwort {k}."
        model.script(call("settings", do="list", item=str(k)), say(f"Antwort {k}."), *([say(end)] if "nicht" in end else []))
        whole.type(f"Frage {k}")
        for size in (q.WIDE, q.NARROW):
            whole.page.set_viewport_size(size)
            q._stands(whole, question)
        q._stands(small, question)
        here = (whole, small)[k % 2]
        here.page.reload()
        q._stands(here, question)
        q._answered(here, question, yes, by)
        for name, page in (("whole", whole), ("small", small)):
            try:
                page.page.get_by_text(end, exact=True).wait_for()
            except Exception as error:
                seen = [page.page.evaluate(SEEN, end)]
                for _ in range(3):
                    time.sleep(1)
                    seen.append(page.page.evaluate(SEEN, end))
                with (OUT / "question.txt").open("a", encoding="utf-8") as out:
                    out.write(json.dumps({"n": n, "k": k, "page": name, "here": ("whole", "small")[k % 2], "yes": yes,
                                          "by": by, "tier": question["tier"], "error": str(error)[:300], "seen": seen}) + "\n")
                raise
            page.page.locator(".asking").wait_for(state="detached")
        whole.page.locator(".chat-send:not(.stopping)").wait_for()
