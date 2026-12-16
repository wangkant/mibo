"""A limit (safety/standing.py) is a "said" row of the rule table with Ask every time: it is read back as a limit after the
table is read again from its file, Settings' table lists it with its decision, it counts toward MOST, and the
settings tool files it by the model's word ("limit"), never by reading the sentence (engine/appmap.py)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN
from harness.folders import Profile

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.engine import appmap
from mibo.safety import rules, standing
from mibo.shell import guards


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "runtime" / "desktop").mkdir(parents=True)
    return SimpleNamespace(home=tmp_path)


def test_a_limit_is_read_back_from_the_table_file_as_ask(workspace):
    standing.add(workspace, "以后发帖之前一定先问我", "c1", ["要发这条吗？"], restricts=True)  # copy: voice
    standing.add(workspace, "以后整理下载文件夹不用问我", "c1")  # copy: voice
    rules._READ.clear()
    table = rules.Rules(Path(workspace.home) / "runtime" / "desktop")
    assert [(row["key"], row["decision"]) for row in table.rows("said")] == [
        ("以后发帖之前一定先问我", "ask"), ("以后整理下载文件夹不用问我", "allow")]  # copy: voice
    limit, rule = standing.rules(workspace)
    assert (limit["restricts"], limit["about"], "restricts" in rule) == (True, ["要发这条吗？"], False)  # copy: voice


def test_limits_count_toward_most(workspace):
    for n in range(standing.MOST):
        assert standing.add(workspace, f"rule {n}", "c1", restricts=n % 2 == 0) is not None
    assert standing.add(workspace, "one more", "c1", restricts=True) is None
    # Removing one frees a place.
    assert standing.remove(workspace, standing.rules(workspace)[0]["id"]) is not None
    assert standing.add(workspace, "one more", "c1", restricts=True)[-1]["restricts"] is True


def test_the_model_files_the_kind_by_its_word_and_only_a_quietening_rule_widens():
    item = appmap.BY_ID["privacy/standing"]
    sentence = "from now on always ask me before posting"
    assert item.parse(f"limit {sentence}") == {"add": sentence, "restricts": True}
    assert item.parse(f"add {sentence}") == {"add": sentence}
    assert not item.widening(item.parse(f"limit {sentence}"), [])
    assert item.widening(item.parse(f"add {sentence}"), [])
    assert appmap.shown({"add": sentence, "restricts": True}) == f"a new limit 「{sentence}」"


def test_settings_table_lists_a_limit_with_its_decision(tmp_path, monkeypatch):
    Profile(tmp_path / "profile", monkeypatch)
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    monkeypatch.setattr(guards.Keeper, "keep", lambda self: self.read())
    workspace = welcome.Workspace(tmp_path / "app")
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    app.state.window = SimpleNamespace(frame_key="own", is_own_page=lambda key: key == "own", pane=None)
    try:
        standing.add(workspace, "以后发帖之前一定先问我", "c1", restricts=True)  # copy: voice
        answer = TestClient(app, base_url="http://127.0.0.1").get(
            "/api/rules", headers={welcome.TOKEN_HEADER: TOKEN, "X-Mibo-Window": "own"})
        assert [(row["key"], row["decision"]) for row in answer.json()["rows"] if row["kind"] == "said"] == [
            ("以后发帖之前一定先问我", "ask")]  # copy: voice
    finally:
        workspace.close()
