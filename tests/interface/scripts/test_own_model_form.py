"""Settings › Character in the page: the own character's form takes a VRM file and sends it, then shows what the file
says of itself as text (title, authors, licence, the credit it asks for) with the sentence that it is kept, and can
remove it again (panels/vrm.py); the model's round face is drawn here as it is imported, where the computer can."""
from __future__ import annotations

import pytest
from harness.page import measured, needs_webgl2
from harness.vrmfile import META_ONE, doc, glb

pytestmark = pytest.mark.browser


def _form(app, browser, lang: str):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="character"]').click()
    page.page.locator(".pac-own").click()
    form = page.page.locator(".pac-form")
    form.locator("input.pac-input").fill("Mira")
    form.locator("textarea").fill("A sleepy ginger cat.")
    return page, form


def _edit(page):
    page.page.locator(".pac-edit").click()
    return page.page.locator(".pac-form")


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_the_form_imports_a_vrm_shows_what_it_says_of_itself_and_removes_it(app, browser, lang):
    meta = {**META_ONE, "name": "<img src=x onerror=alert(1)>Ami", "licenseUrl": "javascript:alert(1)"}
    page, form = _form(app, browser, lang)
    form.locator('input[type=file][accept=".vrm"]').set_input_files(
        {"name": "ami.vrm", "mimeType": "application/octet-stream", "buffer": glb(*doc(meta=meta))})
    form.get_by_text("ami.vrm").wait_for()
    form.locator(".pac-primary").click()
    page.page.locator(".pac-edit").wait_for()
    page.settle()
    listed = app.get("/api/characters").json()
    assert listed["chosen"] == "custom" and listed["model"]["kept"] is True
    form = _edit(page)
    about = form.locator(".pac-model")
    lines = about.locator("span").all_inner_texts()
    # The title as text, never markup; a licence that is not a web address shown, never a link.
    assert lines[0] == "<img src=x onerror=alert(1)>Ami" and about.locator("img").count() == 0
    assert any("Kei" in line and "Sora" in line for line in lines)
    assert any(line.endswith("javascript:alert(1)") for line in lines) and about.locator("a").count() == 0
    assert len(lines) == 5
    form.locator(".pac-model-remove").click()
    assert form.locator(".pac-model").count() == 0
    form.locator(".pac-primary").click()
    page.page.locator(".pac-edit").wait_for()
    page.settle()
    assert app.get("/api/characters").json()["model"] == {"kept": False, "face": False, "meta": None}
    assert page.errors == [] and page.refused == []
    assert page.missing_words(lang) == []


def test_a_licence_at_a_web_address_is_a_link_that_opens_outside(app, browser):
    page, form = _form(app, browser, "en")
    form.locator('input[type=file][accept=".vrm"]').set_input_files(
        {"name": "ami.vrm", "mimeType": "application/octet-stream", "buffer": glb()})
    form.locator(".pac-primary").click()
    page.page.locator(".pac-edit").wait_for()
    page.settle()
    link = _edit(page).locator(".pac-model a")
    assert link.get_attribute("href") == META_ONE["licenseUrl"]
    assert link.get_attribute("target") == "_blank" and link.get_attribute("rel") == "noopener noreferrer"
    # The licence named on the link, which the page's style knows by its class.
    assert link.inner_text() == META_ONE["licenseUrl"] and link.get_attribute("class") == "pac-link"
    assert page.errors == [] and page.refused == []


def test_a_file_that_is_not_a_vrm_is_refused_in_words_and_nothing_is_kept(app, browser):
    page, form = _form(app, browser, "en")
    form.locator('input[type=file][accept=".vrm"]').set_input_files(
        {"name": "ami.vrm", "mimeType": "application/octet-stream", "buffer": b"PK\x03\x04 not a model at all"})
    form.locator(".pac-primary").click()
    error = page.page.locator(".pac .setup-note")
    error.wait_for()
    assert error.inner_text() == "This file is not a VRM model. Choose a VRM 0.x or 1.0 file."
    assert app.get("/api/characters").json()["model"]["kept"] is False
    assert page.errors == [] and page.refused == []


def _imported(app, browser, before: str = ""):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en", before=before)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="character"]').click()
    page.page.locator(".pac-own").click()
    form = page.page.locator(".pac-form")
    form.locator("input.pac-input").fill("Mira")
    form.locator("textarea").fill("A sleepy ginger cat.")
    form.locator('input[type=file][accept=".vrm"]').set_input_files(
        {"name": "ami.vrm", "mimeType": "application/octet-stream", "buffer": glb()})
    form.locator(".pac-primary").click()
    page.page.locator(".pac-edit").wait_for()
    page.settle()
    return page


def test_a_model_imported_gets_its_face_drawn_here_and_its_card_shows_it(app, browser):
    page = _imported(app, browser)
    needs_webgl2(page)
    listed = app.get("/api/characters").json()
    assert listed["model"]["face"] is True and listed["custom"]["figure"] == "custom"
    page.page.locator('.pac-own [data-figure="custom"] img.ready').wait_for()
    assert page.page.locator("canvas.model").count() == 0
    assert page.errors == [] and page.refused == []


def test_where_no_model_can_be_drawn_the_import_keeps_it_and_the_card_shows_mibo_with_no_error(app, browser):
    page = _imported(app, browser, before="""
        HTMLCanvasElement.prototype.getContext = ((get) => function (kind, ...rest) {
          return kind === "webgl2" ? null : get.call(this, kind, ...rest);
        })(HTMLCanvasElement.prototype.getContext);""")
    listed = app.get("/api/characters").json()
    assert listed["model"]["kept"] is True and listed["model"]["face"] is False
    assert listed["custom"]["figure"] == "mibo"
    assert page.page.locator(".pac .setup-note").is_hidden()
    assert page.errors == [] and page.refused == []
