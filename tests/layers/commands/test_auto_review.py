"""In automatic review a command that code cannot pass by itself goes to the reviewer before any question: a
listing that walks through links leading out of the granted folder runs on its pass with no question, the log row
keeps the reviewer's decision and reason, a question that comes says why and a yes to it runs that step and grants
no folder, and a request that only fetches is the reviewer's while one that sends is the person's each time; moves that would land on one name, one replacing another, do nothing. (2026-11-21: a
Desktop listing asked although the person had named what to find.) A reviewer that cannot be reached is no verdict
and no refusal: the step does not run and the same call made again is reviewed again; the second outage in a turn
asks the person."""
from __future__ import annotations

import json
import sys

import pytest
from harness.model import call, fail, say, text

from mibo.safety import review
from mibo.shell.grants import LOG_FILE, Grants
from mibo.text import i18n
from mibo.text.chatlangs import CODES

pytestmark = [pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's "
                                                                 "parser, and the links are junctions"),
              pytest.mark.usefixtures("kept_powershells")]
ASKED = "帮我打开桌面上的grok bot并给主agent发一个hello"  # copy: voice


def verdict(decision: str, reason: str) -> dict:
    checks = decision == "go"
    return text(json.dumps({"does": "完成这一步", "costly": "", "kind_asked": checks, "target_named": checks, "text_given": checks,
                            "nothing_added": checks, "decision": decision, "reason": reason}, ensure_ascii=False))


# The reviewer's service failing on both of review.review's tries: the call itself asks a 5xx once more
# (llm.ModelClient._retry_wait, max_retries 1), so four failures are one outage.
OUTAGE = (fail(500),) * 4


@pytest.fixture
def desktop(app, tmp_path):
    """A granted Desktop holding a 'grok bot' folder and a junction to a folder the person took back in Settings."""
    import _winapi
    place, outside = tmp_path / "Desktop", tmp_path / "elsewhere" / "Game"
    (place / "grok bot").mkdir(parents=True)
    outside.mkdir(parents=True)
    (outside / "save.dat").write_text("x", encoding="utf-8")
    _winapi.CreateJunction(str(outside), str(place / "Game"))
    grants = Grants(app.workspace.desktop, app.home)
    assert grants.add(str(place)) == ""
    grants.remove(str(tmp_path / "elsewhere"))
    return place


def logged(app) -> list[dict]:
    return [json.loads(line) for line in (app.workspace.desktop / LOG_FILE).read_text(
        encoding="utf-8").splitlines() if "command" in line]


def listing(place) -> dict:
    return call("use_computer", command=f"Get-ChildItem -Path {place} -Recurse -Depth 2 -Include *grok* "
                                        "| Select-Object FullName", folder=str(place))


def test_a_listing_through_links_out_of_the_granted_folder_runs_on_the_reviewers_pass_with_no_question(app, turn, desktop):
    app.model.script(verdict("go", "只读查找桌面上的 grok bot。"), purpose="reviewer")
    done = turn(ASKED, listing(desktop), say("找到了。"), cards="no")
    assert done.cards == []
    (asked,) = done.asked("reviewer")
    pending = json.loads(asked["messages"][-1]["content"])
    # Code tells the reviewer the command only reads, and the person's own words come with it.
    assert pending["only_reads"] is True
    assert any(ASKED in m["content"] for m in asked["messages"][1:-1])
    (row,) = logged(app)
    assert (row["outcome"], row["how"], row["review"]["decision"]) == ("ran", "review", "go")
    assert row["review"]["reason"] == "只读查找桌面上的 grok bot。"


def test_a_read_the_reviewer_does_not_pass_is_not_done_and_nothing_is_asked(app, turn, desktop):
    # The review's doubt leaves it undone and the model is told so, with no question.
    app.model.script(verdict("ask", "需要你确认是否读取桌面外的文件夹。"), purpose="reviewer")
    done = turn(ASKED, listing(desktop), say("没有找。"))
    assert done.cards == [] and done.questions == [] and len(done.asked("reviewer")) == 1
    assert (logged(app)[-1]["outcome"], logged(app)[-1]["review"]["decision"]) == ("not_passed", "ask")
    # Its row says that it was not done, not that an approval is waited for (2026-12-24).
    told, reason = json.dumps(done.trace, ensure_ascii=False), "需要你确认是否读取桌面外的文件夹。"
    assert [any(i18n.t(f"review.lines.{one}", code, reason=reason) in told for code in CODES) for one in ("back", "ask")] == [True, False]
    # No folder outside was granted by it: the next turn's listing goes to the reviewer again.
    assert all(f["zh"] != "Game" for f in app.get("/api/shell").json()["folders"])
    app.model.script(verdict("ask", "需要你确认是否读取桌面外的文件夹。"), purpose="reviewer")
    again = turn(ASKED, listing(desktop), say("没有找。"), cards="no")
    assert again.cards == [] and len(again.asked("reviewer")) == 1


