"""The page chat's failure report through the model's wire, which the reply loop's rebuild leaves as it is; the
rest of the page chat is in tests/interface/page_chat/ and its picture route is a floor in tests/floors/boundary/."""
from __future__ import annotations

from harness.model import fail, say


def test_a_model_failure_is_reported_in_the_page_and_never_stored(app):
    """Every failure, not once per cooldown, and the casual excuse never becomes a message."""
    for _ in range(2):
        app.model.script(fail(500))
        answer = app.post("/api/chat", {"text": "hi"})
        assert answer.status_code == 502 and answer.json() == {"error": "chat_failed"}
        assert app.workspace.history()["messages"][-1]["failed"] == "chat_failed"
    app.model.script(say("hi back"))
    answer = app.post("/api/chat", {"text": "hi"}).json()
    assert answer["reply"] == "hi back"
    # The excuse never becomes a message; the unanswered ones stay marked.
    assert [(m["text"], m.get("failed")) for m in app.workspace.history()["messages"]] == [
        ("hi", "chat_failed"), ("hi", "chat_failed"), ("hi", None), ("hi back", None)]
