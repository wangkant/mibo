"""Settings › Character: at a character with a 3D model, under the model's licence, its terms of commercial use and modification and the
credit it asks for, as plain lines (setup/character.js), from the fields panels/vrm.py keeps: VRM 1.0's with the defaults
meta.md gives a field the file leaves out, VRM 0.x's commercial use as it names it. A value the specification does
not name shows no line."""
from __future__ import annotations

import pytest
from harness.page import measured
from harness.vrmfile import META_ONE, META_ZERO, doc, glb, kept

from mibo.store.appfiles import save_app_settings
from mibo.text import i18n

pytestmark = pytest.mark.browser

BARE = {"name": "Ami", "authors": ["Kei"], "licenseUrl": "https://vrm.dev/licenses/1.0/"}


def _lines(app, browser, spec: str, meta: dict, lang: str = "en") -> list[str]:
    app.post("/api/look/toured")
    measured(app)
    save_app_settings(app.home / "runtime" / "desktop", custom={"name": "Mira", "about": "A sleepy ginger cat."})
    kept(app.home / "runtime" / "desktop", glb(*doc(spec, meta=meta)))
    page = browser.open(app, lang=lang)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="character"]').click()
    page.page.locator("[data-item=characters] summary").click()
    page.page.locator(".pack-row .pack-model > *").first.wait_for()
    lines = page.page.locator(".pack-row .pack-model > *").all_inner_texts()
    assert page.errors == [] and page.refused == [] and page.missing_words(lang) == []
    return lines


@pytest.mark.parametrize(("spec", "meta", "terms", "credit"), [
    ("1.0", META_ONE, [("commercialUsage", "personalNonProfit"), ("modification", "prohibited")], True),
    # Left out, a term is its default: no commercial use, no modification, credit asked.
    ("1.0", BARE, [("commercialUsage", "personalNonProfit"), ("modification", "prohibited")], True),
    ("1.0", {**BARE, "commercialUsage": "corporation", "modification": "allowModificationRedistribution",
             "creditNotation": "unnecessary"},
     [("commercialUsage", "corporation"), ("modification", "allowModificationRedistribution"),
      ("creditNotation", "unnecessary")], False),
    ("1.0", {**BARE, "commercialUsage": "toString", "modification": "constructor", "creditNotation": "unnecessary"},
     [("creditNotation", "unnecessary")], False),
    ("0.0", META_ZERO, [("commercialUssageName", "Disallow")], True),
], ids=["stated", "left-out", "permissive", "unknown-values", "vrm-0"])
def test_a_models_terms_are_shown_under_its_licence(app, browser, spec, meta, terms, credit):
    lines = _lines(app, browser, spec, meta)
    words = i18n.words("licences", "en")["vrm"]
    shown = [words[term][value] for term, value in terms]
    licence = next(n for n, line in enumerate(lines) if line.startswith(i18n.words("characters", "en")["modelLicence"]))
    assert lines[licence + 1:licence + 1 + len(shown)] == shown
    assert (i18n.words("characters", "en")["modelCredit"] in lines) is credit
    every = {line for group in words.values() for line in group.values()}
    assert [line for line in lines if line in every] == shown


def test_the_terms_are_in_the_pages_language(app, browser):
    lines = _lines(app, browser, "1.0", META_ONE, "zh")
    assert i18n.words("licences", "zh")["vrm"]["commercialUsage"]["personalNonProfit"] in lines


def test_a_licence_at_a_web_address_is_a_link_and_a_title_is_text_alone(app, browser):
    _lines(app, browser, "1.0", {**META_ONE, "name": "<img src=x onerror=alert(1)>Ami"})
    page = browser.pages[-1].page
    about = page.locator(".pack-model")
    assert about.locator("span").first.inner_text() == "<img src=x onerror=alert(1)>Ami" and about.locator("img").count() == 0
    link = about.locator("a")
    assert link.get_attribute("href") == link.inner_text() == META_ONE["licenseUrl"]
    assert link.get_attribute("target") == "_blank" and link.get_attribute("rel") == "noopener noreferrer"


def test_a_licence_that_is_no_web_address_is_no_link(app, browser):
    lines = _lines(app, browser, "1.0", {**META_ONE, "licenseUrl": "javascript:alert(1)"})
    assert any(line.endswith("javascript:alert(1)") for line in lines)
    assert browser.pages[-1].page.locator(".pack-model a").count() == 0
