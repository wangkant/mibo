"""Settings › 记忆 (setup/memory.js) against the app: a rewrite the app does not keep, of the 概括 summary or of an
item, is said right under the field it was typed in, in view and tied to the field, with the limit of that field,
and the words typed stay in the field, as Material's text fields and Apple's HIG show what a field did not take. The
section's own line is at its top, out of view once the summary's field is."""
from __future__ import annotations

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser

SECTION = ".setup-section-memory"
HEIGHT = 820
# Enough kept items that the 概括 card starts below the window.
FACTS = ("对芒果过敏", "住在杭州", "养了一只橘猫", "在学吉他", "每周三打羽毛球", "女儿在读小学", "在一家银行工作",  # copy: voice
         "不吃香菜", "周末常去看展", "喜欢爬山", "每天早上跑步", "最近在准备雅思")  # copy: voice


def _refused_in_view(p, field) -> str:
    """The refusal under `field`, once shown: in the window, inside the section and named by the field's aria."""
    line = p.locator(f"{SECTION} .setup-memory-refused:not([hidden])")
    line.wait_for()
    box = line.bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= HEIGHT, box
    assert field.get_attribute("aria-invalid") == "true"
    assert field.get_attribute("aria-describedby") == line.get_attribute("id")
    # The section's line at its top says nothing.
    assert p.locator(f"{SECTION} > .setup-error").is_hidden()
    return line.inner_text()


def test_a_rewrite_not_kept_is_said_under_its_field_with_its_limit_and_keeps_what_was_typed(app, browser):
    app.post("/api/look/toured")
    measured(app)
    for fact in FACTS:
        assert app.post("/api/person/add", {"text": fact}).status_code == 200
    assert app.post("/api/person/talk", {"text": "在准备期末考试。"}).status_code == 200  # copy: voice
    page = browser.open(app, lang="en", height=HEIGHT)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part='memory']").click()
    talk = p.locator(f"{SECTION} .setup-memory-groups:not([data-item])")
    talk.locator(".setup-memory-icon").first.click()
    field = talk.locator("textarea")
    typed = "x" * 601
    field.fill(typed)
    talk.locator(".setup-button-primary").click()
    assert _refused_in_view(p, field) == "Not kept: longer than 600 characters. Shorten it to keep it."
    assert field.input_value() == typed
    # Where the section's own line is, its top, is above the window.
    assert p.locator(SECTION).bounding_box()["y"] < 0

    items = p.locator(f"{SECTION} [data-item='items']")
    items.locator(".setup-memory-icon:not(.setup-memory-forget)").first.click()
    field = items.locator("input.setup-memory-input")
    typed = "y" * 201
    field.fill(typed)
    field.press("Enter")
    assert _refused_in_view(p, field) == "Not kept: longer than 200 characters. Shorten it to keep it."
    assert field.input_value() == typed
    assert page.errors == [] and page.refused == []
