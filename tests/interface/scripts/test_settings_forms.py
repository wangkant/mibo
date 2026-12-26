"""Settings' forms and rows (setup.js and its sections): a press with something still to fill in
goes to the field that lacks it, says so in words where the field alone does not, and sends nothing; a text button at a
line's end stands on the line's edge; headings step down in size; the list of sections stays where it is; and every dialog and
list has a name."""
from __future__ import annotations

import re

import pytest
from harness.page import measured
from playwright.sync_api import expect

from mibo.connectors import mcp_market
from mibo.model import abilities
from mibo.skills import market
from mibo.store import settingsfile, situation
from mibo.store.appfiles import ASSETS
from mibo.text import i18n

pytestmark = pytest.mark.browser

TOOLS = ".setup-section-tools"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    async def nothing(*args, **kwargs):
        return None

    monkeypatch.setattr(market, "refresh", nothing)


def settings(app, browser, part: str, routes=lambda page: None, **opened):
    """The section open, and the paths of what is sent from then on."""
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", settle=False, **opened)
    page.page.route("**/api/mcp/market/search*", lambda route: route.fulfill(json={"servers": []}))
    routes(page.page)
    if opened.get("width", 1200) <= 560:
        # So narrow a window has the sidebar's button alone.
        page.page.locator("#side-toggle").click()
    page.page.locator("#side-settings").click()
    page.page.locator(f".setup-nav-item[data-part={part}]").click()
    page.settle()
    sent = []
    page.page.on("request", lambda request: request.method == "POST" and sent.append(request.url.split("/api/")[1]))
    return page, page.page, sent


def wrong(field, words: str) -> None:
    """The field has the focus and is marked, with `words` in sight and tied to it."""
    expect(field).to_be_focused()
    expect(field).to_have_attribute("aria-invalid", "true")
    expect(field).to_have_accessible_description(re.compile(re.escape(words)))


def test_saving_a_search_key_with_none_typed_says_so_at_the_key(app, browser):
    page, p, sent = settings(app, browser, "privacy")
    fold = p.locator("[data-item=search-key]")
    fold.locator("> summary").click()
    fold.locator(".setup-inline > .setup-button").click()
    key, words = fold.locator("input"), i18n.t("setup_model.errors.key_required", "en")
    wrong(key, words)
    expect(fold.get_by_text(words)).to_be_visible()
    key.press_sequentially("k")
    expect(key).to_have_attribute("aria-invalid", "false")
    expect(fold.get_by_text(words)).to_have_count(0)
    assert sent == [] and page.errors == []


def test_adding_with_nothing_typed_goes_to_the_box_beside_the_button(app, browser):
    page, p, sent = settings(app, browser, "privacy")
    rules = p.locator("[data-item=rules]")
    rules.locator("> summary").click()
    rules.locator(".setup-acts button").first.click()
    expect(rules.locator(".setup-shell-add input")).to_be_focused()
    p.locator(".setup-nav-item[data-part=abilities]").click()
    skills = p.locator(".setup-section-skills")
    skills.locator(".skm-add > summary").click()
    address = skills.locator(".setup-shell-add input:not([type=file])")
    skills.locator(".setup-shell-add input:not([type=file]) + button").click()
    expect(address).to_be_focused()
    expect(address).to_have_accessible_name(i18n.t("setup_skills.addressPlaceholder", "en"))
    p.locator(".setup-tab[data-value=tools]").click()
    tools = p.locator(TOOLS)
    tools.locator(".skm-add > summary").click()
    tools.locator(".skm-add .setup-acts .setup-button").first.click()
    expect(tools.locator("textarea")).to_be_focused()
    assert tools.locator("textarea").get_attribute("aria-invalid") is None
    assert sent == [] and page.errors == []


def test_importing_with_none_ticked_goes_to_the_first_that_can_be(app, browser):
    rows = [{"key": key, "original": key, "app": "Cursor", "path": "", "values": [], "have": have}
            for key, have in (("had", True), ("notes", False))]
    page, p, sent = settings(app, browser, "abilities")
    p.route("**/api/mcp/market", lambda route: route.fulfill(json={"found": rows}))
    p.locator(".setup-tab[data-value=tools]").click()
    tools = p.locator(TOOLS)
    tools.locator(".skm-add > summary").click()
    elsewhere = tools.get_by_role("button", name=i18n.t("setup_tools.importOpen", "en"))
    elsewhere.click()
    boxes = tools.locator(".skm-check")
    expect(boxes).to_have_count(2)
    del sent[:]
    tools.locator(".setup-part:has(.skm-check) .setup-button-primary").click()
    expect(boxes.nth(1)).to_be_focused()
    assert sent == [] and page.errors == []