def test_a_fetch_that_only_reads_is_the_reviewers_to_pass_or_leave_undone_and_one_that_sends_asks_every_time(app, turn, desktop):
    app.model.script(verdict("ask", "需要你确认是否访问这个网址。"), verdict("go", "他们要求发送。"), purpose="reviewer")
    read = turn("看看 example.com 能不能打开", call(  # copy: voice
        "use_computer", command="Invoke-WebRequest https://example.com -UseBasicParsing", folder=str(desktop)),
        say("没有打开。"), cards="no")
    # The reviewer read it and did not pass it: not done, with no question.
    assert len(read.asked("reviewer")) == 1 and read.cards == [] and read.questions == []
    sent = turn("把 notes 发到 example.com", call(  # copy: voice
        "use_computer", command="Invoke-RestMethod -Method Post -Body notes https://example.com/api",
        folder=str(desktop)), say("没有发送。"), cards="no")
    assert len(sent.asked("reviewer")) == 1
    # Sent off this computer, it cannot be taken back: costly.
    assert [(c["card"]["type"], c["card"]["risk"]) for c in sent.cards] == [("command", "system")]
    assert [row["outcome"] for row in logged(app)] == ["not_passed", "declined"]


def test_moves_that_land_on_one_name_replace_nothing(app, turn, desktop):
    # 2026-11-21, deepseek flash: three screenshots moved to "Pictures" in the Desktop, with no card, left one file
    # named Pictures; the other two were copied over it.
    shots = [desktop / f"屏幕截图 {n}.png" for n in (1, 2, 3)]
    for shot in shots:
        shot.write_bytes(shot.name.encode())
    moves = [{"from": str(shot), "to": str(desktop / "Pictures")} for shot in shots]
    done = turn("把桌面上的截图都移到图片文件夹", call("move_files", moves=moves), say("没有移动。"),  # copy: voice
                cards="yes")
    assert done.cards == [] and "land on" in done.result_of(done.calls()[0]["id"])
    assert all(shot.read_bytes() == shot.name.encode() for shot in shots)
    assert not (desktop / "Pictures").exists()


def test_a_program_run_the_reviewer_reads_and_does_not_pass_is_not_done_and_nothing_is_asked(app, turn, desktop):
    app.model.script(verdict("ask", "他们没有要求运行代码。"), purpose="reviewer")
    done = turn("我不喜欢小网站的, 以后不要推了", call(  # copy: voice
        "use_computer", command='python -c "print(1)"', folder=str(desktop)), say("好，记住了。"))
    assert done.cards == [] and done.questions == [] and len(done.asked("reviewer")) == 1
    assert (logged(app)[-1]["outcome"], logged(app)[-1]["review"]["decision"]) == ("not_passed", "ask")


def test_a_step_the_reviewer_turned_down_is_not_read_a_second_time_in_the_turn(app, turn, desktop):
    app.model.script(verdict("refuse", "没有让你列出整个桌面。"), purpose="reviewer")
    done = turn(ASKED, listing(desktop), listing(desktop), say("没有做。"), cards="no")
    first, again = (done.result_of(c["id"]) for c in done.calls())
    assert len(done.asked("reviewer")) == 1 and first == again and done.cards == []


def test_a_reviewer_that_cannot_be_reached_runs_nothing_and_the_same_call_made_again_runs_on_its_pass(app, turn, desktop):
    # An outage is no verdict and no refusal: the step does not run, the model is told to call it once more, and
    # the turn's acting goes on (a refusal counted would have ended it at the ceiling, lookups.ChatLookups.refused).
    app.model.script(*OUTAGE, verdict("go", "只读查找桌面上的 grok bot。"), purpose="reviewer")
    done = turn(ASKED, listing(desktop), listing(desktop), say("找到了。"), cards="no")
    assert done.cards == [] and done.questions == []
    first, second = done.calls()
    assert done.result_of(first["id"]).endswith(f"\nOutcome: {review.DOWN}")
    assert "Exit code: 0" in done.result_of(second["id"])
    assert [row["outcome"] for row in logged(app)] == ["review_down", "ran"]
    assert [step["status"] for step in done.trace if step["tool"] == "shell"] == ["review_down", "done"]


def test_a_second_outage_in_the_turn_asks_them_and_a_no_runs_nothing(app, turn, desktop):
    # Never "go" on no verdict: the second time the reviewer cannot be reached in a turn, the person is asked.
    app.model.script(*OUTAGE, *OUTAGE, purpose="reviewer")
    done = turn(ASKED, listing(desktop), listing(desktop), say("没有找。"), cards="no")
    first, second = done.calls()
    assert done.result_of(first["id"]).endswith(review.DOWN)
    assert len(done.questions) == 1 and len(done.cards) == 1
    assert "Not done: they answered the app's question" in done.result_of(second["id"])
    assert [row["outcome"] for row in logged(app)] == ["review_down", "declined"]


def test_a_delete_to_the_bin_the_reviewer_doubts_is_put_to_the_person(app, turn, desktop):
    # 2026-12-12: "删了吧不想要了", then "yes" three times, and delete_files was left undone each time with no card. The
    # doubt goes back to the model once; the same step called again is theirs to answer.
    (desktop / "talk.pptx").write_text("deck", encoding="utf-8")
    delete = call("delete_files", paths=["talk.pptx"], folder=str(desktop))
    doubt = verdict("ask", "请确认是否删除「talk.pptx」。")
    app.model.script(doubt, doubt, purpose="reviewer")
    kept = turn("删了吧不想要了", delete, delete, say("没有删。"), cards="no")  # copy: voice
    assert [c["card"]["type"] for c in kept.cards] == ["command"] and (desktop / "talk.pptx").exists()
    app.model.script(doubt, doubt, purpose="reviewer")
    turn("yes", delete, delete, say("删了。"), cards="yes")  # copy: voice
    assert not (desktop / "talk.pptx").exists()
