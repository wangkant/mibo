"""Acting switched off, turned on from inside the call that needs it.

While the one acting mode (safety/acting.py) is off, the tools of commands and files (shell/) and of other programs (desk/)
are still offered (search.py). When the reply model calls one, the call first asks in the chat, in the app's own
words, whether to turn the ability on and what still waits for the person's yes. Their typed yes sets the mode to
automatic review, and the call then runs and answers as it would have; any other message leaves it off and the call
answers with an Error line. Only the person's own message typed in the app's chat box answers it (safety/cardwait.py), and
the question waits only while their own turn is under way.
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from mibo.safety.cardwait import WAIT_S, Card
from mibo.text import i18n
from mibo.text.chatlangs import CODES

# What the waiting row and the step under the reply call the question (chat.js shows it on this name).
NAME = "turn_on"
# The abilities whose tools turn acting on, and what the model calls each; the person's words for them, the question
# and its line are in panels.turnOn.
FEATURES = {"computer": "Commands and files on this computer", "programs": "Operating other programs"}


def _named(feature: str, lang: str) -> str:
    return i18n.t(f"panels.turnOn.features.{feature}", lang)


def _who() -> str:
    return os.getenv("PERSONA_NAME", "").strip() or "Mibo"


def off(home: Path) -> list[str]:
    """The abilities switched off in this home, as FEATURES keys: all of them while the one mode is off."""
    from mibo.safety.acting import Modes
    return list(FEATURES) if Modes(Path(home) / "runtime" / "desktop").mode() == "off" else []


def card_of(feature: str) -> dict:
    """The question in every language of the interface; safety/asked.py says it in the one the page is in."""
    who = _who()
    return {"type": "turn_on", "feature": feature, **{code: {
        "title": i18n.t("panels.turnOn.title", code, name=_named(feature, code)),
        "lines": [i18n.t("panels.turnOn.line", code, who=who)]} for code in CODES}}


def switch(home: Path) -> None:
    """The same as the switch in Settings: the one mode set to automatic review."""
    from mibo.safety.acting import Modes
    Modes(Path(home) / "runtime" / "desktop").set("auto")


# ------------------------------------------------------------ the page's side

def mount(app, workspace, body) -> None:
    cards = Card(workspace, lambda: getattr(app.state, "window", None))
    home = Path(workspace.home)

    @app.post("/api/turnon/ask")
    async def turnon_ask(request: Request):
        """From the character's turn: the question for one ability, and the person's answer. Waits for it."""
        payload = await body(request)
        feature, conversation = payload.get("feature"), payload.get("conversation")
        if feature not in FEATURES or not isinstance(conversation, str):
            return JSONResponse({"error": "generic"}, status_code=400)
        if feature not in await asyncio.to_thread(off, home):
            return {"status": "on"}
        card = card_of(feature)
        yes = await cards.ask(card, conversation, {code: card[code]["title"] for code in CODES})
        if yes:
            await asyncio.to_thread(switch, home)
        return {"status": "on" if yes else "declined" if yes is False else "unanswered"}

    @app.get("/api/turnon/card")
    async def turnon_card():
        """The gate's reading of the question waiting, if any (said in the chat as the character's message (safety/cardwait.py); /api/confirm answers it)."""
        return {"card": cards.card}


# ----------------------------------------------------------- the agent's side

_SAID = {
    "declined": "Error: {area} is off; they chose to leave it off. Tell them in a sentence.",
    "unanswered": "Error: {area} is off; the question to turn it on got no answer. Tell them it needs their yes.",
}


async def use(agent, feature: str, folder: str, lookups) -> str:
    """The question for `feature` inside the call that needs it: "" once it is on, so the call goes on; else the
    Error line the call answers with. Commands and files turn on with the folder the call names, on the shell's
    own question (shell/panel.py enable)."""
    from mibo import today
    from mibo.web.browsed import _ask
    home = today.runtime_of(agent).parent
    ui = i18n.lang()
    computer = feature == "computer"
    lookups.doing("shell" if computer else NAME, i18n.t("panels.turnOn.waiting", ui))
    # Waiting on their answer is not the turn's model time.
    lookups.away_since = time.monotonic()
    try:
        outcome = await asyncio.to_thread(_ask, home, "POST", "/api/shell/enable" if computer else "/api/turnon/ask",
                                          WAIT_S + 30, json={"feature": feature, "folder": folder,
                                                             "conversation": lookups.conversation})
    finally:
        lookups.away_s, lookups.away_since = lookups.away(), None
    status = outcome.get("status") or "unanswered"
    # The step in the page's words; the model reads it in English (`told`, dm.py).
    what, told = (i18n.t("panels.turnOn.on" if status == "on" else "panels.turnOn.off", code,
                         name=_named(feature, code)) for code in (ui, "en"))
    lookups.trace.append({"tool": NAME, "status": status, "what": what, **({"told": told} if told != what else {})})
    return "" if status == "on" else _SAID.get(status, _SAID["unanswered"]).format(area=FEATURES[feature])
