"""A step that waits for its person's yes in the chat: the one loop behind every place's questions. Only the app's own
page answers (/api/confirm), with what the person typed or pressed; a yes answers its one question once. A costly step
(`COSTLY`) or one the reviewer gave no full reading of (`UNREAD`) is asked each time on its own; any other yes reaches,
for the rest of the turn, the one thing it was given for (`reaches`). A very important step (`ALONE`) raises a card with
two buttons. A question left WAIT_S, or past the end of the person's turn, ends its step unanswered."""
from __future__ import annotations

import asyncio
import secrets
from pathlib import Path

from mibo import guards
from mibo.guards import doing as doing
from mibo.safety import answered, crossing
from mibo.safety.asked import question
from mibo.safety.asked import tier as tier  # re-export: floors read cardwait.tier
from mibo.system import phone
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
# prompts whenever the agent needs it). No other yes reaches one, and its yes reaches nothing else: it answers that one
# task, fact or act.
RULE = "rule"
# What a yes is kept as to a question that lets the character reach more than this step (Card.ask `alone`): acting
# turned on, a folder granted, a connector's local program started, a connector's web page opened in their browser.
GRANT = "access"
PLAIN_ALONE = frozenset({"schedule", "memory", UNREAD, RULE, GRANT})
# Kinds that are not costly but are asked as their own risk, which a yes to an ordinary step does not reach: a delete
# the Recycle Bin gives back ("recycle"), and opening a file in its program ("open").
OWN = frozenset({"recycle", "open"})
# Places that are the step itself, or one repository's commits: a yes there answers the reviewer's doubt too.
ITSELF = ("run:", "git:")
# The answers a question may offer beside its yes and no, by the one risk it is offered at, each given by a press alone: this
# tool or site allowed from now on, and a scheduled task that acts run once now with the person there, before it is on.
OTHERS = {"always": "act", "once": "standing"}
# The risk of a command whose text came from material read in the turn (CROSS + "command").
CROSS = "cross:"


def costly(kind: str) -> bool:
    """Whether a gate's kind of act is costly: Mibo's own undo cannot give back what it takes."""
    return kind in guards.costly()


def costly_read(card: dict, read: dict) -> None:
    """The reviewer's reading on the card: what the act does, in the person's words, for the card to name it; a
    costly reading makes the card that cost's (order, delete, account, grant, bind), asked every time and never let
    through by a site's always-allow. A reviewer asked that gave no full reading leaves the act's cost unknown: the
    card is "unread", which no earlier yes reaches (UNREAD)."""
    if read.get("does"):
        card["does"] = read["does"]
    if read.get("costly"):
        card["kind"], card["skippable"] = read["costly"], False
    elif read.get("unread"):
        card["unread"] = True
    # A limit of theirs covers it: asked each time; what an earlier yes must have been given over (over_of); and why
    # it is asked, for the question to say.
    card.update({key: read[key] for key in ("limited", "over", "objections", "review") if key in read})


def risk_of(kind: str) -> str:
    """The risk a gate's kind of act is asked about as: a costly kind or one of OWN as itself, else an ordinary
    step."""
    return kind if kind in guards.costly() | OWN else "act"


def each_time(risk: str) -> bool:
    """Whether a step of this risk is asked every time, whatever was said before."""
    return risk in guards.alone() | PLAIN_ALONE or risk.startswith(CROSS)


def reviewed_risk(kind: str, verdict) -> str:
    """The risk an act the reviewer was asked about is asked as (`verdict`, a review.Verdict; None when it was not
    asked): the cost it read, whatever the gate's kind; UNREAD when it gave no full reading; RULE when a limit the person
    set covers it; else as its kind."""
    if verdict is not None and verdict.costly:
        return verdict.costly
    if verdict is not None and verdict.unread:
        return UNREAD
    if verdict is not None and verdict.limited:
        return RULE
    return risk_of(kind)


def reaches(answered_risk: str, step: str, at: str = "", place: str = "") -> bool:
    """How far one yes reaches in the rest of its turn: from the risk and the place it was given for (`at`) to a step of
    that risk in that place (`place`: "site:<site>", "window:<exe|title>", "tool:<server>", "run:<digest>",
    "git:<repository>", "share:<host>"); never to a costly step, a widening or a scheduled task, which are asked each time,
    and from a yes to a scheduled task to nothing. An ordinary yes that names no place reaches nothing. The one place that
    boundary is drawn, as in Claude in Chrome, which carries out an
    approved plan "but will still check with you before other sensitive actions"
    (support.claude.com/en/articles/12902446-claude-in-chrome-permissions-guide)."""
    if step in guards.alone() | PLAIN_ALONE or answered_risk in PLAIN_ALONE:
        return False
    return (answered_risk, at) == (step, place) != ("act", "")


def over_of(verdict, risk: str, place: str) -> tuple | None:
    """What an earlier yes must have been given over to answer the question of a step with that `verdict` too (code's
    findings: review.Verdict.objections); None where the reviewer itself doubts the step, whose question is its own: but for
    the very step or a repository's commits again (ITSELF), and a delete the Recycle Bin gives back."""
    if verdict is None:
        return ()
    return verdict.objections if verdict.by == "code" or risk == "recycle" or place.startswith(ITSELF) else None


