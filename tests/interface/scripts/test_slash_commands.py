"""The composer's "/" menu (slashmenu.js) and a connector's registered sign-in app (setup/tools.js) on the page. Typing
"/" lists the skills and the connectors' prompts (/api/commands), a prompt as /server:prompt with its MCP mark and its
arguments; more letters narrow it, the arrow keys move, Enter puts the command in the box without sending, and Esc puts
the menu away. A connector that signs in with no automatic registration opens its Registered app fold, whose Save
sends the client ID, the secret and the port."""
from __future__ import annotations

import json

import pytest
from harness.page import measured

from mibo.text import i18n

pytestmark = pytest.mark.browser

COMMANDS = {"commands": [
    {"command": "/briefing", "label": "/briefing", "description": "Make the morning briefing.", "kind": "skill",
     "arguments": []},
    {"command": "/mcp__cloud__review", "label": "/cloud:review", "description": "Review a change.", "kind": "mcp",
     "arguments": [{"name": "number", "description": "", "required": True},
                   {"name": "focus", "description": "", "required": False}]}]}
MENU = ".slash-menu:visible"


def test_slash_lists_the_commands_and_enter_puts_one_in_the_box(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en")
    p = page.page
    p.route("**/api/commands", lambda route: route.fulfill(json=COMMANDS))
    box = p.locator(".chat-input:visible")
    box.wait_for()
    box.click()
    box.press_sequentially("/")
    p.locator(MENU).wait_for()
    rows = p.locator(f"{MENU} [role=option]")
    assert rows.count() == 2
    assert rows.nth(1).locator(".slash-name").inner_text() == "/cloud:review"
    assert rows.nth(1).locator(".slash-args").inner_text().strip() == "<number> [focus]"
    assert rows.nth(1).locator(".slash-kind").inner_text() == i18n.t("chat.commandMcp", "en")
    assert box.get_attribute("aria-expanded") == "true" and rows.nth(0).get_attribute("aria-selected") == "true"
    box.press_sequentially("rev")
    assert rows.count() == 1
    box.press("ArrowDown")
    box.press("Enter")
    assert box.input_value() == "/mcp__cloud__review " and p.locator(MENU).count() == 0
    # Nothing was sent: the person adds the arguments and sends it themselves.
    assert p.locator(".me").count() == 0
    box.fill("")
    box.press_sequentially("/b")
    p.locator(MENU).wait_for()
    box.press("Escape")
    assert p.locator(MENU).count() == 0 and box.input_value() == "/b"
    # A word after the command is no longer a name: the menu stays away.
    box.press_sequentially(" today")
    assert p.locator(MENU).count() == 0
    assert page.errors == [] and page.refused == []


def test_a_connector_with_no_registration_opens_its_registered_app_and_saves_it(app, browser):
    app.post("/api/look/toured")
    measured(app)
    app.post("/api/mcp", {"add": json.dumps({"cloud": {"url": "https://cloud.example/mcp", "disabled": True}})})
    view = app.get("/api/mcp").json()
    view["servers"][0].update(state="signin", error="oauth", detail="registration", disabled=False)
    sent = []

    def answer(route) -> None:
        if route.request.method == "POST":
            sent.append(json.loads(route.request.post_data))
        route.fulfill(json=view)

    page = browser.open(app, lang="en", settle=False)
    p = page.page
    p.route("**/api/mcp", answer)
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-tab[data-value=tools]").click()
    p.locator(".setup-section-tools .skm-list [data-server=cloud] .skm-open").click()
    row = p.locator(".setup-section-tools .skm-detail [data-server=cloud]")
    t = lambda key: i18n.t(f"setup_tools.{key}", "en")  # noqa: E731
    assert row.locator(".setup-option-text").first.inner_text().startswith(t("signinEnd.registration"))
    row.get_by_label(t("appClient"), exact=True).fill("my-app")
    row.get_by_label(t("appSecret"), exact=True).fill("s3cret")
    row.get_by_label(t("appPort"), exact=True).fill("8080")
    with p.expect_request(lambda request: request.url.endswith("/api/mcp") and request.method == "POST"):
        row.get_by_label(t("appPort"), exact=True).locator("xpath=ancestor::details[1]").get_by_role(
            "button", name=t("valueSave")).click()
    assert sent[-1] == {"oauth": {"server": "cloud", "client_id": "my-app", "client_secret": "s3cret",
                                  "callback_port": 8080}}
    assert page.errors == [] and page.refused == []
