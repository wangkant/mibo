"""A step that waits for its person's yes in the chat: the one loop behind the asks of commands and files
(shell/panel.py), turning acting on (turnon.py), settings (appmap.py), other programs (desk/panel.py), MCP servers
(mcp_hub.py), acts in the app's browser (panels/browser.py), scheduled tasks made on from the chat
(panels/schedule.py) and a forget typed in the chat (memory.py, its card mounted by chatroutes.py).

The question and its answer are conversation. The app says in the chat what the step will do, in its own reading
of the step (asked.py: what, where and how much, never the model's text), as the character's message of the reply
under way (workspace.question_said), and the turn waits. The person answers in the chat box in their own words,
which join the chat as their message (workspace.answer_said): a reply the model reads as a yes to the step, in any
language (answered.py: it sees the question and the reply alone), runs the step and the reply goes on after it;
anything else, or no reading at all, is a no for that step, the reply ends without it, and their words are then
answered as the ordinary message they are (workspace.chat `answering`), so the character reads the question and
the reply and may take the step again, which asks again. The model's later turns read the question and a yes in
the chat's history (`exchange`, dm.py). Only the app's own page can answer (/api/confirm, the window's key), and
only with what the person typed in its chat box or a press of a card's button: page text, tool results, files, MCP
output and the model's words never reach that route. A yes answers the one question it was typed under, by its id,
once; a step whose content changes after it is asked again (shell/panel.py checks).

Two tiers, by the step's risk alone (`tier`): an ordinary question is a plain message, answered by typing; a very
important step (`ALONE`) raises a card in the chat, its decisive facts in its sentence and two buttons, one naming
the act (the app's words, from the step's facts) and one that declines; a press is the answer, with no model call,
and a typed yes answers it too. A click costs attention, so only these ask for one.

One plain question offers a press as well: a connector tool Settings would let the person always allow (mcp_hub.py
`_may_always`) shows a reply "Always allow {tool}" under its question. Only that press gives it (choice "always" on
/api/confirm, the window's key); typed words, however they read, answer yes or no for the one call [own choice:
press only; Claude's "Always allow" is a button of the prompt too].

The asking rule, decided here and in the gates, never by the model:
- A costly step (`COSTLY`: what Mibo's own undo cannot give back: paying, a deletion nothing restores, the account
  itself, handing over access or private details, a binding submission, this computer past the checkpoint) is asked
  every time, each on its own: no earlier yes, no standing request and no reviewer covers it. Secrets (passwords,
  codes, payment details) are typed by the person alone; the gates never type them.
- A scheduled task the chat would make on that waits for them (panels/schedule.py) is asked each time, its yes for
  that one task alone: on a card when each run acts by itself ("standing"), else as a plain question ("schedule").
- A step the person did not ask for, or one whose place the person did not name after the turn read outside or
  local material (crossing.py), is asked once; that yes reaches the rest of the turn for its own kind (`reaches`).
- A step the reviewer was asked about and gave no full reading of (an outage, an answer it could not read, a field
  left out: `UNREAD`) is of a cost nobody read: it is asked on its own, and no earlier yes reaches it.
- Every other step the person asked for runs to the end with no question.

So a step in automatic review has three outcomes. It runs by rule: a read of a place that is not protected
(shell/grants.py Places.blocked, the open places of Grants.open), a change undo gives back in an open place, a page's
own requests to its own site carrying nothing of the person's beyond their words for that site (web/opheld.py). It
runs once the reviewer passes it (review.py). Or it is asked, as above. A command the reviewer reads and does not
pass is not done, and the tool tells the model so; it never becomes a question (Claude Code's auto mode blocks and
tells the model, with no prompt). One the reviewer gives no answer for is asked, unless it is a read or a move the
checkpoint keeps (shell/panel.py UNDONE), which is then not done either.

Presence is the app running with the person's own chat turn under way for that conversation, not the page in view.
A question stays until it is answered or the turn is stopped. When the app window is not in front the system
notification says so once (window.notify), and the pet's line shows that a reply is awaited (petline.js). A
question left WAIT_S ends its step unanswered, and the reply offers “Continue” (activity.js), which asks again.
"""
from __future__ import annotations