@pytest.mark.parametrize("tab, address, listed", (
    ("skills", "**/api/skills/market", lambda: market.catalog(market.snapshot_path().parent)[0]["skills"]),
    ("tools", "**/api/mcp/market", lambda: mcp_market.shipped()["servers"])), ids=("skills", "tools"))
def test_words_typed_before_the_marketplace_is_in_choose_what_it_shows(app, browser, tab, address, listed):
    name, held, open_now = listed()[-1]["title"]["en"], [], []

    def hold(route):
        if open_now:
            route.fallback()
        else:
            held.append(route)

    page, p, _ = settings(app, browser, "model", lambda p: p.route(address, hold))
    p.locator(".setup-nav-item[data-part=abilities]").click()
    p.locator(f".setup-tab[data-value={tab}]").click()
    section = p.locator(f".setup-section-{tab}")
    p.locator(".skm-search-input:visible").fill(name)
    # Longer than the page waits before it searches.
    p.wait_for_timeout(300)
    assert page.errors == []
    open_now.append(True)
    for route in held:
        route.fallback()
    cards = section.locator(".skm-grid:visible > .skm-entry")
    expect(cards.filter(has=p.get_by_role("button", name=name, exact=True))).to_have_count(1)
    assert cards.count() < len(listed())
    assert page.errors == []


def test_installing_a_connector_with_a_field_left_empty_goes_to_the_first(app, browser):
    page, p, sent = settings(app, browser, "abilities")
    p.locator(".setup-tab[data-value=tools]").click()
    tools = p.locator(TOOLS)
    one = next(one for one in mcp_market.shipped()["servers"]
               if not one["sync"] and any(row.get("required") for row in one["ways"][0]["inputs"]))
    p.locator(".skm-search-input:visible").fill(one["title"]["en"])
    tools.locator(".skm-grid").get_by_role("button", name=one["title"]["en"], exact=True).click()
    detail = tools.locator(".skm-detail")
    detail.locator(".setup-button-primary").click()
    first = [bool(row.get("required")) for row in one["ways"][0]["inputs"]].index(True)
    field = detail.locator(".setup-field input").nth(first)
    wrong(field, i18n.t("setup_tools.errors.tools_required", "en"))
    field.press_sequentially("v")
    expect(field).to_have_attribute("aria-invalid", "false")
    assert sent == [] and page.errors == []


def test_a_model_setting_the_app_refuses_takes_the_focus(app, browser):
    page, p, _ = settings(app, browser, "model")
    more = p.locator(".setup-section-model [data-item=more]")
    more.locator("> summary").click()
    more.locator(".mp-pick > button").first.click()
    more.locator(".mp-row", has_text=i18n.t("setup_model.otherService", "en")).click()
    more.locator("form select").select_option("other")
    more.locator("button[type=submit]").click()
    model = more.get_by_label(i18n.t("setup_model.model", "en"), exact=True)
    expect(model).to_be_focused()
    expect(model).to_have_attribute("aria-invalid", "true")
    assert page.errors == []


def test_the_model_in_use_closes_the_list_and_changes_nothing(app, browser):
    page, p, _ = settings(app, browser, "model", lambda p: p.route("**/api/modelbar/models*", lambda route: route.fulfill(
        json={"models": ["tide-1"], "recent": [], "free": []})))
    pick = p.locator(".mp-pick-button")
    pick.click()
    p.locator(".mp-row").first.click()
    expect(pick).to_be_focused()
    expect(p.locator(".mp-list").first).to_be_hidden()
    assert page.errors == []


def test_a_model_for_replies_alone_goes_once_another_provider_is_connected(app, browser, monkeypatch, key_accepted):
    # The new model's check, which would ask the service.
    monkeypatch.setattr(abilities, "start_check", lambda *asked: None)
    settingsfile.write(app.home, {"LLM_DM_MODEL": "tide-1"})
    page, p, _ = settings(app, browser, "model")
    more = p.locator(".setup-section-model [data-item=more]")
    more.locator("> summary").click()
    replies = more.locator(".setup-option", has_text=i18n.t("setup_model.dm", "en"))
    expect(replies.locator("button").first).to_have_text("tide-1")
    p.locator(".mp-change-service").click()
    p.locator(".mp-services [data-id=deepseek]").click()
    key = p.locator(".mp-chooser input[type=password]")
    key.fill("sk-typed-key-0001")
    key.press("Enter")
    expect(replies).to_be_hidden()
    assert page.errors == []


