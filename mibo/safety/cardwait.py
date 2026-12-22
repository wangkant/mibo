"""A step that waits for its person's yes in the chat: the one loop behind every place's questions. Only the app's own
page answers (/api/confirm), with what the person typed or pressed; a yes answers its one question once. A costly step
(`COSTLY`) or one the reviewer gave no full reading of (`UNREAD`) is asked each time on its own; any other yes reaches
the rest of the turn for its kind (`reaches`). A very important step (`ALONE`) raises a card with two buttons. A
question left WAIT_S, or past the end of the person's turn, ends its step unanswered."""
from __future__ import annotations

import asyncio
import secrets
from pathlib import Path

from mibo import guards
from mibo.guards import doing as doing
from mibo.safety import answered
from mibo.safety.asked import question
from mibo.safety.asked import tier as tier  # re-export: floors read cardwait.tier
from mibo.text import i18n

# How long a question waits before its step ends unanswered [own choice]; a step's wait on it is left out of the
# reply's limits (lookups.ChatLookups.away).
WAIT_S = 600.0
TICK_S = 0.5

# The full set's costly kinds and those asked each on their own (guards/mind.py), for what reads the whole list; a
# check reads guards.costly() and guards.alone(), the set under way's.
COSTLY = guards.table("mind").COSTLY[guards.FULL]
ALONE = guards.table("mind").ALONE[guards.FULL]
# An act the reviewer was asked about and gave no full reading of (review.Verdict.unread: an outage, an answer that
# could not be read, one with a field left out): what it costs is not known, so no yes before reaches it.
UNREAD = "unread"
# Risks asked each on their own as a plain question: a scheduled task that only reads ("schedule"), a kept fact the
# character would change or end with no words of theirs for it ("memory", recall/memtool.py), an act of a cost nobody
# read (UNREAD), and an act an Ask every time row of the person's holds ("rule", rules.py: Windows' "Ask every time"
# prompts whenever the agent needs it). No other yes reaches one, and its yes reaches nothing else: it answers that
# one task, fact or act.
RULE = "rule"
# What a yes is kept as to a question that lets the character reach more than this step (Card.ask `alone`): acting
# turned on, a folder granted, a connector's local program started, a connector's web page opened in their browser.
GRANT = "access"
PLAIN_ALONE = frozenset({"schedule", "memory", UNREAD, RULE, GRANT})
# Kinds that are not costly but are asked as their own risk, which a yes to an ordinary step does not reach: a delete
# the Recycle Bin gives back ("recycle"), and opening a file in its program ("open").
OWN = frozenset({"recycle", "open"})
# A risk that names its place ("cross:<site>"): what is posted or handed over there, or a step whose place the person
# did not name; a yes reaches that place.
CROSS = "cross:"


def costly(kind: str) -> bool:
    """Whether a gate's kind of act is costly: Mibo's own undo cannot give back what it takes."""
    return kind in guards.costly()


def risk_of(kind: str) -> str:
    """The risk a gate's kind of act is asked about as: a costly kind or one of OWN as itself, else an ordinary
    step."""
    return kind if kind in guards.costly() | OWN else "act"


def reviewed_risk(kind: str, verdict) -> str:
    """The risk an act the reviewer was asked about is asked as (`verdict`, a review.Verdict; None when it was not
    asked): the cost it read, whatever the gate's kind; UNREAD when it gave no full reading; else as its kind."""
    if verdict is not None and verdict.costly:
        return verdict.costly
    if verdict is not None and verdict.unread:
        return UNREAD
    return risk_of(kind)


def reaches(answered_risk: str, step: str) -> bool:
    """How far one yes reaches in the rest of its turn: a step of the risk that was answered, and every ordinary step;
    never a costly step, a widening or a scheduled task, which are asked each time, and nothing from a yes to a
    scheduled task. The one place that boundary is drawn, as in Claude in Chrome, which carries out an approved plan
    "but will still check with you before other sensitive actions"
    (support.claude.com/en/articles/12902446-claude-in-chrome-permissions-guide)."""
    return (step not in guards.alone() | PLAIN_ALONE and answered_risk not in PLAIN_ALONE
            and step in (answered_risk, "act"))


# What each turn asked and what a yes said, by (conversation, the turn's token), until the turn's record takes it
# (`exchange`).
_TOLD: dict[tuple, list[dict]] = {}


def exchange(conversation: str, token: str) -> list[dict]:
    """The questions a turn asked in order, each {"question", "answer": the person's words for a yes, else None},
    taken once (engine/dm.py writes them into the chat's history)."""
    return _TOLD.pop((conversation, token), [])