import asyncio
import json
import secrets
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from . import i18n

# How long a question waits before its step ends unanswered [own choice]; a step's wait on it is left out of the
# reply's limits (loop.ChatLookups.away).
WAIT_S = 600.0
TICK_S = 0.5

# The kinds that are costly, whether code's floor decides them (web/gate.py, desk/gate.py, mcp_floor.hard, the shell's
# panel) or the reviewer reads them (review.py `costly`): money paid or spent ("order"), a deletion nothing restores
# ("delete"), the account itself ("account"), access or private details handed over ("grant"), a binding submission
# ("bind"), a program's or the system's settings ("setting"), and this computer past what the turn's checkpoint and the
# Recycle Bin give back ("system": an install, a command that deletes, overwrites or sends by a program or a switch, a
# step the app cannot read).
COSTLY = frozenset({"order", "delete", "account", "grant", "bind", "setting", "system"})
# Risks asked each on their own, every time: the costly kinds, a change that widens the character's own
# permissions (crossing.widening), a scheduled task that acts by itself each run ("standing", panels/schedule.py),
# an agent started in a chat of its own on an assignment that runs as their request ("agent", kepthelpers.py),
# and a delete of a critical place to the Recycle Bin ("critical", shell/panel.py `critical`): Claude Code asks for
# those every time, and no allow rule, hook or bypass mode approves one (code.claude.com/docs/en/permission-modes).
ALONE = COSTLY | {"widen", "standing", "agent", "critical"}
# An act the reviewer was asked about and gave no full reading of (review.Verdict.unread: an outage, an answer that
# could not be read, one with a field left out): what it costs is not known, so no yes before reaches it.
UNREAD = "unread"
# Risks asked each on their own as a plain question: a scheduled task that only reads ("schedule"), a kept fact the
# character would change or end with no words of theirs for it ("memory", memtool.py), an act of a cost nobody
# read (UNREAD), and an act an Ask every time row of the person's holds ("rule", rules.py: Windows' "Ask every time"
# prompts whenever the agent needs it). No other yes reaches one, and its yes reaches nothing else: it answers that
# one task, fact or act.
RULE = "rule"
PLAIN_ALONE = frozenset({"schedule", "memory", UNREAD, RULE})
# Kinds that are not costly but are asked as their own risk, which a yes to an ordinary step does not reach: a delete
# the Recycle Bin gives back ("recycle"), and opening a file in its program ("open").
OWN = frozenset({"recycle", "open"})
# A risk that names its place ("cross:<site>"): a step whose place the person did not name; a yes reaches that place.
CROSS = "cross:"


def costly(kind: str) -> bool:
    """Whether a gate's kind of act is costly: Mibo's own undo cannot give back what it takes."""
    return kind in COSTLY


def risk_of(kind: str) -> str:
    """The risk a gate's kind of act is asked about as: a costly kind or one of OWN as itself, else an ordinary
    step."""
    return kind if kind in COSTLY | OWN else "act"


def reviewed_risk(kind: str, verdict) -> str:
    """The risk an act the reviewer was asked about is asked as (`verdict`, a review.Verdict; None when it was not
    asked): the cost it read, whatever the gate's kind; UNREAD when it gave no full reading; else as its kind."""
    if verdict is not None and verdict.costly:
        return verdict.costly
    if verdict is not None and verdict.unread:
        return UNREAD
    return risk_of(kind)


def reaches(answered: str, step: str) -> bool:
    """How far one yes reaches in the rest of its turn: a step of the risk that was answered, and every ordinary step;
    never a costly step, a widening or a scheduled task, which are asked each time, and nothing from a yes to a
    scheduled task. The one place that boundary is drawn, as in Claude in Chrome, which carries out an approved plan
    "but will still check with you before other sensitive actions"
    (support.claude.com/en/articles/12902446-claude-in-chrome-permissions-guide)."""
    return step not in ALONE | PLAIN_ALONE and answered not in PLAIN_ALONE and step in (answered, "act")


def tier(risk: str) -> str:
    """How a step's question shows in the chat: "card" for a very important one (ALONE), else "plain"."""
    return "card" if risk in ALONE else "plain"