def test_the_ends_of_the_model_list_are_a_key_away_and_the_list_has_a_name(app, browser):
    listed = {"models": ["tide-1", "tide-2", "tide-3"], "recent": [], "free": []}
    page, p, _ = settings(app, browser, "model",
                          lambda p: p.route("**/api/modelbar/models*", lambda route: route.fulfill(json=listed)))
    p.locator(".mp-pick-button").click()
    rows = p.locator(".mp-row")
    expect(rows).to_have_count(4)
    p.locator(".mp-search-input").first.press("ArrowDown")
    p.keyboard.press("End")
    expect(rows.last).to_be_focused()
    p.keyboard.press("Home")
    expect(rows.first).to_be_focused()
    expect(p.locator(".mp-rows").first).to_have_accessible_name(i18n.t("setup_model.changeModel", "en"))
    assert page.errors == []


def test_the_model_list_recommends_and_says_what_each_model_can_do(app, browser):
    listed = {"models": ["tide-1", "tide-2", "reef-9"], "recent": [], "good": ["reef-9"], "free": [], "facts": {
        "reef-9": {"context": 1048576, "pictures": True, "tools": True, "price": [0.15, 0.6]}, "tide-1": {"retiring": True}}}
    page, p, _ = settings(app, browser, "model",
                          lambda p: p.route("**/api/modelbar/models*", lambda route: route.fulfill(json=listed)))
    p.locator(".mp-pick-button").click()
    rows = p.locator(".mp-row")
    expect(rows).to_have_count(4)
    assert p.locator(".mp-rows-head").all_inner_texts() == [i18n.t(f"setup_model.{key}", "en") for key in ("recommended", "all")]
    assert p.locator(".mp-row-name").all_inner_texts()[1:] == ["reef-9", "tide-2", "tide-1"]
    expect(rows.nth(1).locator(".mp-row-about")).to_have_text("1M context · Image input · Input $0.15, output $0.60 per 1M tokens")
    expect(rows.last.locator(".mp-row-tag")).to_have_text(i18n.t("setup_model.retiring", "en"))
    assert page.errors == []


def test_the_rows_of_a_long_model_list_stand_under_each_other_with_all_that_is_said_of_each(app, browser):
    names = [f"tide-{n}" for n in range(30)]
    fact = {"context": 1048576, "pictures": True, "tools": False, "price": [10, 50]}
    listed = {"models": names, "recent": [], "good": names[:3], "free": [], "facts": dict.fromkeys(names, fact)}
    page, p, _ = settings(app, browser, "model",
                          lambda p: p.route("**/api/modelbar/models*", lambda route: route.fulfill(json=listed)))
    p.locator(".mp-pick-button").click()
    expect(p.locator(".mp-row")).to_have_count(31)
    # Each row as tall as its words, and none over the next.
    assert p.locator(".mp-rows").first.evaluate("""(rows) => [...rows.children].filter((row, n, all) => {
      const at = row.getBoundingClientRect();
      const words = document.createRange();
      words.selectNodeContents(row);
      return words.getBoundingClientRect().bottom > at.bottom + 1 || all[n + 1]?.getBoundingClientRect().top < at.bottom - 1;
    }).length""") == 0
    assert page.errors == []


@pytest.mark.parametrize(("found", "said"), [
    ({"tools": "yes", "pictures": "yes"}, ""), ({"tools": "yes", "pictures": "no"}, "pictures"),
    ({"tools": "no", "pictures": "yes"}, "tools"), ({"tools": "no", "pictures": "no"}, "both"),
    ({"tools": "yes", "pictures": "unstable"}, "")])
def test_what_a_model_cannot_do_is_said_at_its_name_and_in_the_model_menu(app, browser, found, said):
    page, p, _ = settings(app, browser, "model", lambda p: measured(app, **found))
    line = i18n.t(f"modelbar.missing.{said}", "en") if said else ""
    expect(p.locator(".mp-now-lacks")).to_have_text(line)
    # Nothing to check by hand.
    assert p.locator(".setup-section-model").get_by_role("button", name=re.compile("check", re.IGNORECASE)).count() == 0
    p.locator(".side .setup-back").click()
    p.locator(".mb-pill:visible").click()
    row = p.locator(".mb-menu:visible [aria-checked=true]")
    row.wait_for()
    # The menu holds names alone: there it is in the name's tooltip.
    assert (line in row.get_attribute("title")) and row.locator(".mb-hint").count() == 0 and page.errors == []