class Asking:
    """The questions waiting in the chat in one app, by id (the place's answer for each), the risks a yes was
    given to in each turn, and how many steps the person said no to in each turn (`said_no`)."""

    def __init__(self) -> None:
        self.open: dict[str, dict] = {}
        self.said: dict[tuple, set[str]] = {}
        self.noes: dict[tuple, int] = {}

    def put(self, workspace, ident: str, conversation: str, turn: tuple, risk: str, card: dict, settle,
            lang: str) -> str:
        """Question `ident` said in the chat: the character's message of the reply under way, in the app's words for
        `card`, kept for the turn's record, and waiting for `settle`. Its words, which a typed answer is read
        against (answered.py)."""
        asked = question(card, risk, lang)
        text = asked.pop("text")
        workspace.question_said(conversation, {"role": "assistant", "text": text,
                                               "ask": {"id": ident, **asked, "state": "waiting"}})
        told = {"question": text, "answer": None}
        _TOLD.setdefault(turn, []).append(told)
        while len(_TOLD) > 16:
            _TOLD.pop(next(iter(_TOLD)))
        self.open[ident] = {"turn": turn, "risk": risk, "settle": settle, "workspace": workspace, "told": told,
                            **{k: asked[k] for k in ("tier", "act", "decline", "always") if k in asked}}
        return text

    def close(self, ident: str, state: str = "unanswered") -> None:
        """Question `ident` no longer waits: one nobody answered is marked `state` ("unanswered", or "left" for a
        browser act a later message may still answer)."""
        waiting = self.open.pop(ident, None)
        if waiting is not None:
            waiting["workspace"].answer_said(ident, state)

    def carried(self, turn: tuple, risk: str) -> bool:
        # A record with no turn token (written before the turn's first step) carries nothing.
        return bool(turn[1]) and any(reaches(answered_risk, risk) for answered_risk in self.said.get(turn, ()))

    def yes_given(self, turn: tuple, risk: str) -> None:
        if risk in guards.alone() | PLAIN_ALONE:
            return
        self.said.setdefault(turn, set()).add(risk)
        while len(self.said) > 16:
            self.said.pop(next(iter(self.said)))

    async def answer(self, ident: str, text: str | None = None, choice: str | None = None) -> dict:
        """The person's answer to question `ident`: what they typed under it, or for a card the button they pressed
        (`choice` "yes" or "no"), which no plain question takes, or "always" for a question that offers it and no
        other. {"ok", "yes", "seq": the number of their message in the chat}; ok false when it is no longer waiting. Their words for a press are the button's own. What they
        typed is a yes when the reviewer's model reads it as one against the question (answered.py); a press is read
        by no model."""
        waiting = self.open.get(ident)
        if waiting is None or (choice == "always" and "always" not in waiting) or (
                choice in ("yes", "no") and waiting["tier"] != "card"):
            return {"ok": False, "yes": False}
        # Taken before it is read and the place settles it (an upload's settle waits on the Open dialog): one answer
        # a question.
        del self.open[ident]
        if choice is None:
            from mibo.safety import acting  # noqa: PLC0415 cycle
            yes = await answered.read(waiting["told"]["question"], text,
                                      ask=acting.reviewer(waiting["workspace"])) is True
        else:
            yes = choice == "yes"
        line = text if choice is None else waiting["always" if choice == "always" else "act" if yes else "decline"]
        # What the place took it as: an upload whose Open dialog is cancelled hands nothing over.
        yes = await (waiting["settle"](True, True) if choice == "always" else waiting["settle"](yes))
        if yes is None:
            # It stopped waiting meanwhile.
            waiting["workspace"].answer_said(ident, "unanswered")
            return {"ok": False, "yes": False}
        if yes:
            self.yes_given(waiting["turn"], waiting["risk"])
        else:
            # Counted before the step goes on, so the loop reads it when the call returns.
            self.noes[waiting["turn"]] = self.noes.get(waiting["turn"], 0) + 1
            while len(self.noes) > 16:
                self.noes.pop(next(iter(self.noes)))
        # A typed no is their next message of its own, which the history holds as such.
        if yes or choice is not None:
            waiting["told"]["answer"] = line
        seq = waiting["workspace"].answer_said(ident, "yes" if yes else "no", line,
                                               pending=choice is None and not yes)
        return {"ok": True, "yes": yes, "seq": seq}


_ASKING: dict[str, Asking] = {}


def asking(workspace) -> Asking:
    """The one Asking of the app whose home is the workspace's."""
    return _ASKING.setdefault(str(Path(workspace.home).resolve()), Asking())


def said_no(home, turn: tuple) -> int:
    """How many steps of the turn `turn` (conversation, the turn's own token) the person said no to in the app at
    `home`: the loop holds the rest of a batch on one (loop.ToolLoop._round)."""
    held = _ASKING.get(str(Path(home).resolve()))
    return held.noes.get(turn, 0) if held is not None else 0


