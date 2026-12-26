"""The pet while nobody is at the computer: its window tells the page once that they went and once that they are back,
looking less often meanwhile (window/pet.py); and the page stands at rest until then (petlife.js, vrmview.js), as it does
on a call, whose screen may be shared."""
from __future__ import annotations

import types
from datetime import datetime, timezone

import pytest
from harness import characters
from harness.clock import Clock
from harness.page import measured, needs_webgl2
from harness.vrmfile import kept

from mibo.window import pet
from mibo.window.app import AppWindow

NOON = datetime(2026, 11, 20, 12, tzinfo=timezone.utc).timestamp()


def test_the_page_is_told_once_that_they_went_and_once_that_they_are_back() -> None:
    told: list[str] = []
    window = types.SimpleNamespace(_gone=False, _pet="pet", _tell=lambda view, script: told.append(script))
    steps = [pet.PetWindow._looked_for(window, idle) for idle in (0.0, 200.0, 301.0, 302.0, 4000.0, 1.4, 0.1)]
    assert told == ["window.petAway && petAway()", "window.petBack && petBack()"]
    assert steps == [pet.NEAR_STEP_S] * 2 + [pet.AWAY_STEP_S] * 3 + [pet.NEAR_STEP_S] * 2


def test_the_app_window_still_goes_out_of_sight_and_comes_back(tmp_path) -> None:
    # The window is one object of several classes: what the pet keeps must not take the name of what the window does.
    window = AppWindow("http://127.0.0.1:1/", storage=tmp_path)
    assert [name for name in vars(window) if callable(getattr(AppWindow, name, None))] == []


@pytest.fixture
def awake(app, monkeypatch):
    monkeypatch.setenv("PERSONA_TZ_OFFSET_HOURS", "0")
    Clock(monkeypatch, NOON)
    app.post("/api/look/toured")
    measured(app)
    return app


# The page's timers under the test's clock, and each move and face it takes noted instead of played.
NOTED = """() => {
  window.__done = [];
  window.play = (name) => (__done.push(name), Promise.resolve());
  window.setFace = (name) => __done.push(`face ${name}`);
  liveOn();
}"""


@pytest.mark.browser
def test_the_pet_neither_moves_nor_blinks_until_they_are_back(awake, browser) -> None:
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    p = page.page
    p.wait_for_function("""() => document.getElementById('figure').dataset.figure && !scene
        && document.getAnimations().every((motion) => motion.playState !== 'running')""")
    p.clock.install()
    p.evaluate(NOTED)
    p.clock.run_for(5 * 60_000)
    assert "face shut" in p.evaluate("__done") and [d for d in p.evaluate("__done") if not d.startswith("face")]
    p.evaluate("() => petAway()")
    p.evaluate("() => (window.__done = [])")
    p.clock.run_for(60 * 60_000)
    assert p.evaluate("__done") == []
    p.evaluate("() => petBack()")
    assert p.evaluate("__done") == ["wave"]
    p.clock.run_for(5 * 60_000)
    assert "face shut" in p.evaluate("__done")
    assert page.errors == [] and page.refused == []


@pytest.mark.browser
def test_on_a_call_the_pet_keeps_still_and_goes_on_after_it(awake, browser) -> None:
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    p = page.page
    p.wait_for_function("""() => document.getElementById('figure').dataset.figure && !scene
        && document.getAnimations().every((motion) => motion.playState !== 'running')""")
    p.clock.install()
    p.evaluate(NOTED)
    p.evaluate("() => petCall(true)")
    p.evaluate("() => (window.__done = [])")
    p.clock.run_for(30 * 60_000)
    # Neither by itself nor as the person touches the computer again.
    p.evaluate("() => { petAway(); petBack(); }")
    p.evaluate("() => (window.__done = window.__done.filter((one) => one !== 'face open'))")
    assert p.evaluate("__done") == []
    p.evaluate("() => petCall(false)")
    p.clock.run_for(5 * 60_000)
    assert [d for d in p.evaluate("__done") if not d.startswith("face")]
    assert page.errors == [] and page.refused == []


@pytest.mark.browser
def test_a_chat_under_way_is_shown_again_when_they_are_back(awake, browser) -> None:
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    p = page.page
    p.wait_for_function("() => document.getElementById('figure').dataset.figure && !scene")
    p.evaluate("() => petActivity('searching')")
    p.wait_for_function("() => document.getElementById('pet').dataset.holding === 'magnifier'")
    p.evaluate("() => petAway()")
    p.wait_for_function("() => !document.getElementById('pet').dataset.holding && !scene")
    p.evaluate("() => petBack()")
    p.wait_for_function("() => document.getElementById('pet').dataset.holding === 'magnifier'")
    assert page.errors == [] and page.refused == []


@pytest.mark.browser
def test_the_pet_looks_about_while_a_find_it_was_asked_for_is_on_its_way(awake, browser) -> None:
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420)
    p = page.page
    p.wait_for_function("() => document.getElementById('figure').dataset.figure && !scene")
    waiting = []
    p.route("**/api/feed/next**", lambda route: waiting.append(route))
    p.evaluate("() => void petBring()")
    p.wait_for_function("() => document.getElementById('pet').dataset.holding === 'magnifier'")
    waiting[0].fulfill(json={"item": None})
    p.wait_for_function("() => !document.getElementById('pet').dataset.holding")
    assert page.errors == [] and page.refused == []


# How often the model's canvas is drawn on over the next frames of the page.
DRAWN = """async () => {
  const gl = document.querySelector('#figure canvas').getContext('webgl2');
  let drawn = 0;
  const draw = gl.drawElements, arrays = gl.drawArrays;
  gl.drawElements = function (...how) { drawn++; return draw.apply(this, how); };
  gl.drawArrays = function (...how) { drawn++; return arrays.apply(this, how); };
  for (let n = 0; n < 30; n++) await new Promise(requestAnimationFrame);
  delete gl.drawElements;
  delete gl.drawArrays;
  return drawn;
}"""


@pytest.mark.browser
def test_a_model_of_their_own_is_not_drawn_again_until_they_are_back(awake, browser) -> None:
    characters.own(awake.workspace)
    kept(awake.workspace.desktop)
    page = browser.open(awake, "/pet", bridge=True, width=560, height=420, before="window.__figure = 'custom';")
    p = page.page
    p.wait_for_function("() => document.getElementById('figure').dataset.figure")
    needs_webgl2(page)
    p.locator("#figure canvas.model").wait_for()
    assert p.evaluate(DRAWN) > 0
    p.evaluate("() => petAway()")
    assert p.evaluate(DRAWN) == 0
    # Drawn anew meanwhile, as when a game that hid it ends by itself: still nobody there.
    p.evaluate("() => { window.__old = rig.view; petQuiet(true); petQuiet(false); }")
    p.wait_for_function("() => rig.view && rig.view !== __old")
    assert p.evaluate(DRAWN) == 0
    p.evaluate("() => petBack()")
    assert p.evaluate(DRAWN) > 0
    assert page.errors == [] and page.refused == []