def test_a_model_the_provider_is_withdrawing_is_said_while_it_still_answers(app, browser):
    def bar(route) -> None:
        route.fulfill(json={**route.fetch().json(), "retiring": True})
    page, p, _ = settings(app, browser, "model", lambda p: p.route("**/api/modelbar", bar))
    expect(p.locator(".mp-fix-words")).to_have_text(i18n.t("setup_model.retiringText", "en"))
    expect(p.locator(".mp-state")).to_have_text(i18n.t("setup_model.states.ok", "en"))
    assert page.errors == []


def test_a_key_refused_here_is_offered_the_services_other_address(app, browser, monkeypatch):
    monkeypatch.setattr(situation, "os_region", lambda: "US")
    tried = []

    def answer(route) -> None:
        tried.append(route.request.post_data_json["baseUrl"])
        route.fulfill(status=400, json={"error": "key_rejected"})
    page, p, _ = settings(app, browser, "model", lambda p: p.route("**/api/config", answer))
    p.locator(".mp-change-service").click()
    p.locator(".mp-services [data-id=moonshot]").click()
    key = p.locator(".mp-chooser input[type=password]")
    key.fill("sk-typed-key-0001")
    key.press("Enter")
    other = p.locator(".mp-elsewhere")
    expect(other).to_have_text(i18n.t("setup_model.keyElsewhere", "en", host="api.moonshot.cn"))
    expect(key).to_have_attribute("aria-invalid", "true")
    # On the field's own edge, as any help under it.
    assert abs(other.bounding_box()["x"] - key.bounding_box()["x"]) < 1
    other.click()
    expect(key).to_have_attribute("aria-invalid", "true")
    # The same key at each address once; refused at both, it is the key that is wrong.
    expect(other).to_be_hidden()
    assert tried == ["https://api.moonshot.ai/v1", "https://api.moonshot.cn/v1"] and key.input_value() == "sk-typed-key-0001"
    expect(p.locator(".mp-chooser .setup-label-row a")).to_have_attribute("href", "https://platform.kimi.com/console/api-keys")
    key.fill("sk-typed-key-0002")
    expect(key).not_to_have_attribute("aria-invalid", "true")
    assert page.errors == []


@pytest.mark.parametrize(("lang", "typed", "tokens"), [("en", "2", 2_000_000), ("zh", "50", 500_000)])
def test_a_limit_in_tokens_is_typed_in_the_unit_the_language_counts_by(app, browser, lang, typed, tokens):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    p = page.page
    p.locator("#side-settings").click()
    p.locator(".setup-nav-item[data-part=model]").click()
    page.settle()
    p.locator(".setup-section-model [data-item=usage-limit] input").check()
    form = p.locator(".mb-limit-form")
    form.locator("select").select_option("tokens")
    form.locator("input").fill(typed)
    with p.expect_request("**/api/usage/limit") as sent:
        form.locator("button[type=submit]").click()
    assert sent.value.post_data_json == {"limit": {"kind": "tokens", "value": tokens}}
    page.settle()
    assert form.locator("input").input_value() == typed and page.errors == []


def test_a_key_of_the_environment_refused_here_is_sent_to_the_other_address_by_its_name(app, browser, monkeypatch):
    monkeypatch.setattr(situation, "os_region", lambda: "US")
    tried = []

    def answer(route) -> None:
        tried.append({k: route.request.post_data_json.get(k) for k in ("apiKey", "apiKeyFrom", "baseUrl")})
        route.fulfill(status=400, json={"error": "key_rejected"})

    def routes(p) -> None:
        p.route("**/api/config", answer)
        p.route("**/api/detect", lambda route: route.fulfill(
            json={"local": [], "keys": [{"variable": "ZHIPUAI_API_KEY", "provider": "zhipu"}]}))
    page, p, _ = settings(app, browser, "model", routes)
    p.locator(".mp-change-service").click()
    p.locator(".mp-found .mp-service").click()
    p.locator(".mp-chooser .mp-go").click()
    p.locator(".mp-elsewhere").click()
    expect(p.locator(".mp-elsewhere")).to_be_hidden()
    page.settle()
    named = {"apiKey": "", "apiKeyFrom": "ZHIPUAI_API_KEY"}
    assert tried == [{**named, "baseUrl": "https://api.z.ai/api/paas/v4"}, {**named, "baseUrl": "https://open.bigmodel.cn/api/paas/v4"}]
    assert page.errors == []