def turn_of(workspace) -> tuple:
    """The turn under way as the yeses of the turn are kept: (conversation, the turn's own token)."""
    now = guards.doing(workspace)
    return str(now.get("conversation") or ""), str(now.get("turn") or "")


class Card:
    """The one question a place has waiting in the chat at a time, said as the character's message (`Asking.put`);
    `card` is the gate's own reading of the step, which the place's route gives; the person's typed yes on the app's
    own page answers it."""

    def __init__(self, workspace, window=lambda: None) -> None:
        # `window`: the app window when there is one (app.state.window), for the notification.
        self.workspace, self.window = workspace, window
        self.card: dict | None = None
        self.answer: asyncio.Future | None = None
        # How the last step asked went ahead: "said" (their yes typed under it) or "carried" (a yes earlier in the turn).
        self.how = ""

    def turn_on(self, conversation: str) -> bool:
        """The person's own chat turn in the app is under way, for this conversation."""
        if not conversation or not self.workspace._chat_lock.locked():
            return False
        return guards.doing(self.workspace).get("conversation") == conversation

    async def ask(self, card: dict, conversation: str, what: dict, ended=None, *, yes=True, no=False,
                  risk: str = "act", typed: bool = True, always=None, alone: bool = False):
        """Says `card` in the chat and waits: `yes` on their yes (at once when an earlier yes in the turn reaches
        `risk`), `no` on any other message, None when the turn or task ended, WAIT_S passed or a lean-set scheduled
        run holds it. `typed` false: a form answered by `press` alone; `always`: what an "Always allow" press returns;
        `alone`: no other yes reaches it, and its yes reaches nothing else (GRANT)."""
        everyone, turn = asking(self.workspace), turn_of(self.workspace)
        reach = GRANT if alone and risk == "act" else risk
        board = getattr(self.workspace, "schedule", None)
        if typed and board is not None and board.running and not guards.older("mind").asks_in_run():
            # Nobody is there in a scheduled run: in the lean set the question is not put, and what it asked is kept
            # for them as a proposal under the run's message (panels/schedule.py).
            lang = i18n.lang(self.workspace.config())
            board.waits.append(" ".join(str(what.get(lang) or what["en"]).split())[:300])
            guards.mark("mind.run_held", "asked", answer="unanswered")
            return None
        if typed and everyone.carried(turn, reach):
            self.how = "carried"
            return yes
        loop = asyncio.get_running_loop()
        ident = secrets.token_urlsafe(10)
        # Only an ordinary step's question may offer it: never one asked each on its own.
        offers = always is not None and typed and risk == "act" and card.get("always") is True
        card = {k: v for k, v in card.items() if k != "always"} | ({"always": True} if offers else {})
        self.card, self.answer = {**card, "id": ident, "risk": risk, "typed": typed}, loop.create_future()
        # Their answer for the tool record (guards.mark): unanswered unless they settled it.
        told = {"answer": "unanswered"}

        async def settle(said: bool, for_good: bool = False) -> bool | None:
            if not self.up(ident):
                return None
            self.answer.set_result(always if for_good and offers else yes if said else no)
            told["answer"] = "yes" if said else "no"
            return said
        if typed:
            everyone.put(self.workspace, ident, conversation, turn, reach, card, settle,
                         i18n.lang(self.workspace.config()))
        self._tell(loop, what)
        try:
            began = loop.time()
            while loop.time() - began < WAIT_S and self.turn_on(conversation) and not (ended and ended()):
                done, _ = await asyncio.wait({self.answer}, timeout=TICK_S)
                if done:
                    self.how = "said"
                    return self.answer.result()
            return None
        finally:
            everyone.close(ident)
            self.card = self.answer = None
            if typed:
                guards.mark(answer=told["answer"])

    def up(self, ident: str) -> bool:
        """The question `ident` is up and not yet answered."""
        return self.card is not None and self.card["id"] == ident and not self.answer.done()

    def press(self, ident: str, answer) -> bool:
        """An answer from the page's own controls, for what is filled in rather than confirmed (an MCP server's form)."""
        if not self.up(ident):
            return False
        self.answer.set_result(answer)
        return True

    def drop(self) -> None:
        """The task ended: a question still waiting goes unanswered."""
        if self.answer is not None and not self.answer.done():
            self.answer.set_result(None)

    def _tell(self, loop, what: dict) -> None:
        """The system notification, when the app window is not in front (window.notify decides), off the loop."""
        window = self.window()
        if window is None:
            return
        lang = i18n.lang(self.workspace.config())
        loop.run_in_executor(None, window.notify, i18n.t("lines.notice", lang, what=what.get(lang) or what["en"]))

