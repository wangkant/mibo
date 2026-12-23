"""What the character's hand does on a page is told to whoever draws its marks (web/pageops.Page.cue, mibo/cues),
and none of it is in the page: a press gives its point and the control's box with its corners, typing the field,
a read the page; the page's document is not changed by a single node or attribute, its picture is the same to the
byte, and the action never waits for the one drawing. The page is the test's own, in the headless browser; the
marks go to a list."""
from __future__ import annotations

import asyncio
import re
import threading
import urllib.parse

import pytest
from harness.wait import until_async

from mibo.store.appfiles import ASSETS
from mibo.web import installed_browser
from mibo.web.opsteps import Steps
from mibo.web.pageops import Page
from mibo.web.tabs import PaneTab

BROWSER = installed_browser.find_browser()
HTML = """<!doctype html><meta charset="utf-8"><title>Marks</title>
<style>body{margin:0;font:16px sans-serif} *:focus{outline:none} input{caret-color:transparent}
#go{position:absolute;left:300px;top:200px;width:120px;height:40px;border:0;border-radius:20px;background:#0f6b4f;color:#fff}
#q{position:absolute;left:40px;top:60px;width:400px;height:36px;border:1px solid #ccc;border-radius:6px;padding:0 8px}
</style><input id="q" aria-label="Search"><button id="go"><span>Add to cart</span></button>
<script>
window.changes = [];
new MutationObserver((all) => { for (const m of all) changes.push(m.type + ':' + m.target.nodeName); })
  .observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
</script>"""
SEEN_JS = """() => ({changes: window.changes, nodes: document.querySelectorAll('*').length,
  html: document.documentElement.outerHTML, value: document.getElementById('q').value})"""


@pytest.fixture(scope="module")
def pane():
    try:
        import playwright  # noqa: F401
    except ImportError as missing:
        pytest.skip(f"no Playwright: {missing}")
    from harness.pane import Pane
    started = Pane.start(BROWSER)
    if started is None:
        pytest.skip("no headless browser")
    yield started
    started.stop()


async def opened(pane) -> tuple[Page, list]:
    """The page open in a tab of its own, looked at once, with its marks going to a list."""
    tab = await asyncio.to_thread(pane.open_tab, "data:text/html," + urllib.parse.quote(HTML))
    page, marks = Page(PaneTab(pane, tab)), []
    page.cues = lambda kind, *at: marks.append((kind, *at))
    await page.state()
    return page, marks


def ref(page: Page, pattern: str) -> int:
    line = next(x for x in page.lines if re.search(pattern, x))
    return int(re.search(r"\[(\d+)\]", line).group(1))


async def told(marks: list, count: int) -> list:
    """The marks, once the threads they were handed to have run."""
    await until_async(lambda: len(marks) >= count, 2, 0.02, f"{count} marks")
    return list(marks)


@pytest.mark.browser
async def test_a_press_tells_its_point_and_the_controls_box_and_leaves_the_page_as_it_was(pane) -> None:
    page, marks = await opened(pane)
    before = await page.tab.evaluate(SEEN_JS)
    shot = await page.cdp("Page.captureScreenshot", format="png")
    line = await page.click(ref(page, r'button "Add to cart"'))
    assert line.startswith("[ok]"), line
    # The middle of the button, and the button's own box and corners (not the span's the press landed on).
    assert await told(marks, 1) == [("click", 360.0, 220.0, [300, 200, 120, 40, 20])]
    after = await page.tab.evaluate(SEEN_JS)
    assert after == before and after["changes"] == [], "not a node, an attribute or a text of the page changed"
    assert (await page.cdp("Page.captureScreenshot", format="png"))["data"] == shot["data"]


@pytest.mark.browser
async def test_typing_tells_the_field_and_a_read_tells_the_page(pane) -> None:
    page, marks = await opened(pane)
    line = await page.type(ref(page, "Search"), "27-inch 4K monitor")
    assert line.startswith("[ok]"), line
    box = [40, 60, 418, 38, 6]
    assert await told(marks, 2) == [("click", 249.0, 79.0, box), ("typing", box)]
    seen = await page.tab.evaluate(SEEN_JS)
    assert seen["value"] == "27-inch 4K monitor" and seen["changes"] == [], "the text went in; nothing else did"
    steps = Steps.__new__(Steps)
    steps.page, steps.tell, steps._said = page, lambda said: None, lambda action: "Reading the page"
    read = await steps._read({"do": "read"})
    assert read["status"] == "ok" and (await told(marks, 3))[2:] == [("reading",)]
    assert (await page.tab.evaluate(SEEN_JS))["changes"] == []


@pytest.mark.browser
async def test_an_action_never_waits_for_the_one_drawing_the_marks(pane) -> None:
    page, _marks = await opened(pane)
    began, let_go = threading.Event(), threading.Event()

    def slow(kind: str, *at) -> None:
        began.set()
        let_go.wait(30)
        raise RuntimeError("the drawing failed")
    page.cues = slow
    try:
        line = await asyncio.wait_for(page.click(ref(page, r'button "Add to cart"')), 20)
        assert line.startswith("[ok]"), line
        assert began.is_set() and not let_go.is_set(), "the press was done while the drawing still hung"
    finally:
        let_go.set()


@pytest.mark.browser
async def test_a_page_nobody_watches_is_told_to_no_one(pane) -> None:
    page, marks = await opened(pane)
    page.cues = None
    assert (await page.click(ref(page, r'button "Add to cart"'))).startswith("[ok]") and marks == []


@pytest.mark.browser
async def test_the_control_a_question_is_about_is_ringed_in_the_colour_of_the_person_s_turn(pane) -> None:
    page, _ = await opened(pane)
    await page.hold_ring(ref(page, r'button "Add to cart"'))
    ring = await page.tab.evaluate("""() => { const node = document.querySelector('[data-pa-ring]'), s = getComputedStyle(node),
      r = node.getBoundingClientRect();
      return [s.borderTopColor, s.borderTopLeftRadius, r.x, r.y, r.width, r.height, s.pointerEvents]; }""")
    turn = re.search(r"--pa-turn: #(\w+);", (ASSETS / "tokens.css").read_text(encoding="utf-8")).group(1)
    # 5 px outside the control, as round as it is.
    assert ring == [f"rgb{tuple(bytes.fromhex(turn))}", "25px", 295, 195, 130, 50, "none"]
    await page.hold_ring(None)
    assert not await page.tab.evaluate("() => Boolean(document.querySelector('[data-pa-ring]'))")
