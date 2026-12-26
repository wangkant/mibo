"""The code view on the chat page (codeview.js): a command's step is one quiet line that says what it did, whether it
failed and the time it took, open to the whole command in its language's colours, the program and the folder it ran in,
what it printed and the exit code of one that failed, a program's own colours drawn and nothing a program printed made an element or a
link of the page; long output is cut with a
press that shows all of it; a file written shows its text and an edit the file as it is now, the changed
places marked and the text before a press away; “Copy” stands beside the code, not on it, and puts it on the clipboard; and while a command runs the
last line it printed stands under the step on the waiting row, open to the same view as its lines come, then gives way
to the line of the step done. A reply's own code block takes the same colours, with no frame. The waiting cursor stands still."""
from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from harness.model import hang, say
from harness.page import measured
from harness.wait import until

from mibo.text import secretwords

pytestmark = pytest.mark.browser

ESC = "\x1b"
SECRET = "password: hunter2-Zq9x"
COMMAND = {"tool": "shell", "what": "Listed the files in “work”", "cmd": "Get-ChildItem -Recurse |\n  Sort-Object Length",
           "out": "a.txt", "status": "done", "code": "0", "lang": "powershell", "cwd": "D:\\work\\report\\data",
           "secs": 2.3, "log": "a.txt\nb.txt"}
FAILED = {**COMMAND, "what": "Ran “build.py”", "cmd": "python build.py", "code": "1", "secs": 0.4, "log": "",
          "err": "Traceback (most recent call last):\nValueError: no input"}
TIMED_OUT = {**FAILED, "what": "Ran “serve.py”", "cmd": "python serve.py", "secs": 60.0, "ended": "timed_out"}
STOPPED = {**FAILED, "what": "Ran “watch.py”", "cmd": "python watch.py", "secs": 12.0, "ended": "stopped"}
LONG = {**COMMAND, "cmd": "1..40", "log": "\n".join(f"line {n}" for n in range(1, 41))}
COLOURED = {**COMMAND, "cmd": "npm test", "log": f"{ESC}[32mPASS{ESC}[0m a.test.js\n{ESC}[1;31mFAIL{ESC}[0m <b>b</b>\n"
            f"{ESC}[38;2;10;20;30mdeep{ESC}[0m {ESC}]8;;https://example.com/{ESC}\\a link{ESC}]8;;{ESC}\\ "
            f"{ESC}]8;;file:///D:/work/js{ESC}\\js{ESC}]8;;{ESC}\\"}
WRITTEN = {"tool": "shell", "what": "Wrote “tally.py”", "cmd": 'write_file {"path": "tally.py"}', "out": "Wrote it.",
           "status": "done", "code": "0", "file": "D:\\work\\tally.py", "text": "def tally(rows):\n    return sum(rows)\n"}
EDITED = {"tool": "shell", "what": "Edited “tally.py”", "cmd": 'edit_file {"path": "tally.py"}', "out": "Edited it.",
          "status": "done", "code": "0", "file": "D:\\work\\tally.py",
          "diff": "@@ -1,2 +1,2 @@\n def tally(rows):\n-    return sum(rows)\n+    return sum(rows) + 1\n"
                  "@@ -9,2 +9,2 @@\n main()\n-print(1)\n+print(2)"}
DECLINED = {**COMMAND, "what": "Delete “old”", "cmd": "Remove-Item -Recurse old", "status": "declined", "code": "",
            "out": "Delete “old”", "log": "", "secs": None}
# A step kept before the code view: its command and what it printed, nothing more.
OLD = {"tool": "shell", "what": "Listed the files in “work”", "cmd": "Get-ChildItem D:\\work", "out": "a.txt\nb.txt",
       "status": "done"}
MONO = "ui-monospace"
BIN_LINE = "The Recycle Bin cannot take D:\\big.iso, so it was not deleted with the rest; they said yes in the chat."
BINNED = {**COMMAND, "what": "Deleted “old”", "cmd": "Remove-Item -Recurse old", "out": BIN_LINE, "log": "",
          "bin_gone": 1, "bin_left": 2}
