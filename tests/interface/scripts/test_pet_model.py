"""The pet's page with one's own 3D model (petmodel.js, vrmview.js) in the headless browser: the model is drawn and
the still for its round face reaches the server; its WebGL context is open only while the pet is shown; and a
machine or a file that cannot draw it shows Mibo's figure with no error to the person."""
from __future__ import annotations

import io
import time
from datetime import datetime, timezone

import pytest
from harness.clock import Clock
from harness.page import measured, needs_webgl2
from harness.vrmfile import doc, glb
from PIL import Image

pytestmark = pytest.mark.browser

# Midday where the character lives, so it is awake.
NOON = datetime(2026, 11, 20, 12, tzinfo=timezone.utc).timestamp()
# The quad's colour in the test file (harness/vrmfile.py), as drawn unlit.
COLOUR = (0x5A, 0x8C, 0xC8)
# Every WebGL 2 context the page makes, so a test counts those still open; needs_webgl2's probe is not the page's.
CONTEXTS = """
(() => {
  const made = (window.__contexts = []);
  const get = HTMLCanvasElement.prototype.getContext;
  HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
    const context = get.call(this, kind, ...rest);
    if (kind === "webgl2" && context && !("probe" in this.dataset) && !made.includes(context)) made.push(context);
    return context;
  };
})();
"""
OPEN = "() => window.__contexts.filter((context) => !context.isContextLost()).length"
# Machines that cannot draw it: no WebGL 2 at all; frames that come at under 15 a second.
NO_WEBGL2 = """
HTMLCanvasElement.prototype.getContext = ((get) => function (kind, ...rest) {
  return kind === "webgl2" ? null : get.call(this, kind, ...rest);
})(HTMLCanvasElement.prototype.getContext);
"""
SLOW_FRAMES = """
window.requestAnimationFrame = ((frame) => (step) => frame(() => setTimeout(() => step(performance.now()), 70)))(
  window.requestAnimationFrame.bind(window));
"""


@pytest.fixture
def own(app, monkeypatch):
    """The app past its first run at midday, its own character chosen, its model measured."""
    monkeypatch.setenv("PERSONA_TZ_OFFSET_HOURS", "0")
    Clock(monkeypatch, NOON)
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/character", {"key": "custom", "name": "Mira", "about": "A sleepy ginger cat."})
    return app


def _import(app, data: bytes) -> None:
    assert app.request("POST", "/api/vrm", content=data).status_code == 200


def _pet(browser, app, figure: str = "custom", before: str = ""):
    page = browser.open(app, "/pet", bridge=True, width=560, height=420,
                        before=CONTEXTS + f"window.__figure = {figure!r};" + before)
    # What the browser refused the page by its CSP: the import map, the vendored scripts, the pictures' blobs.
    page.refused_by_policy = []
    page.page.on("console", lambda message: "Content Security Policy" in message.text
                 and page.refused_by_policy.append(message.text))
    page.page.wait_for_function("() => document.getElementById('figure').dataset.figure")
    return page


def _drawn(page) -> int:
    """How many of the figure's pixels are the model's colour, as the page shows them."""
    with Image.open(io.BytesIO(page.page.locator("#figure").screenshot())) as shot:
        return sum(count for count, pixel in shot.convert("RGB").getcolors(1 << 24)
                   if all(abs(a - b) <= 6 for a, b in zip(pixel, COLOUR)))


def _shows_mibo(page) -> None:
    page.page.locator('#figure [data-rig="mibo"]').wait_for()
    assert page.page.locator("#figure canvas").count() == 0
    assert page.page.evaluate(OPEN) == 0


def _face(app, timeout: float = 20) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if app.get("/api/characters").json()["model"]["face"]:
            return True
        time.sleep(0.2)
    return False


def test_a_model_is_drawn_in_the_pets_page_and_the_still_of_its_face_reaches_the_server(own, browser):
    _import(own, glb())
    page = _pet(browser, own)
    needs_webgl2(page)
    page.page.locator("#figure canvas.model").wait_for()
    assert page.page.evaluate(OPEN) == 1
    assert _face(own)
    assert _drawn(page) > 500
    served = own.get("/api/vrm/face.webp")
    with Image.open(io.BytesIO(served.content)) as face:
        assert face.size == (320, 380)
        assert (*COLOUR, 255) in {pixel for _, pixel in face.convert("RGBA").getcolors(1 << 24)}
    assert page.errors == [] and page.refused == [] and page.refused_by_policy == []


def test_its_context_is_open_only_while_the_pet_is_shown_and_closes_for_another_character(own, browser):
    _import(own, glb())
    page = _pet(browser, own, figure="mibo")
    needs_webgl2(page)
    assert page.page.evaluate(OPEN) == 0
    page.page.evaluate("window.__figure = 'custom'; petFigure()")
    page.page.locator("#figure canvas.model").wait_for()
    assert page.page.evaluate(OPEN) == 1
    for away, back in (("petQuiet(true)", "petQuiet(false)"), ("petOff(true)", "petOff(false)")):
        page.page.evaluate(away)
        page.page.wait_for_function(f"() => ({OPEN})() === 0")
        assert page.page.locator("#figure canvas").count() == 0
        page.page.evaluate(back)
        page.page.wait_for_function(f"() => ({OPEN})() === 1")
    page.page.evaluate("window.__figure = 'claude'; petFigure()")
    page.page.wait_for_function("() => document.getElementById('figure').dataset.figure === 'claude'")
    assert page.page.evaluate(OPEN) == 0 and page.page.locator("#figure canvas.model").count() == 0
    assert page.page.evaluate("window.__contexts.length") == 3
    assert page.errors == [] and page.refused == [] and page.refused_by_policy == []


@pytest.mark.parametrize("before", [pytest.param(NO_WEBGL2, id="no-webgl-2"),
                                    pytest.param(SLOW_FRAMES, id="frames-too-slow")])
def test_a_machine_that_cannot_draw_it_shows_mibo_and_no_error(own, browser, before):
    _import(own, glb())
    page = _pet(browser, own, before=before)
    _shows_mibo(page)
    assert page.page.evaluate("document.getElementById('figure').dataset.figure") == "custom"
    assert page.page.locator("#card").is_hidden()
    assert page.errors == [] and page.refused == []
    assert own.get("/api/characters").json()["model"]["face"] is False


def test_a_context_lost_while_it_is_drawn_leaves_mibo_in_its_place(own, browser):
    _import(own, glb())
    page = _pet(browser, own)
    needs_webgl2(page)
    page.page.locator("#figure canvas.model").wait_for()
    page.page.evaluate("document.querySelector('#figure canvas').getContext('webgl2')"
                       ".getExtension('WEBGL_lose_context').loseContext()")
    _shows_mibo(page)
    # Asked for again, it is not tried again while the page lives.
    page.page.evaluate("petFigure()")
    _shows_mibo(page)
    assert page.errors == [] and page.refused == []


def test_a_file_three_vrm_cannot_read_shows_mibo_and_no_error(own, browser):
    built, laid = doc()
    del built["extensions"]["VRMC_vrm"]["humanoid"]
    _import(own, glb(built, laid))
    page = _pet(browser, own)
    _shows_mibo(page)
    assert page.errors == [] and page.refused == []