# What each turn asked and what a yes said, by (conversation, the turn's token), until the turn's record takes it
# (`exchange`).
_TOLD: dict[tuple, list[dict]] = {}


def exchange(conversation: str, token: str) -> list[dict]:
    """The questions a turn asked in order, each {"question", "answer": the person's words for a yes, else None},
    taken once (engine/dm.py writes them into the chat's history)."""
    return _TOLD.pop((conversation, token), [])


def meanwhile(turn: tuple, doing: str, words: str) -> None:
    """What the person typed on the pill while a step ran (desk/panel.Desk.say), kept for the turn's record after what the
    character was at."""
    _TOLD.setdefault(turn, []).append({"question": doing, "answer": words})


def agreed(turn: tuple) -> list[dict]:
    """The questions the turn asked that the person said yes to, in order: {"question", "answer": their words}."""
    return [{"question": one["question"], "answer": one["answer"]} for one in _TOLD.get(turn, ()) if one.get("yes")]


class Asking:
    """The questions waiting in the chat in one app, by id (the place's answer for each), the risks and places a yes
    was given to in each turn, the steps the reviewer doubted in each, and how many steps the person said no to in each
    (`said_no`)."""

    def __init__(self) -> None:
        self.open: dict[str, dict] = {}
        self.said: dict[tuple, dict[tuple[str, str], set[str]]] = {}
        self.doubts: dict[tuple, set[str]] = {}
        self.noes: dict[tuple, int] = {}
        # The workspace of an app that is closing: no question waits there any longer.
        self.closing = None

    def put(self, workspace, ident: str, conversation: str, turn: tuple, risk: str, card: dict, settle,
            lang: str, place: str = "", over: tuple = ()) -> str:
        """Question `ident` said in the chat: the character's message of the reply under way, in the app's words for
        `card`, kept for the turn's record, and waiting for `settle`. Its words, which a typed answer is read
        against (answered.py). `risk` is what is lost, `place` what the yes names (`reaches`), `over` what code found of
        the act (review.Verdict.objections)."""
        asked = question(card, risk, lang)
        text = asked.pop("text")
        workspace.question_said(conversation, {"role": "assistant", "text": text,
                                               "ask": {"id": ident, **asked, "state": "waiting"}})
        told = {"question": text, "answer": None}
        _TOLD.setdefault(turn, []).append(told)
        while len(_TOLD) > 16:
            _TOLD.pop(next(iter(_TOLD)))
        self.open[ident] = {"turn": turn, "risk": risk, "place": place, "over": over, "settle": settle, "workspace": workspace,
                            "told": told, "decline": i18n.t("ask.decline", lang),
                            **{k: asked[k] for k in ("tier", "act", "decline", *OTHERS) if k in asked}}
        return text

    def close(self, ident: str, state: str = "unanswered") -> None:
        """Question `ident` no longer waits: one nobody answered is marked `state` ("unanswered", or "left" for a
        browser act a later message may still answer)."""
        waiting = self.open.pop(ident, None)
        if waiting is not None:
            waiting["workspace"].answer_said(ident, state)

    def carried(self, turn: tuple, risk: str, place: str = "", over: tuple | None = ()) -> bool:
        """Whether a yes given before in the turn answers a step's question too: one that `reaches` it, given over all that
        code finds of the step (`over`: over_of); never for None, the reviewer's own doubt."""
        # A record with no turn token (written before the turn's first step) carries nothing.
        return bool(turn[1]) and any(
            reaches(said, risk, at, place) and over is not None and given.issuperset(over)
            for (said, at), given in self.said.get(turn, {}).items())

    def yes_given(self, turn: tuple, risk: str, place: str = "", over: tuple = ()) -> None:
        if risk in guards.alone() | PLAIN_ALONE:
            return
        self.said.setdefault(turn, {}).setdefault((risk, place), set()).update(over)
        while len(self.said) > 16:
            self.said.pop(next(iter(self.said)))

    def doubted(self, turn: tuple, act: str) -> bool:
        """Whether the reviewer doubted `act` (one spelling of the whole step) before in the turn, which is remembered
        from now on: the step is then the person's to answer (review.settled `again`). True with no turn token, since
        nothing can be remembered under it."""
        if not turn[1]:
            return True
        doubts = self.doubts.setdefault(turn, set())
        before = act in doubts
        doubts.add(act)
        while len(self.doubts) > 16:
            self.doubts.pop(next(iter(self.doubts)))
        return before

    async def answer(self, ident: str, text: str | None = None, choice: str | None = None,
                     pasted: list | None = None) -> dict:
        """The person's answer to question `ident`: what they typed under it (what they only `pasted` is no yes), or
        the button they pressed (`choice` "yes" or "no"), whose yes no plain question takes, or one of OTHERS for a
        question that offers it and no other. {"ok", "yes", "seq": the number of their message in the chat}; ok false when it is no longer waiting. Their words for a press are the button's own. What they
        typed is a yes when the reviewer's model reads it as one against the question (answered.py); a press is read
        by no model."""
        waiting = self.open.get(ident)
        if waiting is None or (choice in OTHERS and choice not in waiting) or (
                choice == "yes" and waiting["tier"] != "card"):
            return {"ok": False, "yes": False}
        # Taken before it is read and the place settles it (an upload's settle waits on the Open dialog): one answer
        # a question.
        del self.open[ident]
        if choice is None:
            from mibo.safety import acting  # noqa: PLC0415 cycle
            by_hand = crossing.by_hand({"text": text, **crossing.marked(text, pasted)}).strip()
            yes = bool(by_hand) and await answered.read(waiting["told"]["question"], text,
                                                        ask=acting.reviewer(waiting["workspace"])) is True
        else:
            yes = choice == "yes"
        line = text if choice is None else waiting[choice if choice in OTHERS else "act" if yes else "decline"]
        # What the place took it as: an upload whose Open dialog is cancelled hands nothing over.
        yes = await (waiting["settle"](True, True) if choice in OTHERS else waiting["settle"](yes))
        if yes is None:
            # It stopped waiting meanwhile.
            waiting["workspace"].answer_said(ident, "unanswered")
            return {"ok": False, "yes": False}
        if yes:
            waiting["told"]["yes"] = True
            self.yes_given(waiting["turn"], waiting["risk"], waiting["place"], waiting["over"])
        else:
            # Counted before the step goes on, so the loop reads it when the call returns.
            self.noes[waiting["turn"]] = self.noes.get(waiting["turn"], 0) + 1
            while len(self.noes) > 16:
                self.noes.pop(next(iter(self.noes)))
        # A typed no is their next message of its own, which the history holds as such.
        if yes or choice is not None:
            waiting["told"]["answer"] = line
        seq = waiting["workspace"].answer_said(ident, "yes" if yes else "no", line,
                                               pending=choice is None and not yes,
                                               **({"pasted": pasted} if pasted else {}))
        return {"ok": True, "yes": yes, "seq": seq}