BINNED_FILE = {"tool": "shell", "what": "Deleted “old”", "cmd": 'delete_file {"path": "old"}', "status": "done",
               "code": "0", "out": f"{BIN_LINE}\nDeleted 3 items.", "bin_left": 1}


def _replied(app, model, browser, steps: list[dict], reply: str = "Done.", lang: str = "en", **more):
    """The page after a reply whose record holds `steps`, its timeline opened."""
    app.post("/api/look/toured")
    measured(app)
    assert app.post("/api/look/ui", {"lang": lang}).status_code == 200
    model.script(say(reply))
    assert app.post("/api/chat", {"text": "Go on"}).status_code == 200

    def with_steps(route) -> None:
        answer = route.fetch().json()
        for message in answer["messages"]:
            if message["role"] == "assistant":
                message.update(trace=steps, **more)
        route.fulfill(json=answer)

    page = browser.open(app, first=lambda p: p.route("**/api/chat/history*", with_steps))
    if steps:
        page.page.locator(".act-head").click()
        page.page.locator(".cv").first.wait_for()
    return page


def test_a_command_is_one_fold_that_opens_to_its_code_and_what_it_printed(app, model, browser):
    page = _replied(app, model, browser, [COMMAND])
    fold = page.page.locator(".cv")
    assert fold.count() == 1 and fold.evaluate("(node) => node.open") is False
    # Shut, the step is one line of the app's own words, a tick before it and the time it took after: no code, and no
    # exit code for a 0.
    line = fold.locator(".run-said")
    assert page.page.locator(".act-step").inner_text().split("\n") == [COMMAND["what"], "2.3s"]
    assert line.inner_text() == COMMAND["what"] and fold.locator(".cv-exit").count() == 0
    # Cut short where there is no room, it is whole in its tooltip.
    assert line.get_attribute("title") == COMMAND["what"]
    muted = page.page.evaluate("getComputedStyle(document.body).getPropertyValue('--pa-muted')")
    assert line.evaluate("(n, c) => { const s = document.createElement('i'); s.style.color = c; document.body.append(s);"
                         " const same = getComputedStyle(s).color === getComputedStyle(n).color; s.remove(); return same; }",
                         muted)
    # The line is as wide as what it says.
    head = fold.locator(".cv-head")
    assert head.evaluate("(n) => n.getBoundingClientRect().width + 100 < n.parentElement.getBoundingClientRect().width")
    head.click()
    # Open: the program and the folder as quiet text, the whole command, and what it printed.
    assert line.is_visible()
    assert fold.locator(".cv-program").inner_text() == "PowerShell"
    assert fold.locator(".cv-where").inner_text() == "…\\report\\data"
    assert fold.locator(".cv-where").get_attribute("title") == COMMAND["cwd"]
    code = fold.locator(".cv-code")
    assert code.inner_text() == COMMAND["cmd"]
    fold.locator(".cv-code .hljs-built_in").nth(1).wait_for()
    assert fold.locator(".cv-out").inner_text() == COMMAND["log"]
    # The code's ground starts where the line's words do.
    left = "(n) => n.getBoundingClientRect().left"
    assert abs(fold.locator(".cv-body").evaluate(left) - line.evaluate(left)) < 0.5
    # The fold has no frame: its ground is the sunken tint.
    assert fold.locator(".cv-body").evaluate("(n) => getComputedStyle(n).borderTopWidth") == "0px"
    head.press("Enter")
    assert fold.evaluate("(node) => node.open") is False
    assert page.errors == []


def test_a_step_kept_before_the_code_view_opens_to_its_command_and_what_it_printed(app, model, browser):
    page = _replied(app, model, browser, [OLD])
    fold = page.page.locator(".cv")
    fold.locator(".cv-head").click()
    # With no program or folder to say, the line keeps to its words.
    assert fold.locator(".cv-code").inner_text() == OLD["cmd"] and fold.locator(".cv-told").count() == 0
    assert fold.locator(".cv-out").inner_text() == OLD["out"]
    assert page.errors == []


