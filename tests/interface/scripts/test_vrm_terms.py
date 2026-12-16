"""Settings › Character: under an imported VRM model's licence, its terms of commercial use and modification and the
credit it asks for, as plain lines (characters.js), from the fields panels/vrm.py keeps: VRM 1.0's with the defaults
meta.md gives a field the file leaves out, VRM 0.x's commercial use as it names it. A value the specification does
not name shows no line."""
from __future__ import annotations

import pytest
from harness.page import measured
from harness.vrmfile import META_ONE, META_ZERO, doc, glb

from mibo.text import i18n

pytestmark = pytest.mark.browser

BARE = {"name": "Ami", "authors": ["Kei"], "licenseUrl": "https://vrm.dev/licenses/1.0/"}


def _lines(app, browser, spec: str, meta: dict, lang: str = "en") -> list[str]:
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang=lang)
    page.page.locator("#side-settings").click()
    page.page.locator('.setup-nav-item[data-part="character"]').click()
    page.page.locator(".pac-own").click()
    form = page.page.locator(".pac-form")
    form.locator("input.pac-input").fill("Mira")
    form.locator("textarea").fill("A sleepy ginger cat.")
    form.locator('input[type=file][accept=".vrm"]').set_input_files(
        {"name": "ami.vrm", "mimeType": "application/octet-stream", "buffer": glb(*doc(spec, meta=meta))})
    form.locator(".pac-primary").click()
    page.page.locator(".pac-edit").wait_for()
    page.settle()
    page.page.locator(".pac-edit").click()
    lines = page.page.locator(".pac-form .pac-model > *").all_inner_texts()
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
