"""Settings › General, “Send to phone” (setup/device.js): off until an address of the person's is set, which one
press of “Send a test” does; a topic is offered ready made; what went wrong is said beside it; and once set, the service
is named and another test, the title alone and removing it are there, the address itself never again after a reload."""
from __future__ import annotations

import re

import pytest
from harness.page import measured
from harness.phones import TOKEN, TOPIC
from harness.wait import until
from playwright.sync_api import expect

from mibo.store import secretstore
from mibo.system import phone
from mibo.text import i18n

pytestmark = pytest.mark.browser


def _t(key: str, **slots) -> str:
    return i18n.t(f"setup_device.{key}", "en", **slots)


def _opened(app, browser, **options):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, **options)
    page.page.locator("#side-settings").click()
    page.page.locator(".setup-nav-item[data-part=device]").click()
    page.settle()
    row = page.page.locator("[data-item=phone]")
    row.locator("summary").click()
    return page, row


def test_a_topic_is_offered_and_one_press_sets_the_phone(app, browser, phones):
    page, row = _opened(app, browser)
    expect(row.locator(".setup-fold-value")).to_have_text(i18n.t("setup_privacy.modes.off", "en"))
    field = row.get_by_label(_t("phoneKinds.ntfy.field"))
    # Sixty random bits: as good as a password, and fit to be typed on a phone.
    topic = field.input_value()
    assert re.fullmatch(r"mibo(-[a-z2-7]{4}){3}", topic)
    row.get_by_role("button", name=_t("phoneTest")).click()
    expect(row.get_by_role("status")).to_have_text(_t("phoneSent"))
    expect(row.locator(".setup-fold-value")).to_have_text("ntfy")
    assert phones.taken[0][3]["topic"] == topic and phone.read(app.home)["address"] == topic
    # Until the page is left the topic stands there to be subscribed to, and the keys are on the next control.
    expect(row.get_by_text(f"ntfy · {topic}")).to_be_visible()
    expect(row.get_by_role("button", name=_t("phoneTest"))).to_be_focused()
    page.reload()
    page.page.locator("#side-settings").click()
    page.page.locator(".setup-nav-item[data-part=device]").click()
    page.settle()
    assert topic not in page.page.content() and page.errors == []


def test_in_a_narrow_window_the_field_keeps_its_line_beside_a_long_button(app, browser):
    page, row = _opened(app, browser, lang="ru")
    page.page.set_viewport_size({"width": 400, "height": 820})
    # The window's new width comes a moment later on a Mac.
    box = row.get_by_role("textbox")
    page.page.wait_for_function("(field) => field.getBoundingClientRect().width > 300", arg=box.element_handle())
    field = box.bounding_box()
    assert row.locator(".setup-inline > .setup-button").bounding_box()["y"] > field["y"] + field["height"]
    assert page.errors == []


def test_the_title_alone_another_test_and_removing_it(app, browser, phones):
    phone.keep(app.home, {"service": "telegram", "address": TOKEN, "chat": "4711", "to": "Anna @anna_b"})
    page, row = _opened(app, browser)
    expect(row.get_by_text("Telegram · Anna @anna_b")).to_be_visible()
    expect(row.get_by_text(_t("phoneService"), exact=True)).to_be_hidden()
    row.get_by_role("switch", name=_t("phoneOnly")).press("Space")
    until(lambda: phone.read(app.home).get("titles"), 10, 0.05, "the choice kept")
    row.get_by_role("button", name=_t("phoneTest")).click()
    expect(row.get_by_role("status")).to_have_text(_t("phoneSentTo", to="Anna @anna_b"))
    assert len(phones.taken) == 1
    row.get_by_role("button", name=_t("phoneRemove")).click()
    expect(row.locator(".setup-fold-value")).to_have_text(i18n.t("setup_privacy.modes.off", "en"))
    expect(row.get_by_text(_t("phoneService"), exact=True)).to_be_visible()
    assert secretstore.get(app.home, phone.KEY) == "" and page.errors == []


def test_what_went_wrong_is_said_beside_it_and_nothing_is_set(app, browser, phones):
    page, row = _opened(app, browser)
    row.locator(".setup-segment[data-value=telegram]").click()
    field = row.get_by_label(_t("phoneKinds.telegram.field"))
    expect(field).to_have_value("")
    expect(field).to_have_attribute("type", "password")
    error = row.get_by_role("alert").filter(visible=True)
    field.press("Enter")
    expect(error).to_have_text(_t("errors.phone_invalid"))
    phones.wrote = []
    field.fill(TOKEN)
    field.press("Enter")
    expect(error).to_have_text(_t("errors.phone_no_chat"))
    # What was typed stays for the next try, and a topic is offered again where that service is chosen.
    expect(field).to_have_value(TOKEN)
    row.locator(".setup-segment[data-value=ntfy]").click()
    expect(error).to_have_count(0)
    field = row.get_by_label(_t("phoneKinds.ntfy.field"))
    field.fill(TOPIC)
    phones.answers = [(429, {"code": 42901, "http": 429, "error": "limit reached: too many requests"})]
    row.get_by_role("button", name=_t("phoneTest")).click()
    expect(error).to_have_text(_t("errors.phone_refused", said="limit reached: too many requests"))
    assert phone.read(app.home) == {} and page.errors == []


def test_the_services_of_mainland_china_come_first_in_its_language(app, browser, phones):
    page, row = _opened(app, browser, lang="zh")
    order = row.locator(".setup-segment").evaluate_all("all => all.map((one) => one.dataset.value)")
    assert order == ["wecom", "feishu", "ntfy", "telegram"]
    expect(row.locator(".setup-segment[data-value=wecom]")).to_have_attribute("aria-checked", "true")
    assert page.errors == []