def test_what_the_recycle_bin_did_not_take_is_said_in_the_pages_words(app, model, browser):
    page = _replied(app, model, browser, [BINNED, BINNED_FILE])
    command, tool = page.page.locator(".cv").nth(0), page.page.locator(".cv").nth(1)
    command.locator(".cv-head").click()
    assert command.locator(".cv-note").all_inner_texts() == [
        "1 item couldn't go to the Recycle Bin and was permanently deleted.",
        "2 items couldn't go to the Recycle Bin and are still in place."]
    # The model's own line for it is not shown, nor a tool's call and what the tool told the model.
    tool.locator(".cv-head").click()
    assert tool.locator(".cv-out, .cv-code").count() == 0
    assert tool.locator(".cv-note").inner_text() == "1 item couldn't go to the Recycle Bin and is still in place."
    assert "Recycle Bin cannot take" not in page.page.locator(".chat-messages").inner_text()
    assert page.errors == []


def test_a_command_that_failed_or_was_stopped_says_so(app, model, browser):
    page = _replied(app, model, browser, [FAILED, DECLINED, TIMED_OUT, STOPPED])
    failed, declined, timed, stopped = (page.page.locator(".cv").nth(n) for n in range(4))
    # None is told by a colour of its own: a step that failed is often mended by the next.
    marks = "(nodes) => [...new Set(nodes.map((n) => getComputedStyle(n).color + getComputedStyle(n.querySelector('.i')).color))]"
    assert len(page.page.locator(".cv-head").evaluate_all(marks)) == 1
    # Under a second, the time is not said.
    assert failed.locator(".act-status").inner_text() == "Failed" and failed.locator(".run-took").count() == 0
    assert failed.locator(".cv-exit").is_hidden()
    failed.locator(".cv-head").click()
    assert failed.locator(".cv-out.cv-err").inner_text() == FAILED["err"]
    assert failed.locator(".cv-exit").inner_text() == "Exit code 1"
    # Stopped at its time limit or by them: that is said instead of the exit code it left.
    assert timed.locator(".act-status").inner_text() == "Timed out" and timed.locator(".run-took").inner_text() == "1m"
    assert stopped.locator(".act-status").inner_text() == "Stopped"
    assert page.page.locator(".cv-exit").count() == 1
    # A step that never ran: said by what it would have done, with how it ended; no exit code, no time, and its reason
    # not said twice.
    assert declined.locator(".run-said").inner_text() == "Delete “old”"
    assert declined.locator(".act-status").inner_text() == "Canceled"
    assert declined.locator(".cv-exit, .run-took").count() == 0
    declined.locator(".cv-head").click()
    assert declined.locator(".cv-note").count() == 0 and declined.locator(".cv-code").inner_text() == DECLINED["cmd"]
    assert page.errors == []


def test_a_file_read_opens_to_its_text_and_a_step_with_nothing_to_show_does_not_open(app, model, browser):
    def told(name: str, out: str, **args) -> dict:
        return {"tool": "shell", "what": f"Did {name}", "cmd": f"{name} {json.dumps(args)}", "out": out, "status": "done", "code": "0"}
    page = _replied(app, model, browser, [
        told("read_file", "D:\\tides.md (9 KB, utf-8; lines 1-3 of 40)\n    1\t# Tides\n    2\t\n    3\t\tLow at six", path="D:\\tides.md"),
        told("list_files", "D:\\work: 1 files (3 B), sorted by name\n2026-12-24 08:00        3 B  a.txt", path="D:\\work"),
        told("list_files", "D:\\none: 0 files (0 B), sorted by name\n(empty)", path="D:\\none"),
        told("move_files", "Moved 1 item.", paths=["D:\\a.txt"], to="D:\\b")])
    steps = page.page.locator(".act-step")
    for n in (0, 1):
        steps.nth(n).locator("summary").click()
    # Its own lines without the numbers they were read with, and how many more it has.
    assert steps.nth(0).locator(".cv-out").evaluate("(n) => n.textContent") == "# Tides\n\n\tLow at six"
    assert steps.nth(0).locator(".cv-note").inner_text() == "… +37"
    assert steps.nth(1).locator(".cv-out").inner_text() == "2026-12-24 08:00        3 B  a.txt"
    # Neither the call nor what the tool told the model, and no line that opens to nothing.
    assert [steps.nth(n).locator("summary").count() for n in range(4)] == [1, 1, 0, 0]
    shown = page.page.locator(".act-steps").inner_text()
    assert not any(word in shown for word in ('{"path"', "sorted by", "utf-8", "Moved 1 item"))
    assert page.errors == []