def test_an_empty_balance_met_while_connecting_leads_to_where_it_is_topped_up(app, browser):
    page, p, _ = settings(app, browser, "model", lambda p: p.route(
        "**/api/config", lambda route: route.fulfill(status=400, json={"error": "model_no_balance"})))
    p.locator(".mp-change-service").click()
    p.locator(".mp-services [data-id=deepseek]").click()
    key = p.locator(".mp-chooser input[type=password]")
    key.fill("sk-typed-key-0001")
    key.press("Enter")
    said = p.locator(".mp-chooser .mp-error")
    expect(said).to_contain_text(i18n.t("setup_model.errors.model_no_balance", "en"))
    expect(said.locator("a")).to_have_attribute("href", "https://platform.deepseek.com/usage")
    assert key.input_value() == "sk-typed-key-0001" and page.errors == []


def test_the_buttons_at_the_end_of_the_rows_end_on_one_edge(app, browser):
    page, p, _ = settings(app, browser, "device")
    ends = p.locator(".setup-section-device .setup-option > .setup-button").locator("visible=true").evaluate_all(
        "(all) => all.map((one) => Math.round(one.closest('.setup-option').getBoundingClientRect().right - one.getBoundingClientRect().right))")
    assert len(ends) > 1 and set(ends) == {12}
    assert page.errors == []


def test_a_fold_among_lines_starts_where_they_do_with_a_line_between(app, browser):
    page, p, _ = settings(app, browser, "privacy")
    found = p.locator("[data-item=rules], [data-item=record], [data-fold=advanced]").evaluate_all("""(folds) => folds.map((fold) => {
      const words = fold.querySelector(".setup-fold-name").getBoundingClientRect();
      const label = document.querySelector(".setup-section-privacy .setup-card-title").getBoundingClientRect();
      return [Math.abs(words.left - label.left) < 1, getComputedStyle(fold, "::before").height];
    })""")
    assert found == [[True, "auto"], [True, "1px"], [True, "1px"]]
    assert page.errors == []


def test_the_list_of_sections_keeps_its_place_whichever_is_open(app, browser):
    page, p, _ = settings(app, browser, "model", width=1700)
    seen = []
    for step in (".setup-nav-item[data-part=abilities]", ".setup-tab[data-value=tools]",
                 ".setup-nav-item[data-part=privacy]"):
        seen.append(p.locator(".setup-nav").bounding_box()["x"])
        p.locator(step).click()
        page.settle()
    assert len({*seen, p.locator(".setup-nav").bounding_box()["x"]}) == 1, seen
    assert page.errors == []


def test_a_page_s_name_a_row_and_a_label_step_down_in_size_and_figures_lie_on_the_group(app, browser):
    page, p, _ = settings(app, browser, "privacy")
    size = "(node) => parseFloat(getComputedStyle(node).fontSize)"
    sizes = [p.locator(f".setup-section-privacy {one}").first.evaluate(size)
             for one in (".setup-section-title", ".setup-option-name", ".setup-card-title")]
    assert sizes == [18, 14, 12]
    p.locator(".setup-nav-item[data-part=model]").click()
    figure = p.locator(".setup-section-model .mb-month").first
    expect(figure).to_be_visible()
    assert figure.evaluate("(node) => getComputedStyle(node).backgroundColor") == "rgba(0, 0, 0, 0)"
    assert page.errors == []


def test_the_sign_in_page_takes_the_apps_own_colours_and_type():
    sheet = (ASSETS / "signin.css").read_text(encoding="utf-8")
    assert "#" not in sheet and "var(--pa-font)" in sheet and "prefers-color-scheme" not in sheet


def test_in_a_narrow_window_the_open_section_has_its_ground(app, browser):
    page, p, _ = settings(app, browser, "model", width=600)
    ground = "(all) => all.map((one) => getComputedStyle(one).backgroundColor)"
    p.mouse.move(300, 500)
    # What the pointer left fades out.
    p.evaluate("Promise.all(document.getAnimations().map((one) => one.finished.catch(() => {}))).then(() => true)")
    (opened,), others = (p.locator(f".setup-nav-item{which}").evaluate_all(ground) for which in (".active", ":not(.active)"))
    assert opened not in others and len(set(others)) == 1
    assert page.errors == []


def test_the_provider_in_use_is_said_at_its_row_in_a_narrow_window(app, browser):
    page, p, _ = settings(app, browser, "model", width=420)
    p.locator(".mp-change-service").click()
    row = p.locator(".mp-services [data-id=other]")
    value, name = row.locator(".setup-fold-value"), row.locator(".setup-option-words")
    expect(value).to_have_text(i18n.t("setup_model.inUse", "en"))
    said, named = value.bounding_box(), name.bounding_box()
    assert said["x"] >= named["x"] + named["width"], (said, named)
    assert page.errors == []

