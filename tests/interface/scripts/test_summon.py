"""The small chat as the keys bring it up (compact.js, plus.js) and the shortcut's rows in Settings › General
(setup/device.js): what stands ready to be added is read only by the press that adds it, and the keys pressed in Settings
become the shortcut, or it says why not."""
from __future__ import annotations

import re

import pytest
from harness.model import say
from harness.page import measured

from mibo.text import i18n
from mibo.window import petchat

pytestmark = pytest.mark.browser

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=="
FOCUSED = "() => document.activeElement.matches('.chat-input')"
OFFERS = ".plus-offer:visible"


@pytest.fixture
def small(app, browser):
    """The small chat's page; `facts` is what GET /api/compose finds, `read` what was read, in order."""
    app.post("/api/look/toured")
    measured(app)

    def opened(facts: dict, lang: str = "en", **size):
        page = browser.open(app, "/compact", lang=lang, bridge=True,
                            **(size or {"width": petchat.SIZE[0], "height": petchat.SIZE[1]}))
        page.read = []

        def given(name: str, value: dict):
            def answer(route) -> None:
                page.read.append(name)
                route.fulfill(json=value)
            return answer

        page.page.route(re.compile(r"/api/compose(\?.*)?$"), lambda route: route.fulfill(json=facts))
        page.page.route("**/api/compose/window", given("window", {"picture": PNG}))
        page.page.route("**/api/compose/clipboard", given("clipboard", {"kind": "text", "text": "Low tide at six."}))
        page.page.locator(".chat-input:visible").wait_for()
        return page
    return opened


def _summoned(page, by_keys: bool = True) -> list[str]:
    page.page.evaluate("async (byKeys) => { document.activeElement.blur(); await paCompact.shown(byKeys); }", by_keys)
    page.settle()
    return page.page.locator(OFFERS).all_inner_texts()


def test_what_the_person_had_before_them_stands_ready_and_is_read_by_the_press_that_adds_it(small, model):
    page, words = small({"window": True, "clipboard": "text"}), i18n.words("plus", "en")
    p = page.page
    assert _summoned(page) == [words["window"], words["clipText"]]
    assert p.evaluate(FOCUSED) and page.read == []
    # The keys alone reach it: the last one is a step back from the box.
    p.keyboard.press("Shift+Tab")
    p.keyboard.press("Enter")
    p.wait_for_function("() => document.querySelector('.chat-input').value !== ''")
    assert p.locator(".chat-input:visible").input_value() == "> Low tide at six.\n\n" and page.read == ["clipboard"]
    assert p.evaluate(FOCUSED) and p.locator(OFFERS).all_inner_texts() == [words["window"]]
    p.locator(OFFERS).click()
    p.locator(".chat-tray .att-picture:not(.pa-shimmer)").wait_for()
    assert page.read == ["clipboard", "window"] and p.locator(OFFERS).count() == 0
    assert page.errors == [] and page.missing_words("en") == []


def test_what_was_not_added_goes_with_the_message_and_none_is_offered_beside_the_pet(small, model):
    page = small({"window": True, "clipboard": "picture"})
    assert _summoned(page) == [i18n.words("plus", "en")[key] for key in ("window", "clipPicture")]
    model.script(say("At six."))
    page.type("When is low tide?")
    page.page.get_by_text("At six.").wait_for()
    assert page.page.locator(OFFERS).count() == 0
    assert len(_summoned(page)) == 2 and _summoned(page, by_keys=False) == [] and page.read == []


def test_with_nothing_before_them_the_box_stands_as_it_does(small):
    page = small({"window": False, "clipboard": ""})
    before = page.page.locator(".chat-composer:visible").bounding_box()
    assert _summoned(page) == [] and page.page.locator(".chat-composer:visible").bounding_box() == before