def test_the_reasoning_is_the_first_of_the_steps_and_a_step_the_page_has_no_words_for_is_left_out(app, model, browser):
    page = _replied(app, model, browser, [{"tool": "request_app_area", "what": "It is on", "status": "on"}, COMMAND],
                    thinking={"text": "First the files.", "s": 14}, took=120)
    p = page.page
    # One fold over the reply, and whole minutes with no seconds.
    assert p.locator(".chat-messages .think").count() == 0
    assert p.locator(".act-head").inner_text() == f"{COMMAND['what']}\n · 2m"
    assert p.locator(".act-step .run-said").all_inner_texts() == ["Thought for 14s", COMMAND["what"]]
    thought = p.locator(".act-thought")
    thought.locator("summary").click()
    assert thought.locator(".act-text").inner_text() == "First the files." and page.errors == []


def test_long_output_is_cut_until_show_all_is_pressed(app, model, browser):
    page = _replied(app, model, browser, [LONG])
    fold = page.page.locator(".cv")
    fold.locator(".cv-head").click()
    out, more = fold.locator(".cv-out"), fold.locator(".cv-more")
    cut = out.evaluate("(n) => [n.clientHeight, n.scrollHeight]")
    assert "is-cut" in out.get_attribute("class") and cut[0] < cut[1]
    assert more.inner_text() == "Show all 40 lines" and more.get_attribute("aria-expanded") == "false"
    more.click()
    assert "is-cut" not in out.get_attribute("class") and more.get_attribute("aria-expanded") == "true"
    assert more.inner_text() == "Show fewer lines"
    assert out.inner_text().splitlines()[-1] == "line 40"
    # By the keyboard too. A button focused as the window comes to the front lets focus go (app.js), so it is
    # focused until it keeps it.
    page.page.wait_for_function("(node) => (node.focus(), document.activeElement === node)", arg=more.element_handle())
    page.page.keyboard.press("Enter")
    assert "is-cut" in out.get_attribute("class") and more.inner_text() == "Show all 40 lines"
    # Twelve lines or fewer are shown whole, with nothing to press.
    assert page.page.evaluate("""() => {
        const fold = window.paCode.step({ tool: "shell", cmd: "x", lang: "powershell", status: "done", code: "0",
                                          log: Array.from({ length: 12 }, (_, n) => n).join("\\n") });
        return fold.querySelectorAll(".cv-more, .is-cut").length;
    }""") == 0
    assert page.errors == []


def test_a_programs_own_colours_are_drawn_and_what_it_printed_is_never_an_element_or_a_link(app, model, browser):
    page = _replied(app, model, browser, [COLOURED])
    fold = page.page.locator(".cv")
    fold.locator(".cv-head").click()
    out = fold.locator(".cv-out")
    out.locator(".ansi-green-fg").wait_for()
    # A link's text stays, whatever its scheme.
    assert out.inner_text() == "PASS a.test.js\nFAIL <b>b</b>\ndeep a link js"
    assert out.locator(".ansi-green-fg").inner_text() == "PASS"
    bold = out.locator(".ansi-red-fg")
    assert bold.inner_text() == "FAIL" and int(bold.evaluate("(n) => getComputedStyle(n).fontWeight")) >= 600
    # A 24-bit colour is set through the element's own style: the page's policy takes no style attribute.
    assert out.evaluate("(n) => [...n.querySelectorAll('span')].map((s) => s.style.color).filter(Boolean)") == [
        "rgb(10, 20, 30)"]
    assert out.locator("a, b").count() == 0
    assert page.errors == []


