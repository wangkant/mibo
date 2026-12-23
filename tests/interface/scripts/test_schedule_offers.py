"""A task kept off as an offer, drawn in the chat: the card reads the tasks as kept now with the page's token and
nothing else, and an offer answered before (another window, a reload) is said as it stands; a list it cannot read
says the task was not made."""
from __future__ import annotations

import pytest
from harness.page import measured

pytestmark = pytest.mark.browser


@pytest.mark.parametrize(("answer", "told"), [
    ({"json": {"tasks": [{"id": "t1", "offer": False}]}}, "made"),
    ({"json": {"tasks": []}}, "notMade"),
    ({"status": 500, "json": {"detail": "broken"}}, "notMade"),
])
def test_an_offer_answered_before_reads_the_tasks_with_the_token_alone(app, browser, answer, told):
    app.post("/api/look/toured")
    measured(app)
    page = browser.open(app, lang="en")
    page.page.wait_for_function("() => window.paKit && window.paScheduleChat")
    asked = []

    def tasks(route) -> None:
        asked.append((route.request.method, route.request.headers))
        route.fulfill(**answer)

    page.page.route("**/api/schedule", tasks)
    page.page.evaluate("""() => {
        window.__card = document.createElement("div");
        window.paScheduleChat.decorate(window.__card, {schedule: [{id: "t1", state: "offer", title: "Tide walk",
            kind: "remind", rhythm: "Daily"}]}, () => false);
    }""")
    page.page.wait_for_function("() => window.__card.querySelector('.task-offer.answered')")
    shown = page.page.evaluate(
        "() => [window.__card.querySelector('.out-about').textContent, window.__card.querySelectorAll('button').length]")
    words = page.page.evaluate("() => window.paI18n.words('schedulechat')")
    token = page.page.evaluate("() => sessionStorage.getItem('mibo-setup-token')")
    assert shown == [words[told], 0]
    assert [method for method, _ in asked] == ["GET"]
    headers = asked[0][1]
    assert headers["x-mibo-setup-token"] == token and token
    assert "x-mibo-window" not in headers and "content-type" not in headers
    assert page.errors == []