_ASKING: dict[str, Asking] = {}


def asking(workspace) -> Asking:
    """The one Asking of the app whose home is the workspace's."""
    return _ASKING.setdefault(str(Path(workspace.home).resolve()), Asking())


def held_in_run(workspace, what: str) -> bool:
    """Whether a question is kept for the person as a proposal under a scheduled run's message (panels/schedule.py), since
    nobody is there: in the lean set, and in any run held to what they watched; never in the run they watch."""
    board = getattr(workspace, "schedule", None)
    if board is None or not board.running or board.trial or (board.limit() is None and guards.older("mind").asks_in_run()):
        return False
    board.hold(what)
    guards.mark("mind.run_held", "asked", answer="unanswered")
    return True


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
                  risk: str = "act", place: str = "", typed: bool = True, always=None, alone: bool = False, verdict=None):
        """Says `card` in the chat and waits: `yes` on their yes (at once when an earlier yes in the turn reaches
        `risk`, what is lost, in `place`, what the yes names), `no` on any other message, None when the turn or task ended,
        WAIT_S passed or a lean-set scheduled run holds it. `typed` false: a form answered by `press` alone; `always`: what a press of the other answer the card offers (OTHERS) returns;
        `alone`: no other yes reaches it, and its yes reaches nothing else (GRANT); `verdict`: the review of the step."""
        everyone, turn = asking(self.workspace), turn_of(self.workspace)
        reach = GRANT if alone and risk == "act" else risk
        if typed and held_in_run(self.workspace, what.get(i18n.lang(self.workspace.config())) or what["en"]):
            return None
        if typed and everyone.carried(turn, reach, place, over_of(verdict, reach, place)):
            self.how = "carried"
            return yes
        loop = asyncio.get_running_loop()
        ident = secrets.token_urlsafe(10)
        # Only an ordinary step's question may offer an always: never one asked each on its own.
        offered = [key for key, asked_as in OTHERS.items() if card.get(key) is True and risk == asked_as]
        offers = always is not None and typed and bool(offered)
        card = {k: v for k, v in card.items() if k not in OTHERS} | (dict.fromkeys(offered, True) if offers else {})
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
                         i18n.lang(self.workspace.config()), place, () if verdict is None else verdict.objections)
        self._tell(loop, what, conversation)
        lang = i18n.lang(self.workspace.config())
        try:
            async with phone.told_when_away(self.workspace, what.get(lang) or what["en"], lang, conversation):
                began = loop.time()
                while (loop.time() - began < WAIT_S and self.turn_on(conversation)
                       and everyone.closing is not self.workspace and not (ended and ended())):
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

    def _tell(self, loop, what: dict, conversation: str) -> None:
        """The system notification, when the app window is not in front (window.notify decides), off the loop; a press on
        it opens the chat that asks."""
        window = self.window()
        if window is None:
            return
        lang = i18n.lang(self.workspace.config())
        room = self.workspace.room_of(conversation)
        to = f"chat/{room.id}" if room else "chat"
        loop.run_in_executor(None, window.notify, i18n.t("lines.notice", lang, what=what.get(lang) or what["en"]), False, "", to)