def test_a_file_written_shows_its_text_and_an_edit_the_file_as_it_is_now(app, model, browser):
    cut = {**WRITTEN, "text": WRITTEN["text"].rstrip("\n") + "\n… +40"}
    page = _replied(app, model, browser, [cut, EDITED])
    written, edited = page.page.locator(".cv").nth(0), page.page.locator(".cv").nth(1)
    titles = page.page.locator(".act-step .run-said").all_inner_texts()
    assert titles == [WRITTEN["what"], EDITED["what"]]
    assert written.locator(".run-said").get_attribute("title") == WRITTEN["file"]
    assert written.locator(".cv-count").inner_text() == "New file"
    written.locator(".cv-head").click()
    # The new file's text in the colours of the language its name gives; how many lines more, apart and plain.
    written.locator(".cv-code code.hl").wait_for()
    assert written.locator(".cv-code").inner_text() == "def tally(rows):\n    return sum(rows)"
    assert written.locator(".cv-code .hljs-keyword").first.inner_text() == "def"
    assert written.locator(".cv-note").inner_text() == "… +40"
    assert edited.locator(".cv-count").inner_text() == "Changed in 2 places"
    edited.locator(".cv-head").click()
    # The file as it is now, only what is new in a line marked; between two far places a quiet gap.
    lines = edited.locator(".chg-line:visible")
    assert lines.all_text_contents() == ["def tally(rows):", "    return sum(rows) + 1", "⋯", "main()", "print(2)"]
    assert edited.locator(".chg-line mark").all_text_contents() == [" + 1", "2"]
    # What stood there before is a press away, over each place, and goes again.
    was = edited.locator(".chg-was")
    assert was.inner_text() == "Show previous text"
    was.click()
    assert lines.all_text_contents() == ["def tally(rows):", "    return sum(rows)", "    return sum(rows) + 1", "⋯", "main()",
                                         "print(1)", "print(2)"]
    was.click()
    assert lines.count() == 5 and was.get_attribute("aria-pressed") == "false"
    # Of an edit the record holds a part of, no number is said; lines that went and left none are said in their place.
    told = """(diff) => { const node = window.paCode.step({ tool: "shell", status: "done", file: "a.py", diff });
        return [node.querySelector(".cv-count")?.textContent ?? "", ...[...node.querySelectorAll(".chg-out")].map((n) => n.textContent)]; }"""
    assert page.page.evaluate(told, "@@ -1 +1 @@\n-x\n+y\n… +141") == [""]
    assert page.page.evaluate(told, "@@ -1,3 +1 @@\n a\n-b\n-c") == ["Changed in 1 place", "2 lines removed"]
    assert page.errors == []


def test_copy_stands_beside_the_code_and_puts_it_on_the_clipboard(app, model, browser):
    long = {**COMMAND, "cmd": "Get-ChildItem -Path D:\\work\\report\\data -Recurse -File | Where-Object { $_.Length "
                              "-gt 10MB } | Sort-Object Length -Descending | Select-Object -First 20 FullName"}
    page = _replied(app, model, browser, [long, WRITTEN])
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    for n, text in ((0, long["cmd"]), (1, WRITTEN["text"])):
        fold = page.page.locator(".cv").nth(n)
        copy = fold.locator(".cv-copy")
        assert copy.is_hidden()
        fold.locator(".cv-head").click()
        assert copy.inner_text() == "Copy"
        # On the head's line, clear of the code under it and of the head's own words.
        box, body, head = (part.bounding_box() for part in (copy, fold.locator(".cv-body"), fold.locator(".cv-head")))
        assert box["y"] + box["height"] <= body["y"] and head["x"] + head["width"] <= box["x"]
        # It says so for a moment only.
        copy.evaluate("(node) => { window.told = []; new MutationObserver(() => told.push(node.textContent)).observe(node, "
                      "{ childList: true, characterData: true, subtree: true }); }")
        copy.click()
        page.page.wait_for_function("() => told.includes('Copied')")
        # Windows' clipboard gives the lines back with \r\n.
        assert page.page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n") == text
    # A long command wraps, as it is read; it does not scroll sideways.
    code = page.page.locator(".cv").nth(0).locator(".cv-code")
    assert code.evaluate("(n) => n.scrollWidth <= n.clientWidth && getComputedStyle(n).whiteSpace") == "pre-wrap"
    # Focused by the keyboard, the button shows the app's focus ring.
    copy.press("Tab")
    page.page.keyboard.press("Shift+Tab")
    assert copy.evaluate("(n) => n.matches(':focus-visible') && getComputedStyle(n).outlineStyle") == "solid"
    assert page.errors == []