@pytest.fixture
def general(app, browser):
    """Settings › General with the shortcut as `state` has it; `sent` what the page asked for."""
    app.post("/api/look/toured")
    measured(app)

    def opened(state: dict, answer=None, system: str = "Windows NT 10.0; Win64; x64"):
        page = browser.open(app, lang="en", before=(
            f"Object.defineProperty(navigator, 'userAgent', {{ get: () => 'Mozilla/5.0 ({system})' }});"))
        page.sent = []

        def summon(route) -> None:
            if route.request.method == "GET":
                return route.fulfill(json=state)
            page.sent.append(route.request.post_data_json)
            status, body = answer(route.request.post_data_json)
            return route.fulfill(status=status, json=body)

        page.page.route("**/api/summon", summon)
        for button in ("#side-settings", '.setup-nav-item[data-part="device"]'):
            page.page.locator(button).click()
        page.settle()
        # The switch and the keys are under the shortcut's row, which has them at its end.
        page.page.evaluate("document.querySelector('[data-fold=summon]').open = true")
        return page
    return opened


ON = {"available": True, "on": True, "keys": "Ctrl+Alt+Space", "why": ""}


def test_the_keys_pressed_become_the_shortcut(general):
    page = general(ON, lambda change: (200, {**ON, **change}))
    p, row = page.page, page.page.locator('[data-item="summon-keys"]')
    keys = row.get_by_role("button")
    assert keys.inner_text() == "Ctrl + Alt + Space"
    keys.click()
    assert keys.inner_text() == i18n.t("setup_device.summonPress", "en")
    p.keyboard.press("Control+Shift+M")
    p.wait_for_function("() => document.querySelector('[data-item=\"summon-keys\"] button').innerText === 'Ctrl + Shift + M'")
    assert page.sent == [{"keys": "Ctrl+Shift+M"}]
    # Esc leaves it as it is, and Settings open; so does leaving the button.
    keys.click()
    p.keyboard.press("Escape")
    assert keys.inner_text() == "Ctrl + Shift + M" and keys.is_visible()
    keys.press("Space")
    p.keyboard.press("Tab")
    assert keys.inner_text() == "Ctrl + Shift + M" and len(page.sent) == 1
    assert page.errors == [] and page.missing_words("en") == []


def test_a_mac_writes_its_keys_as_a_mac_does_and_takes_command(general):
    page = general({**ON, "keys": "Ctrl+Shift+Space"}, lambda change: (200, {**ON, **change}), system="Macintosh; Intel Mac OS X 10_15_7")
    keys = page.page.locator('[data-item="summon-keys"] button')
    assert keys.inner_text() == "⌃⇧Space"
    keys.click()
    page.page.keyboard.press("Shift+Meta+M")
    page.page.wait_for_function("() => document.querySelector('[data-item=\"summon-keys\"] button').innerText === '⇧⌘M'")
    assert page.sent == [{"keys": "Shift+Cmd+M"}] and page.errors == []


def test_a_shortcut_another_program_has_says_so_and_a_choice_refused_leaves_the_one_before(general):
    page = general({**ON, "why": "taken"}, lambda change: (400, {"error": "summon_invalid"}))
    row, errors = page.page.locator('[data-fold="summon"]'), i18n.words("setup_device", "en")["errors"]
    assert row.get_by_role("alert").inner_text() == errors["summon_taken"]
    row.get_by_role("button").click()
    page.page.keyboard.press("Control+M")
    row.get_by_role("alert").get_by_text(errors["summon_invalid"]).wait_for()
    assert row.get_by_role("button").inner_text() == "Ctrl + Alt + Space" and page.errors == []


def test_turned_off_its_keys_go_and_where_there_can_be_none_neither_row_stands(general):
    page = general(ON, lambda change: (200, {**ON, **change}))
    rows = [page.page.locator(f'[data-item="{name}"]') for name in ("summon", "summon-keys")]
    rows[0].get_by_role("switch").click()
    rows[1].wait_for(state="hidden")
    assert page.sent == [{"on": False}] and rows[0].is_visible()
    away = general({"available": False}, None)
    away.page.locator('[data-item="data"]').wait_for()
    assert not any(away.page.locator(f'[data-item="{name}"]').is_visible() for name in ("summon", "summon-keys"))
