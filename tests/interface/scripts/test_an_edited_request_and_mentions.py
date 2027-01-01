"""Editing the last request and pointing at things from the chat's box (chatcompose.js, chatrefer.js, attach.js): Up in an
empty box brings the last request back, and sending it replaces its turn; "@" lists a granted folder, and the message
points at it by its path; a folder dropped on the app's window goes as its path while a small text file is attached."""
from __future__ import annotations

import errno
import json

import pytest
from harness.folders import granted
from harness.model import call, say
from harness.page import measured
from harness.wait import until

from mibo.shell import checkpoint

pytestmark = pytest.mark.browser

# The drop of a folder and a text file on the chat, and the paths the app's window tells for them (window/app.py _dropped).
DROP = """(folder) => {
  const data = new DataTransfer();
  data.items.add(new File([], "Films"));
  data.items.add(new File(["low water at six"], "tides.txt", { type: "text/plain" }));
  document.querySelector(".chat").dispatchEvent(new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }));
  const detail = [["Films", folder], ["tides.txt", folder + "/tides.txt"]];
  document.dispatchEvent(new CustomEvent("pa-dropped", { detail }));
}"""


def _chat(app, browser, before: str = ""):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, before=before)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    return page


def test_up_in_an_empty_box_brings_back_the_last_request_and_sending_it_replaces_its_turn(app, model, browser):
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    model.script(say("Tide pools fill at high water."))  # copy: voice
    box.fill("What are tide pools?")  # copy: voice
    box.press("Enter")
    p.get_by_text("Tide pools fill at high water.").wait_for()  # copy: voice
    p.locator(".chat-messages .me > .msg-edit").wait_for(state="attached")
    box.press("ArrowUp")
    assert box.input_value() == "What are tide pools?"  # copy: voice
    p.locator(".chat-composer-edit:visible").wait_for()
    model.script(say("Rock pools keep sea water at low tide."))  # copy: voice
    box.fill("What are rock pools?")  # copy: voice
    box.press("Enter")
    p.get_by_text("Rock pools keep sea water at low tide.").wait_for()  # copy: voice
    until(lambda: p.locator(".chat-messages .me").count() == 1, what="the edited request alone in the thread")
    assert p.get_by_text("Tide pools fill at high water.").count() == 0  # copy: voice
    assert "tide pools" not in json.dumps(model.asked()[-1]["body"]["messages"], ensure_ascii=False)
    assert p.locator(".chat-composer-edit").is_hidden() and page.errors == []


def test_an_edit_refused_while_a_file_is_held_goes_again_as_the_edit(app, model, browser, tmp_path, monkeypatch):
    (tmp_path / "Documents").mkdir()
    place = granted(app, tmp_path / "Documents")
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    model.script(call("write_file", path=str(place / "a.txt"), content="b"), say("Written."))  # copy: voice
    box.fill("Write b into a.txt")  # copy: voice
    box.press("Enter")
    p.get_by_text("Written.").wait_for()  # copy: voice
    p.locator(".chat-messages .me > .msg-edit").wait_for(state="attached")

    def in_use(self, row):
        raise PermissionError(errno.EACCES, "in use")
    with monkeypatch.context() as held:
        held.setattr(checkpoint._Undo, "_created", in_use)
        box.press("ArrowUp")
        box.fill("Leave a.txt alone")  # copy: voice
        box.press("Enter")
        p.locator(".chat-messages .line-note.failed .msg-again").wait_for()
    assert (place / "a.txt").exists()
    # Its Retry, once the file is free, sends it as the edit: the file goes back and the turn it replaced is read no more.
    model.script(say("Understood."))  # copy: voice
    p.locator(".chat-messages .line-note.failed .msg-again").click()
    p.get_by_text("Understood.").wait_for()  # copy: voice
    until(lambda: not (place / "a.txt").exists(), what="the reply's file put back")
    assert "Write b into a.txt" not in json.dumps(model.asked()[-1]["body"]["messages"], ensure_ascii=False)
    assert page.errors == []


def test_at_lists_a_granted_folder_and_the_message_points_at_it(app, model, browser, tmp_path):
    (tmp_path / "Invoices").mkdir()
    place = granted(app, tmp_path / "Invoices")
    page = _chat(app, browser)
    p = page.page
    box = p.locator(".chat-input:visible")
    box.fill("Sort @Invoi")  # copy: voice
    row = p.locator(".chat-refer .chat-refer-row[aria-selected=true]")
    row.wait_for()
    assert row.locator(".mb-label").text_content() == "Invoices"
    box.press("Enter")
    p.locator(".chat-tray .att-ref").get_by_text("Invoices").wait_for()
    assert box.input_value() == "Sort " and p.locator(".chat-refer").is_hidden()  # copy: voice
    model.script(say("Sorted by month."))  # copy: voice
    box.press("Enter")
    p.get_by_text("Sorted by month.").wait_for()  # copy: voice
    read = model.asked()[-1]["body"]["messages"][-1]["content"]
    assert f"[folder they pointed at, not attached: {place}]" in read
    assert p.locator(".chat-messages .me .me-refs").get_by_text("Invoices").count() == 1
    assert page.errors == []


def test_a_folder_dropped_on_the_apps_window_goes_as_its_path_and_a_small_file_as_itself(app, browser, tmp_path):
    page = _chat(app, browser, before="window.pywebview = {};")
    p = page.page
    p.evaluate(DROP, str(tmp_path / "Films"))
    chip = p.locator(".chat-tray .att-ref")
    chip.wait_for()
    assert chip.get_attribute("title") == str(tmp_path / "Films") and chip.locator(".att-name").text_content() == "Films"
    p.locator(".chat-tray .att-file:not(.att-ref):not(.pa-shimmer)").get_by_text("tides.txt").wait_for()
    assert p.locator(".chat-refused").is_hidden() and page.errors == []