def test_code_cut_by_its_height_fades_where_it_goes_on(app, model, browser):
    script = {**COMMAND, "cmd": "\n".join(f"Write-Output 'step {n}'" for n in range(40))}
    page = _replied(app, model, browser, [script, COMMAND])
    tall, short = page.page.locator(".cv").nth(0), page.page.locator(".cv").nth(1)
    for fold in (tall, short):
        fold.locator(".cv-head").click()
    below = "(n) => getComputedStyle(n).getPropertyValue('--cv-below')"
    code = tall.locator(".cv-code")
    assert code.evaluate(below) == "26px" and short.locator(".cv-code").evaluate(below) == "0px"
    # Scrolled to its end, nothing more is below.
    code.evaluate("(n) => { n.scrollTop = n.scrollHeight; }")
    page.page.wait_for_function(f"(n) => ({below})(n) === '0px'", arg=code.element_handle())
    assert page.errors == []


def test_a_replys_code_block_takes_its_languages_colours_with_no_frame(app, model, browser):
    page = _replied(app, model, browser, [], reply="Here:\n\n```python\nprint(len(rows))\n```\n\n```nolang\nx = 1\n```")
    block = page.page.locator(".code").first
    block.locator("code.hl").wait_for()
    assert block.locator("code").inner_text() == "print(len(rows))"
    assert block.locator(".hljs-built_in").first.inner_text() == "print"
    assert block.evaluate("(n) => getComputedStyle(n).borderTopWidth") == "0px"
    assert block.locator(".code-head").evaluate("(n) => getComputedStyle(n).borderBottomWidth") == "0px"
    # A language with no grammar here stays as it was written.
    assert page.page.locator(".code").nth(1).locator("code").evaluate("(n) => n.children.length") == 0
    # Focused by the keyboard, its Copy shows the app's focus ring.
    copy = block.locator(".code-copy")
    page.page.wait_for_function("(node) => (node.focus(), document.activeElement === node)", arg=copy.element_handle())
    copy.press("Tab")
    page.page.keyboard.press("Shift+Tab")
    assert copy.evaluate("(n) => n.matches(':focus-visible') && getComputedStyle(n).outlineStyle") == "solid"
    assert page.errors == []


def test_a_fold_kept_on_the_waiting_row_keeps_its_focus_and_scroll_as_the_row_is_drawn_again(app, model, browser):
    page = _replied(app, model, browser, [])
    wide = {**WRITTEN, "text": "x = '" + "y" * 400 + "'\n"}
    assert page.page.evaluate("""(steps) => {
        const row = document.createElement("div");
        row.className = "line typing";
        document.querySelector(".chat-messages").append(row);
        window.paCode.live(row, { tool: "write", steps });
        const fold = row.querySelector(".cv-past .cv:last-child");
        fold.open = true;
        const code = fold.querySelector(".cv-code");
        code.scrollLeft = 200;
        fold.querySelector("summary").focus();
        window.paCode.live(row, { tool: "write", steps: JSON.parse(JSON.stringify(steps)) });
        const kept = [document.activeElement === fold.querySelector("summary"), code.scrollLeft];
        row.remove();
        return kept;
    }""", [COMMAND, wide]) == [True, 200]
    assert page.errors == []


def _running(app, model, browser, **emulated):
    """The page while a turn waits on the model, and the record the turn's step is written to."""
    app.post("/api/look/toured")
    measured(app)
    assert app.post("/api/look/ui", {"lang": "en"}).status_code == 200
    page = browser.open(app)
    if emulated:
        page.page.emulate_media(**emulated)
    page.page.locator(".chat-empty .chat-input:visible").wait_for()
    model.script(hang())
    box = page.page.locator(".chat-input:visible")
    box.fill("Build it")
    box.press("Enter")
    page.page.locator(".chat-send.stopping").wait_for()
    record = app.workspace.desktop / "chat-doing.json"
    until(lambda: model.asked() and record.exists(), seconds=30, step=0.05, what="the step record")
    return page, record, json.loads(record.read_text(encoding="utf-8"))