# What each turn asked and what a yes said, by (conversation, the turn's token), until the turn's record takes it
# (`exchange`).
_TOLD: dict[tuple, list[dict]] = {}


def exchange(conversation: str, token: str) -> list[dict]:
    """The questions a turn asked in order, each {"question", "answer": the person's words for a yes, else None},
    taken once (dm.py writes them into the chat's history)."""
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
        from .asked import question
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
        return bool(turn[1]) and any(reaches(answered, risk) for answered in self.said.get(turn, ()))

    def yes_given(self, turn: tuple, risk: str) -> None:
        if risk in ALONE | PLAIN_ALONE:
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
            from . import acting, answered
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


def doing(workspace) -> dict:
    """The app's record of the chat turn under way (loop.ChatLookups): {"conversation", "turn", ...}, or {}."""
    try:
        return json.loads((Path(workspace.home) / "runtime" / "desktop" / "chat-doing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def turn_of(workspace) -> tuple:
    """The turn under way as the yeses of the turn are kept: (conversation, the turn's own token)."""
    now = doing(workspace)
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
        return doing(self.workspace).get("conversation") == conversation

    async def ask(self, card: dict, conversation: str, what: dict, ended=None, *, yes=True, no=False,
                  risk: str = "act", typed: bool = True, always=None):
        """Says `card` in the chat and waits: `yes` on the person's typed yes (or at once when a yes earlier in the
        turn reaches this risk; never for a costly one), `no` on any other message, None when the turn ended,
        `ended()` says the task did, or WAIT_S passed. `what` names it for the notification, by language code, "en"
        always among them. With `typed` false it is something they fill in rather than confirm (an MCP server's
        form), answered by `press` alone and not said as a message. `always`: what a press of the question's
        "Always allow" reply returns; without it the question offers none, whatever the card says."""
        everyone, turn = asking(self.workspace), turn_of(self.workspace)
        if typed and everyone.carried(turn, risk):
            self.how = "carried"
            return yes
        loop = asyncio.get_running_loop()
        ident = secrets.token_urlsafe(10)
        # Only an ordinary step's question may offer it: never one asked each on its own.
        offers = always is not None and typed and risk == "act" and card.get("always") is True
        card = {k: v for k, v in card.items() if k != "always"} | ({"always": True} if offers else {})
        self.card, self.answer = {**card, "id": ident, "risk": risk, "typed": typed}, loop.create_future()

        async def settle(said: bool, for_good: bool = False) -> bool | None:
            if not self.up(ident):
                return None
            self.answer.set_result(always if for_good and offers else yes if said else no)
            return said
        if typed:
            everyone.put(self.workspace, ident, conversation, turn, risk, card, settle,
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


def mount(app, workspace, body) -> None:
    from .panels.runtime import WINDOW_HEADER

    @app.post("/api/confirm")
    async def confirm(request: Request):
        """The person's answer to a step waiting on their yes: from the app's own page on this computer alone, never
        from the service. {"id", "text"}: what they typed in the chat box; or {"id", "choice": "yes" | "no"}: a
        card's button; {"id", "choice": "always"}: the "Always allow" reply of a question that offers it. -> {"ok", "yes", "seq"}: their message joins the chat as number `seq`. A message not read as a
        yes (answered.py) is a no for that step, and the page then sends it on with `answering` = seq, to be answered
        as the ordinary message it is (workspace.chat)."""
        window = getattr(app.state, "window", None)
        if window is not None and not window.is_own_page(request.headers.get(WINDOW_HEADER, "")):
            return JSONResponse({"error": "local_only"}, status_code=403)
        payload = await body(request)
        ident, text, choice = payload.get("id"), payload.get("text"), payload.get("choice")
        if not isinstance(ident, str) or (choice not in ("yes", "no", "always") if "choice" in payload
                                          else not isinstance(text, str)):
            return JSONResponse({"error": "generic"}, status_code=400)
        # Held to the length of any message, as a no is then sent on to the model (workspace.chat).
        if isinstance(text, str) and len(text) > 8000:
            return JSONResponse({"error": "invalid_message"}, status_code=400)
        return await asking(workspace).answer(ident, text if choice is None else None, choice)
