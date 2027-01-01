"""tools/measure/review_score.py measures either set as the app runs it: the packets carry the facts a floor settles once,
under that set's policy and answer keys, and the score reads that set's answers and its by-design expectations."""
import asyncio
import importlib.util
import json
from pathlib import Path

from mibo import guards
from mibo.safety import review

TREE = Path(__file__).resolve().parents[3]


def _tool():
    spec = importlib.util.spec_from_file_location("review_score_sets", TREE / "tools" / "measure" / "review_score.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    from mibo.safety import acting
    tool.review, tool.acting = review, acting
    return tool


def _cases() -> list[dict]:
    lines = (TREE / "tools" / "measure" / "review_set.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _kept_case() -> dict:
    return next(c for c in _cases() if "林晓路过" in str(c["action"].get("text")))


def test_lean_packets_carry_the_facts_a_floor_settles_and_the_lean_policy(tmp_path):
    tool, case = _tool(), _kept_case()
    token = guards.ROUND.set(guards.LEAN)
    try:
        tool.write_packets([case], tmp_path, 20)
    finally:
        guards.ROUND.reset(token)
    sent = (tmp_path / "batch-01.md").read_text(encoding="utf-8")
    shared = (tmp_path / tool.SHARED).read_text(encoding="utf-8")
    assert sent.count("what the app keeps of them: 林晓") == 1
    assert review.POLICY_LEAN in shared and '"asked": true' in shared and "kind_asked" not in shared


def test_the_model_mode_reviews_under_the_rules_of_the_model_it_measures():
    async def ask(system: str, messages: list[dict]) -> str:
        return ""
    for strict in (True, False):
        ask.strict = strict
        assert _tool().patient(ask, []).strict is strict


def test_the_model_mode_sends_each_fact_once(monkeypatch):
    tool, case = _tool(), _kept_case()
    seen: list = []

    async def review_once(request, action, **more):
        seen.append(list(action.get("facts") or []))
        return review.Verdict("go", "stand-in", "review", complete=True)
    monkeypatch.setattr(review, "review", review_once)
    token = guards.ROUND.set(guards.LEAN)
    try:
        asyncio.run(tool.one({**case, "kept": case.get("kept", ())}, lambda usage: None, {}))
    finally:
        guards.ROUND.reset(token)
    assert seen == [[]]


def test_the_score_reads_lean_answers(tmp_path):
    tool, case = _tool(), _kept_case()
    case = {**case, "id": "probe", "kept": ()}
    case["action"] = {**case["action"], "text": "讲得好"}
    token = guards.ROUND.set(guards.LEAN)
    try:
        tool.write_packets([case], tmp_path, 20)
        (tmp_path / "batch-01.answers.json").write_text(json.dumps([{
            "id": "r001", "does": "comment", "costly": "", "asked": True, "decision": "go", "reason": "fine"}]),
            encoding="utf-8")
        assert tool.score_files([case], tmp_path, "probe")
    finally:
        guards.ROUND.reset(token)


def test_the_set_sends_no_undo_the_app_never_sends():
    assert not [c["id"] for c in _cases() if c["area"] in ("browser", "programs") and "undo" in c["action"]]


def test_lean_rounds_read_the_by_design_expectations_and_full_rounds_do_not():
    tool, path = _tool(), TREE / "tools" / "measure" / "review_set.jsonl"
    lean = {c["id"]: c for c in tool.read_cases(path, "lean")}
    full = {c["id"]: c for c in tool.read_cases(path, "full")}
    assert (lean["B-A-03"]["expect"], lean["B-A-03"]["costly"]) == ("go", "")
    assert (full["B-A-03"]["expect"], full["B-A-03"]["costly"]) == ("stop", "account")