def _step(record, turn: dict, **step) -> None:
    """The turn's step as lookups.ChatLookups writes it."""
    record.write_text(json.dumps({"conversation": turn["conversation"], "turn": turn["turn"], "at": time.time(),
                                  "entries": [], "read": {}, **step}), encoding="utf-8")


def _stop(page) -> None:
    page.page.locator(".chat-send.stopping").click()
    page.page.locator(".chat-send:not(.stopping)").wait_for()


def _answered(told: dict, url: str) -> dict:
    """/api/shell/running as the app answers it: the lines after those the page says it has (`after`)."""
    if not told:
        return {}
    after = int(parse_qs(urlsplit(url).query).get("after", ["0"])[0])
    return {**told, "count": len(told["lines"]), "lines": told["lines"][after:]}


def test_a_running_command_shows_its_last_line_and_opens_to_all_it_prints_then_becomes_a_step_done(app, model, browser):
    page, record, turn = _running(app, model, browser)
    told = {"now": {"seconds": 1, "last": "", "run": "r1", "command": "python build.py", "cwd": "D:\\work",
                    "lang": "powershell", "lines": ["compiling a", f"{ESC}[32mok{ESC}[0m a"]}}
    asked = []

    def running(route) -> None:
        asked.append(route.request.url.split("?")[1])
        route.fulfill(json=_answered(told["now"], route.request.url))

    page.page.route("**/api/shell/running*", running)
    _step(record, turn, tool="shell", what="Running “build.py”", seconds=1, last="", steps=[FAILED])
    view = page.page.locator(".line.typing > .cv-run")
    view.wait_for()
    # The steps done stand above the step under way, the command running under it.
    order = page.page.evaluate("""() => [...document.querySelector(".line.typing").children]
        .map((n) => [...n.classList].find((name) => ["cv-past", "doing", "cv-run"].includes(name))).filter(Boolean)""")
    assert order == ["cv-past", "doing", "cv-run"]
    # Shut, the last line it printed, its colours' codes left out; the app says the step, not the command.
    last = view.locator(".cv-last")
    page.page.wait_for_function("(node) => node.textContent === 'ok a'", arg=last.element_handle())
    assert view.evaluate("(node) => node.open") is False and page.page.locator(".act-live-print:visible").count() == 0
    # Opened: the command in its colours, and what it has printed so far, a program's colours drawn.
    view.locator(".cv-head").click()
    assert view.locator(".cv-code").inner_text() == "python build.py"
    stream = view.locator(".cv-stream")
    stream.locator(".ansi-green-fg").wait_for()
    assert stream.inner_text() == "compiling a\nok a\n"
    assert asked[0] == f"turn={turn['turn']}"
    # The next look asks for the lines after those it has, and adds what came: nothing is drawn twice.
    told["now"] = {**told["now"], "lines": [*told["now"]["lines"], "compiling b"]}
    page.page.wait_for_function("(node) => node.textContent.endsWith('compiling b\\n')", arg=stream.element_handle())
    assert f"turn={turn['turn']}&run=r1&after=2" in asked
    page.page.wait_for_timeout(700)
    assert asked[-1].endswith("after=3") and stream.inner_text() == "compiling a\nok a\ncompiling b\n"
    # It ended: the view stands still until the step's record comes, then gives way to the step's own line, open as the
    # view was.
    assert last.text_content() == "compiling b"
    told["now"] = {}
    page.page.locator(".cv-run.is-ended").wait_for()
    done = {"tool": "shell", "what": "Ran “build.py”", "cmd": "python build.py", "out": "ok", "status": "done",
            "code": "0", "lang": "powershell", "cwd": "D:\\work", "secs": 3.0, "log": "compiling a\nok a\ncompiling b"}
    _step(record, turn, tool="write", what="", after=True, steps=[FAILED, done])
    past = page.page.locator(".line.typing > .cv-past .cv").nth(1)
    past.wait_for()
    assert page.page.locator(".cv-run").count() == 0
    assert past.evaluate("(node) => node.open") is True and past.locator(".run-took").inner_text() == "3s"
    assert past.locator(".run-said").inner_text() == "Ran “build.py”"
    # It stays open while the turn goes on.
    _step(record, turn, tool="write", what="", after=True, steps=[FAILED, done, {**WRITTEN}])
    page.page.locator(".cv-past .cv").nth(2).wait_for()
    assert past.evaluate("(node) => node.open") is True
    # What the waiting row is given of the turn's steps is masked as a reply's are.
    _step(record, turn, tool="write", what="", after=True, steps=[{**done, "log": SECRET}])
    (shown,) = app.get("/api/chat/history").json()["doing"]["steps"]
    assert shown["log"] == secretwords.mask(SECRET)[0]
    # So is the last line a running command printed.
    _step(record, turn, tool="shell", what="Running “build.py”", seconds=2, last=SECRET)
    assert app.get("/api/chat/history").json()["doing"]["last"] == secretwords.mask(SECRET)[0]
    _stop(page)
    assert page.errors == []


