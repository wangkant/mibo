"""Settings (setup.js and its sections) from the keyboard and read aloud: a key that walks a list or a group of choices
changes nothing until Enter, Space or a press chooses; a control in use keeps the keys while its change is saved and
after; a link into Settings leads the keys to the section it opened; and the results of the two checks are said."""
from __future__ import annotations

import re

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.text import i18n

pytestmark = pytest.mark.browser

AT = "() => { const at = document.activeElement; return at.dataset.value || at.id || at.className || at.tagName; }"


def opened(app, browser, part: str, **options):
    """The section open, and what is sent from then on, each as its path and its body."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, settle=False, **options)
    page.page.locator("#side-settings").click()
    page.page.locator(f".setup-nav-item[data-part={part}]").click()
    page.settle()
    page.held()
    sent = []
    page.page.on("request", lambda one: one.method == "POST" and sent.append((one.url.split("/api/")[1], one.post_data_json)))
    return page, page.page, sent


def test_the_arrows_walk_the_languages_and_enter_takes_one_with_the_keys_still_on_the_list(app, browser):
    page, p, sent = opened(app, browser, "language")
    here = p.locator(".setup-section-language .setup-choice[aria-checked=true]")
    expect(here).to_have_attribute("data-value", "en")
    # One Tab stop for the whole group, where the choice is.
    assert p.locator(".setup-section-language .setup-choice[tabindex='0']").count() == 1
    here.focus()
    for key in ("ArrowDown", "ArrowRight", "End", "Home", "ArrowUp"):
        p.keyboard.press(key)
        assert p.evaluate(AT) != "en" or key == "Home", key
    expect(here).to_have_attribute("data-value", "en")
    assert sent == []
    p.locator(".setup-section-language .setup-choice[data-value=de]").focus()
    with p.expect_navigation():
        p.keyboard.press("Enter")
    expect(p.locator(".setup-section-title:visible")).to_have_text(i18n.t("setup.names.language", "de"))
    expect(p.locator(".setup-section-language .setup-choice[data-value=de]")).to_be_focused()
    assert sent[0] == ("look/ui", {"lang": "de"}) and page.errors == []


def test_the_arrows_walk_the_permission_modes_and_space_takes_one(app, browser):
    app.post("/api/shell", {"mode": "auto"})
    page, p, sent = opened(app, browser, "privacy")
    p.locator(".setup-section-privacy .setup-choice[data-value=auto]").focus()
    p.keyboard.press("ArrowUp")
    assert p.evaluate(AT) == "read"
    p.keyboard.press("ArrowUp")
    assert p.evaluate(AT) == "off" and sent == []
    with p.expect_response(lambda one: one.url.endswith("/api/shell") and one.request.method == "POST"):
        p.keyboard.press("Space")
    expect(p.locator(".setup-section-privacy .setup-choice[data-value=off]")).to_have_attribute("aria-checked", "true")
    assert p.evaluate(AT) == "off" and sent == [("shell", {"mode": "off"})] and page.errors == []


@pytest.mark.parametrize("key", ("ArrowDown", "ArrowUp", "End", "PageDown", "a"))
def test_a_key_in_a_closed_list_saves_nothing(app, browser, key):
    app.post("/api/rules", {"add": {"kind": "site", "key": "tides.example", "decision": "ask"}})
    page, p, sent = opened(app, browser, "privacy")
    p.locator("[data-item=rules] > summary").click()
    p.locator("[data-fold=advanced] > summary").click()
    rule = p.get_by_label(i18n.t("setup_rules.decisionOf", "en", name="tides.example"))
    for one in (rule, p.locator("[data-item=guards] select")):
        was = one.input_value()
        one.focus()
        p.keyboard.press(key)
        p.keyboard.press("Escape")
        assert one.input_value() == was
        expect(one).to_be_focused()
    page.settle()
    assert sent == [] and page.errors == []


def test_a_rule_changed_or_removed_leaves_the_keys_in_the_list(app, browser):
    for site in ("one.example", "two.example"):
        app.post("/api/rules", {"add": {"kind": "site", "key": site, "decision": "ask"}})
    page, p, _ = opened(app, browser, "privacy")
    p.locator("[data-item=rules] > summary").click()
    lists = [p.get_by_label(i18n.t("setup_rules.decisionOf", "en", name=site)) for site in ("one.example", "two.example")]
    lists[0].focus()
    with p.expect_response(lambda one: one.url.endswith("/api/rules") and one.request.method == "POST"):
        lists[0].select_option("deny")
    page.settle()
    expect(lists[0]).to_be_focused()
    for site, after in (("one.example", lists[1]), ("two.example", None)):
        cross = p.get_by_label(i18n.t("setup_rules.remove", "en", name=site))
        cross.focus()
        p.keyboard.press("Enter")
        expect(cross).to_have_count(0)
        # The row in its place has the keys, else another of the list, else the field that adds one.
        if after:
            expect(after).to_be_focused()
        else:
            assert p.evaluate("document.querySelector('[data-item=rules]').contains(document.activeElement)")
    assert page.errors == []


def test_a_switch_keeps_the_keys_while_it_is_saved_and_takes_the_next_press(app, app_window, browser):
    app_window.pet, app_window.heard = True, lambda: False
    page, p, sent = opened(app, browser, "privacy")
    held = []
    p.route("**/api/remarks/settings", lambda route: held.append(route) if route.request.method == "POST" else route.fallback())
    switch = p.locator("#setup-switch-remarks")
    was = switch.is_checked()
    switch.focus()
    p.keyboard.press("Space")
    expect(switch).to_have_attribute("aria-busy", "true")
    expect(switch).to_be_focused()
    # A press while it is saved is none.
    p.keyboard.press("Space")
    assert switch.is_checked() is not was
    held.pop().continue_()
    expect(switch).not_to_have_attribute("aria-busy", "true")
    p.unroute("**/api/remarks/settings")
    with p.expect_response(lambda one: one.url.endswith("/remarks/settings") and one.request.method == "POST"):
        p.keyboard.press("Space")
    page.settle()
    expect(switch).to_be_focused()
    assert switch.is_checked() is was
    assert [body for path, body in sent if path == "remarks/settings"] == [{"on": not was}, {"on": was}] and page.errors == []


def test_the_choices_of_a_mode_are_one_tab_stop_that_the_arrows_only_walk(app, browser):
    page, p, sent = opened(app, browser, "privacy")
    group = p.locator(".setup-section-privacy [role=radiogroup]:has([data-value=auto])")
    chosen, other = group.locator("[data-value=auto][aria-checked=true]"), group.locator("[data-value=read]")
    assert (chosen.get_attribute("tabindex"), other.get_attribute("tabindex")) == ("0", "-1")
    chosen.focus()
    p.keyboard.press("ArrowLeft")
    expect(other).to_be_focused()
    assert sent == []
    # Left without choosing, the group is entered again where its choice is.
    p.keyboard.press("Tab")
    expect(chosen).to_have_attribute("tabindex", "0")
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(".setup-tab[data-value=skills]").focus()
    p.keyboard.press("ArrowRight")
    expect(p.locator(".setup-section-skills")).to_be_visible()
    p.keyboard.press("Enter")
    expect(p.locator(".setup-section-tools")).to_be_visible()
    expect(p.locator(".setup-tab[data-value=tools]")).to_be_focused()
    assert page.errors == []


def test_a_link_into_settings_leads_the_keys_to_what_it_opened(app, browser):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    p = page.page
    page.in_front()
    p.locator(".mb-pill:visible").focus()
    p.keyboard.press("Enter")
    # The way to Settings is the menu's last.
    p.locator(".mb-menu:visible .mb-item").last.focus()
    p.keyboard.press("Enter")
    expect(p.locator(".setup-section-model .setup-section-title")).to_be_focused()
    # A press in the list of sections keeps the keys there.
    p.locator(".setup-nav-item[data-part=privacy]").click()
    expect(p.locator(".setup-nav-item[data-part=privacy]")).to_be_focused()
    assert page.errors == []


def test_the_keys_that_choose_in_a_closed_list_open_that_of_the_start_screen(app, browser):
    # It saves at once too: such a key is taken, and Tab, Enter and Escape stay the browser's own.
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app)
    taken = page.page.evaluate("""() => {
      const list = document.createElement("select");
      list.append(new Option("one"), new Option("two"));
      document.body.append(list);
      let opened = 0;
      list.showPicker = () => opened++;
      paKit.chooseOpen(list);
      const press = (key, more = {}) => !list.dispatchEvent(new KeyboardEvent("keydown", { key, cancelable: true, ...more }));
      return [["ArrowDown", "ArrowLeft", "Home", "PageUp", "z"].map((key) => press(key)),
        ["Tab", "Enter", " ", "Escape"].map((key) => press(key)), press("a", { ctrlKey: true }), opened, list.value]; }""")
    assert taken == [[True] * 5, [False] * 4, False, 5, "one"]
    assert re.search(r"paKit\.chooseOpen\(", page.page.evaluate("fetch('/assets/start.js').then((one) => one.text())"))


def test_what_the_two_checks_found_is_said_and_the_button_keeps_the_keys(app, browser, key_accepted):
    page, p, _ = opened(app, browser, "model")
    words = i18n.words("setup_model", "en")
    state = p.locator(".mp-now [role=status]")
    test = p.locator(".mp-now button", has_text=words["test"])
    test.focus()
    p.keyboard.press("Enter")
    expect(state).to_have_text(words["tested"])
    expect(p.locator(".mp-now button", has_text=words["test"])).to_be_focused()
    p.route("**/api/runtime/check", lambda route: route.fulfill(json={**p.evaluate(
        "fetch('/api/runtime', {headers: {'X-Mibo-Setup-Token': sessionStorage.getItem('mibo-setup-token')}}).then((r) => r.json())"),
        "checked": 1, "update": None, "updated": None, "checkFailed": False}))
    p.locator(".setup-nav-item[data-part=about]").click()
    page.settle()
    about = i18n.words("setup_about", "en")
    check = p.locator(".setup-section-about button", has_text=about["check"])
    check.focus()
    p.keyboard.press("Enter")
    expect(p.locator(".setup-section-about [role=status]")).to_have_text(about["latest"])
    expect(p.locator(".setup-section-about button", has_text=about["check"])).to_be_focused()
    assert page.errors == []
