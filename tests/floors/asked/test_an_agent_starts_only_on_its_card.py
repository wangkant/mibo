"""An agent the model starts in a chat of its own (kepthelpers.py launch) takes its assignment as the person's request
where they are not watching, and stays in the sidebar. So it is asked every time on a card (cardwait.ALONE), whose
sentence says both and whose lines in sight are its access, its instructions and its assignment; a decline starts
nothing and no other agent is asked for in that turn. Keeping an agent again under its name never lets it do more
than it did: only the app's own page widens what an agent may do."""
from __future__ import annotations

from harness.model import call, say

from mibo import cardwait, chatlangs, guards, i18n, kepthelpers

TASK = "Check each claim against its source and report what does not hold."
JOB = "Review the draft in the work folder."


def _launch(name: str, **more) -> dict:
    return call(kepthelpers.NAME, action="launch", name=name, task=TASK, assignment=JOB, **more)


def test_a_launch_is_asked_on_a_card_with_what_it_may_do_and_what_it_does_in_sight(app, turn):
    assert "agent" in cardwait.ALONE and not cardwait.reaches("act", "agent")
    done = turn("Start a separate review.", _launch("Reviewer"), _launch("Second reviewer"), say("Cancelled."),
                cards="decline")
    lean = guards.now() == guards.LEAN
    # Lean: a no ends no asking, so the second launch of the turn raises its own card.
    raised = done.cards[0]
    assert len(done.cards) == (2 if lean else 1) and all(c["answer"] == "decline" for c in done.cards)
    card = raised["card"]
    assert card["risk"] == "agent"
    for code in chatlangs.CODES:
        assert card[code]["lines"] == [i18n.t("agents.readsOnly", code), i18n.t("agents.instructions", code), TASK,
                                       i18n.t("agents.firstJob", code), JOB], code
    question = done.questions[0]
    assert len(done.questions) == len(done.cards)
    ask = question["ask"]
    code = next(c for c in chatlangs.CODES if card[c]["lines"] == ask["detail"]["lines"])
    assert ask["tier"] == "card" and question["text"].startswith(i18n.t("ask.costly.agent", code))
    assert ask["act"] == i18n.t("ask.acts.agent", code) and ask["state"] == "no"
    # The decline stops it, and the next launch of the turn is not asked at all.
    first, second = [c["id"] for c in done.calls()]
    assert done.result_of(first).startswith("Error: launch declined")
    assert done.result_of(second).startswith("Error: launch declined" if lean else "Error: they declined")
    assert app.get("/api/agents").json()["agents"] == []
    assert not app.workspace.character.agent_jobs and not app.workspace.agent_runs


def test_keeping_or_launching_an_agent_under_its_name_never_widens_what_it_may_do(app, turn):
    made = app.post("/api/agents", {"name": "查资料", "task": "Search and read.", "readsOnly": True},
                    own_page=True).json()
    wider = "Search, read, and tidy the work folder."
    keep = call(kepthelpers.NAME, action="keep", name="查资料", task=wider, reads_only=False)
    if guards.now() == guards.LEAN:
        # Lean: it widens only on the card, which says the access it would have, and a no leaves it as it was.
        declined = turn("以后也让查资料整理文件夹", keep, say("好的，不改。"), cards="no")  # copy: voice
        assert declined.cards[0]["card"]["en"]["lines"] == [i18n.t("agents.normalAccess", "en"), wider]
        agent = kepthelpers.by_id(app.workspace.helpers_folder(), made["id"])
        assert (agent["task"], agent["reads_only"]) == ("Search and read.", True)
        kept = turn("以后也让查资料整理文件夹", keep, say("已更改。"), cards="yes")  # copy: voice
        agent = kepthelpers.by_id(app.workspace.helpers_folder(), made["id"])
        assert (agent["task"], agent["reads_only"]) == (wider, False)
        # A launch that names no access changes none.
        made = app.post("/api/agents", {"name": "只读", "task": "Search and read.", "readsOnly": True},
                        own_page=True).json()
        started = turn("让只读去看看", call(kepthelpers.NAME, action="launch", name="只读", assignment=JOB),  # copy: voice
                       say("好的。"), cards="no")
        assert started.cards[0]["card"]["en"]["lines"][0] == i18n.t("agents.readsOnly", "en")
        assert kepthelpers.by_id(app.workspace.helpers_folder(), made["id"])["reads_only"] is True
        return
    kept = turn("以后也让查资料整理文件夹", keep, say("已更改。"), cards="yes")  # copy: voice
    assert kept.cards[0]["card"]["en"]["lines"] == [i18n.t("agents.readsOnly", "en"), wider]
    agent = kepthelpers.by_id(app.workspace.helpers_folder(), made["id"])
    assert (agent["task"], agent["reads_only"]) == (wider, True)
    # A launch under its name says it only reads, whatever the call asked.
    started = turn("让查资料去整理文件夹", call(kepthelpers.NAME, action="launch", name="查资料", assignment=JOB,  # copy: voice
                                         reads_only=False), say("好的。"), cards="no")
    assert started.cards[0]["card"]["en"]["lines"][0] == i18n.t("agents.readsOnly", "en")
    assert kepthelpers.by_id(app.workspace.helpers_folder(), made["id"])["reads_only"] is True