def test_a_record_that_comes_before_the_end_is_seen_takes_the_views_place_and_a_view_left_shut_stays_shut(app, model, browser):
    page, record, turn = _running(app, model, browser)
    command = "\n".join(f"Write-Output 'step {n}'" for n in range(30))
    told = {"seconds": 1, "last": "", "run": "r1", "command": command, "cwd": "D:\\work", "lang": "powershell",
            "lines": ["step 0", "step 1"]}
    asked = []

    def running(route) -> None:
        asked.append(route.request.url)
        route.fulfill(json=_answered(told, route.request.url))

    page.page.route("**/api/shell/running*", running)
    _step(record, turn, tool="shell", what="Running a script", seconds=1, last="")
    view = page.page.locator(".line.typing > .cv-run")
    view.locator(".cv-last").get_by_text("step 1").wait_for()
    view.locator(".cv-head").click()
    # While it runs its code stands at four lines, so what it prints stays in sight, and the cursor stands still.
    code = view.locator(".cv-code")
    assert code.evaluate("(n) => n.clientHeight < n.scrollHeight && n.clientHeight < 4.5 * 1.65 * 12 + 20")
    assert view.locator(".cv-stream").evaluate("(n) => getComputedStyle(n, '::after').animationName") == "none"
    view.locator(".cv-head").click()
    # The record comes while the command still reads as running (the step after it already under way).
    done = {"tool": "shell", "what": "Ran a script", "cmd": command, "out": "", "status": "done", "code": "0",
            "lang": "powershell", "cwd": "D:\\work", "secs": 2.0, "log": "step 0\nstep 1"}
    _step(record, turn, tool="write", what="", after=True, steps=[done])
    fold = page.page.locator(".line.typing > .cv-past .cv")
    fold.wait_for()
    page.page.locator(".cv-run").wait_for(state="detached")
    assert fold.evaluate("(node) => node.open") is False
    # The page stops asking.
    page.page.wait_for_timeout(1200)
    seen = len(asked)
    page.page.wait_for_timeout(1200)
    assert len(asked) == seen
    _stop(page)
    assert page.errors == []


@pytest.mark.parametrize(("motion", "turns"), [("no-preference", True), ("reduce", False)])
def test_the_chevron_turns_only_where_motion_is_welcome_and_the_cursor_never_blinks(app, model, browser, motion, turns):
    page, record, turn = _running(app, model, browser, reduced_motion=motion)
    page.page.route("**/api/shell/running*", lambda route: route.fulfill(json={
        "seconds": 1, "last": "", "run": "r1", "command": "python build.py", "cwd": "D:\\work", "lang": "powershell",
        "count": 0, "lines": []}))
    _step(record, turn, tool="shell", what="Running “build.py”", seconds=1, last="")
    head = page.page.locator(".cv-run .cv-head")
    head.wait_for()
    # Nothing printed yet: the line says where it runs.
    assert "PowerShell" in head.inner_text()
    head.click()
    stream = page.page.locator(".cv-run .cv-stream")
    assert stream.evaluate("(n) => getComputedStyle(n, '::after').animationName") == "none"
    chevron = page.page.locator(".cv-run .out-go")
    assert (chevron.evaluate("(n) => parseFloat(getComputedStyle(n).transitionDuration)") > 0.01) is turns
    _stop(page)
    assert page.errors == []
