"""Documents attached in the chat (attach.js, chatthread.js): a Word file and a scanned PDF go with a message, their chips
name them and their size in the page's language, a sent scan opens to its pages and a document to its text, a very long
one to its beginning; a text file in an older encoding goes too, and the chat says that it reads the files; a file past
its limit is refused with that limit, and one of no kind the chat takes with the kinds it does."""
from __future__ import annotations

import io
import threading

import pytest
from harness.model import say
from harness.page import measured
from PIL import Image

from mibo.engine import chatmedia
from mibo.shell import office

pytestmark = pytest.mark.browser


def _chat(browser, app, **opened):
    app.post("/api/look/toured")
    measured(app, pictures="yes")
    page = browser.open(app, **opened)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def _pick(page, *files: tuple[str, bytes]) -> None:
    page.page.locator(".chat-compose input[type=file]").set_input_files(
        files=[{"name": name, "mimeType": "", "buffer": data} for name, data in files])


def test_a_document_and_a_scan_go_with_a_message_and_open_from_it(app, model, browser):
    page = _chat(browser, app)
    scanned = io.BytesIO()
    Image.new("L", (413, 585), "white").save(scanned, "PDF", resolution=50, save_all=True,
                                             append_images=[Image.new("L", (413, 585), "grey")])
    model.script(say("An offer and two receipts."))
    _pick(page, ("offer.docx", office.make(".docx", "# Offer\n\nThe price is 1,200 EUR.\n")),
          ("receipts.pdf", scanned.getvalue()))
    page.page.wait_for_function("() => document.querySelectorAll('.chat-tray .att-file:not(.pa-shimmer)').length === 2")
    assert page.page.locator(".chat-refused-text").count() == 0
    box = page.page.locator(".chat-input:visible")
    box.fill("What are these?")
    box.press("Enter")
    page.page.get_by_text("An offer and two receipts.").wait_for()
    parts = model.asked()[0]["body"]["messages"][-1]["content"]
    assert sum(part["type"] == "image_url" for part in parts) == 2 and "The price is 1,200 EUR." in parts[0]["text"]
    offer, receipts = (page.page.locator(".me-att .att-sent").nth(n) for n in (0, 1))
    offer.locator(".att-file").click()
    page.page.get_by_text("The price is 1,200 EUR.").wait_for()
    receipts.locator(".att-file").click()
    pages = receipts.locator(".att-pages .pic img")
    pages.nth(1).wait_for()
    assert pages.evaluate_all("(all) => all.map((one) => one.alt)") == ["Page 1", "Page 2"]
    # Two pages and no text: nothing else is under the chip.
    assert receipts.locator(".att-text").count() == 0
    receipts.locator(".att-file").click()
    assert receipts.locator(".att-pages").count() == 0
    assert page.errors == [] and page.refused == []


def test_a_long_file_says_that_it_is_read_and_opens_to_its_beginning(app, model, browser, monkeypatch):
    page, gate, read = _chat(browser, app), threading.Event(), chatmedia.file_text

    def slow(data: bytes) -> str | None:
        gate.wait(30)
        return read(data)
    monkeypatch.setattr(chatmedia, "file_text", slow)
    model.script(say("A long list."))
    # Saved by a program that writes Windows' Western encoding, which is no UTF-8.
    _pick(page, ("müller.csv", ("Müller;Größe;1.234,50 €\r\n" * 9000).encode("cp1252")))
    page.page.wait_for_function("() => document.querySelectorAll('.chat-tray .att-file:not(.pa-shimmer)').length === 1")
    page.page.locator(".chat-input:visible").press("Enter")
    page.page.get_by_text("Reading the attached files").wait_for()
    gate.set()
    page.page.get_by_text("A long list.").wait_for()
    page.page.locator(".me-att .att-file").click()
    page.page.locator(".me-att .made-cut").wait_for()
    shown = page.page.locator(".me-att .att-text").text_content()
    assert shown.startswith("Müller;Größe;1.234,50 €\nMüller") and len(shown) == 200000
    page.page.locator(".me-att .att-file").click()
    assert page.page.locator(".me-att .made-cut, .me-att .att-text").count() == 0
    assert page.errors == [] and page.refused == []


def test_a_file_past_its_limit_or_of_another_kind_is_refused_in_the_pages_language(app, browser):
    page = _chat(browser, app, lang="fr")
    page.page.evaluate("() => Object.assign(paKit.files.LIMITS, { document: 2 * 1024 * 1024 })")
    line = page.page.locator(".chat-refused-text")
    _pick(page, ("plan.pdf", bytes(2 * 1024 * 1024 + 1)))
    line.wait_for()
    said = " ".join(line.inner_text().split())
    assert said == "« plan.pdf » dépasse 2 Mo. Choisissez un fichier plus petit."
    _pick(page, ("plan.doc", b"\xd0\xcf\x11\xe0"))
    page.page.wait_for_function("() => document.querySelector('.chat-refused-text').textContent.includes('plan.doc')")
    assert "PDF, DOCX, XLSX, PPTX" in line.inner_text()
    assert page.page.locator(".chat-tray").is_hidden() and page.errors == []
