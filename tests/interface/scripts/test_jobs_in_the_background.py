"""Commands in the background (jobs.js): while any runs, one quiet line over the box says how many; it opens their list in the
panel beside the chat, a row each with the command and how it stands, Stop on those that run, and what one printed as it
prints it once its row is opened. A step that moved says so in the code view, with a press that opens its job. The service's
answers are stand-ins, as the jobs' own run is tested apart (test_commands_in_the_background.py)."""
from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest
from harness.model import say
from harness.page import measured
from harness.wait import until

pytestmark = pytest.mark.browser

RUNNING = {"id": "2", "command": "python resize.py photos\n--all", "cwd": "D:\\work", "conversation": "main", "turn": "t1",
           "lang": "powershell", "state": "running", "by": "", "code": None, "seconds": 75}
ENDED = {**RUNNING, "id": "1", "command": "npm run build", "state": "ended", "code": 0, "seconds": 12}
MOVED = {"tool": "shell", "what": "Ran “resize.py”", "cmd": "python resize.py photos", "out": "resizing 1 of 2",
         "status": "done", "code": "", "lang": "powershell", "cwd": "D:\\work", "secs": 60.0, "log": "resizing 1 of 2",
         "ended": "moved", "job": "2"}


def _opened(app, model, browser, rows: list[dict], lang: str = "", steps: list | None = None):
    """The page with one reply, the service answering that `rows` are the jobs; (page, the stops and follows asked for)."""
    app.post("/api/look/toured")
    measured(app)
    model.script(say("It goes on in the background."))
    assert app.post("/api/chat", {"text": "Resize my photos"}).status_code == 200
    asked: dict = {"stops": [], "follows": []}

    def jobs(route) -> None:
        query = parse_qs(urlsplit(route.request.url).query)
        if "job" not in query:
            route.fulfill(json={"jobs": rows})
            return
        asked["follows"].append((query["job"][0], query["after"][0]))
        route.fulfill(json={**RUNNING, "count": 2, "lines": ["resizing 1 of 2", "resizing 2 of 2"]})

    def stop(route) -> None:
        asked["stops"].append(json.loads(route.request.post_data))
        route.fulfill(json={**RUNNING, "state": "stopped", "by": "person", "out": "", "outcome": {}})

    def with_steps(route) -> None:
        answer = route.fetch().json()
        for message in answer["messages"]:
            if message["role"] == "assistant":
                message["trace"] = steps
        route.fulfill(json=answer)

    def first(page) -> None:
        page.route("**/api/shell/jobs*", jobs)
        page.route("**/api/shell/job/stop", stop)
        if steps:
            page.route("**/api/chat/history*", with_steps)
    return browser.open(app, lang=lang, first=first), asked


def test_the_line_over_the_box_opens_the_jobs_where_one_is_followed_and_stopped(app, model, browser):
    page, asked = _opened(app, model, browser, [RUNNING, ENDED])
    line = page.page.get_by_role("button", name="1 command running in the background")
    line.wait_for()
    assert page.page.locator(".chat-dock .jobs-line").is_visible()
    line.click()
    panel = page.page.get_by_role("complementary", name="In the background")
    rows = panel.locator(".jobs-row")
    until(lambda: rows.count() == 2, what="both jobs listed")
    assert rows.locator(".jobs-cmd").all_inner_texts() == ["python resize.py photos", "npm run build"]
    states = rows.locator(".jobs-state").all_inner_texts()
    assert states[0].startswith("Running · ") and states[1] == "Ended, exit code 0"
    # Stop only on the one that runs, named by its command for a screen reader.
    stops = panel.get_by_role("button", name="Stop python resize.py photos")
    assert stops.is_visible() and rows.nth(1).locator(".jobs-stop").is_hidden()
    # Opened, its row follows what it prints.
    rows.first.locator(".jobs-head").click()
    until(lambda: rows.first.locator(".jobs-out").inner_text().strip() == "resizing 1 of 2\nresizing 2 of 2",
          what="the job's output")
    assert asked["follows"][0] == ("2", "0") and rows.first.locator(".jobs-full").inner_text() == RUNNING["command"]
    stops.click()
    until(lambda: asked["stops"], what="the stop")
    assert asked["stops"][0] == {"job": "2", "by": "person"}
    page.page.keyboard.press("Escape")
    assert panel.is_hidden() and line.get_attribute("aria-expanded") == "false"
    assert page.errors == []


def test_no_line_while_nothing_runs_and_the_line_in_the_language(app, model, browser):
    page, _ = _opened(app, model, browser, [ENDED])
    page.page.wait_for_timeout(500)
    assert page.page.locator(".jobs-line").is_hidden()
    zh, _ = _opened(app, model, browser, [RUNNING], lang="zh")
    zh.page.get_by_role("button", name="1 条命令正在后台运行").wait_for()
    assert page.errors == [] and zh.errors == []


def test_a_step_that_moved_says_so_and_opens_its_job(app, model, browser):
    page, _ = _opened(app, model, browser, [RUNNING], steps=[MOVED])
    page.page.locator(".act-head").click()
    step = page.page.locator(".cv").first
    assert step.locator(".act-status").inner_text() == "In the background"
    step.locator(".cv-head").click()
    step.get_by_role("button", name="Show the job").click()
    panel = page.page.get_by_role("complementary", name="In the background")
    # Its job's row comes open, following what it prints.
    until(lambda: panel.locator(".jobs-out").first.inner_text().strip() == "resizing 1 of 2\nresizing 2 of 2",
          what="the job's output")
    assert page.errors == []
