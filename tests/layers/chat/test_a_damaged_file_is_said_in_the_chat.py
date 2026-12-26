"""A file of the home that is damaged as the app opens never keeps it from opening or a message from its answer, and the
chat says once what stands in its place: the permission rules as they last were, a new chat record, the settings from
before a slip in settings.json."""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from harness.app import KEY, App, quiet_start
from harness.model import say
from harness.turn import run_turn
from harness.wait import until

from mibo.safety import rules
from mibo.store import db, settingsfile, storage
from mibo.text import i18n


def _said(app) -> list[str]:
    return [m["text"] for m in app.get("/api/chat/history").json()["messages"] if (m.get("task") or {}).get("notice")]


@pytest.fixture
def opened(model, monkeypatch):
    """The app made anew on the same home each time, the one before closed once `between` is given or it is over."""
    quiet_start(monkeypatch)
    apps: list[App] = []

    def again(between=lambda: None) -> App:
        while apps:
            apps.pop().close()
        between()
        apps.append(App(Path(os.environ["AGENT_HOME"]), model, LLM_MAX_RETRIES="0"))
        return apps[-1]
    yield again
    while apps:
        apps.pop().close()


def test_a_damaged_rule_table_and_a_damaged_database_are_each_said_once(opened, model):
    app = opened().open()
    run_turn(app, "Tides?", say("Twice a day."))
    desktop, runtime = app.home / "runtime" / "desktop", app.home / "runtime"
    rules.Rules(desktop).put({"kind": "folder", "key": str(app.home.parent / "private"), "decision": "deny", "by": "settings"})

    def damage() -> None:
        db.close(runtime)
        (desktop / rules.FILE).write_text('{"form": 1, "rows": [', encoding="utf-8")
        (runtime / db.FILE).write_bytes(bytes(4096))
    app = opened(damage).open()
    until(lambda: len(_said(app)) == 2, what="both files told in the chat")
    (table,), (record,) = desktop.glob(f"{rules.FILE}.corrupted.*"), runtime.glob(f"{db.FILE}{db.DAMAGED}*")
    assert set(_said(app)) == {i18n.t("panels.damaged.rules", "en", file=table.name),
                               i18n.t("panels.damaged.chats", "en", file=record.name)}
    assert [row["decision"] for row in rules.Rules(desktop).rows()] == ["deny"]
    assert run_turn(app, "And now?", say("Still twice.")).reply == "Still twice."
    app = opened().open()
    assert len(_said(app)) == 2, "and not again at the next start"


@pytest.mark.parametrize("known", [True, False], ids=["read here before", "never read here"])
def test_a_slip_in_settings_json_is_told_with_its_line_and_no_other_service_hears_of_it(opened, model, known):
    app = opened()
    file = settingsfile.path(app.home)
    if known:
        assert app.workspace.config()["LLM_API_KEY"] == KEY
    else:
        Path(f"{file}{storage.LAST}").unlink(missing_ok=True)
    file.write_text(file.read_text(encoding="utf-8")[:40], encoding="utf-8")
    app.open()
    state = app.get("/api/state").json()
    assert (state["configured"], state["broken"]["kept"], state["broken"]["line"]) == (known, known, 2)
    assert app.get("/api/desk/data").json()["settings"]["broken"] == state["broken"]
    if known:
        assert run_turn(app, "Tides?", say("Twice a day.")).reply == "Twice a day."
    else:
        assert app.post("/api/chat", {"text": "Tides?"}).json()["error"] == "key_required" and not model.asked()
