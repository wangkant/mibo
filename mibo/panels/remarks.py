"""The remarks panel: the character now and then says a line of its own about what its person is doing.

Every EVERY_S, while the desktop character is there to say a line (PetWindow.heard), the loop reads what is in front on
this computer and, when `remarks.Pace` says a line is due, has the person's model write one (none without a model). It
goes into the main chat, and the pet takes it once, to say in a bubble; a line not taken within STALE_S is dropped."""
from __future__ import annotations

import asyncio
import traceback
from datetime import datetime

from fastapi import Request

from mibo.feed import life, profile, remarks
from mibo.system import activity, quiet

ERRORS: frozenset[str] = frozenset({"remarks_invalid"})
# A line the pet has not taken by then is about a moment gone.
STALE_S = 180


class Remarks:
    def __init__(self, workspace):
        self.ws = workspace
        self.started = life.clock()
        self.pace: remarks.Pace | None = None
        self.pending: dict | None = None
        # remarks.json as last read or written here, its only writer.
        self.state: dict | None = None
        # Whether there is a desktop character here, whether it would be heard now, and what tells it a line is waiting
        # (mount sets the three).
        self.available = lambda: False
        self.heard = lambda: False
        self.said = lambda: None
        # Set when the settings are saved: switched off, the loop sleeps until then.
        self.switched = asyncio.Event()

    def _state(self) -> dict:
        if self.state is None:
            self.state = remarks.load(self.ws.runtime())
        return self.state

    def settings(self) -> dict:
        """The switch, the programs never looked at, whether there is a character to say a line, and `fewer`: half as many
        lines, which is also what asking for fewer messages in the chat sets (profile.manner), so that it can be taken
        back here."""
        state = self._state()
        return {"on": state["on"], "ignore": state["ignore"], "available": self.available(),
                "fewer": profile.load(self.ws.runtime(), False)["fewer"]}

    def set_settings(self, payload: dict) -> dict:
        state = self._state()
        on, ignore = payload.get("on", state["on"]), payload.get("ignore", state["ignore"])
        fewer = payload.get("fewer")
        if (not isinstance(on, bool) or not isinstance(ignore, list) or not all(isinstance(n, str) for n in ignore)
                or not isinstance(fewer, (bool, type(None)))):
            raise ValueError("remarks_invalid")
        if fewer is not None:
            profile.edit(self.ws.runtime(), {"pace": "less" if fewer else "normal"})
        self.state = remarks.save(self.ws.runtime(), on=on, ignore=remarks.clean_ignore(ignore))
        if not on:
            self.pace = self.pending = None
        return self.settings()

    def take(self) -> dict:
        line, self.pending = self.pending, None
        return {"remark": line if line and life.clock() - line["at"] <= STALE_S else None}

    async def step(self, now: float) -> None:
        runtime = self.ws.runtime()
        state = self.state or await asyncio.to_thread(self._state)
        if not state["on"] or not self.heard():
            # Nobody to say a line: what is in front is not read, and no model is asked for one.
            self.pace = None
            return
        sample = await asyncio.to_thread(activity.sense, state["ignore"])
        if self.pace is None:
            # Started with the app, or when the switch was turned on.
            self.pace = remarks.Pace(max(self.started, now - remarks.EVERY_S))
        self.pace.see(now, *sample)
        count = remarks.today(state, now)
        known = await asyncio.to_thread(profile.load, runtime, False)
        due = self.pace.due(now, state["at"], count, known["fewer"])
        if due is None:
            return
        values = await asyncio.to_thread(self.ws.config)
        # How the person asked to be treated holds for the pet's lines too.
        manner = await asyncio.to_thread(profile.manner_rule, runtime)
        text = await remarks.write(self.ws.home, values, due, now, manner)
        if not text:
            # No model, or it failed: this line is let go, not asked for again at every tick.
            self.pace.done(due["kind"])
            return
        # Into the main chat first; while a reply is under way there it says False, and the line waits a tick.
        if not await self.ws.remark(text):
            return
        self.pace.done(due["kind"])
        self.state = await asyncio.to_thread(remarks.save, runtime, at=now,
                                             day=datetime.fromtimestamp(now).date().isoformat(), count=count + 1)
        self.pending = {"id": f"{int(now * 1000)}", "text": text, "activity": due["activity"], "at": int(now)}
        self.said()

    async def loop(self) -> None:
        while not self.ws.closed:
            await asyncio.sleep(remarks.EVERY_S)
            await quiet.wait()
            try:
                await self.step(life.clock())
                on = self._state()["on"]
            except Exception:
                traceback.print_exc()
                continue
            if not on:
                # Switched off: nothing is looked at until the settings are saved again.
                await self.switched.wait()
                self.switched.clear()


def mount(app, workspace, body) -> None:
    panel = Remarks(workspace)
    app.state.remarks = panel

    def available() -> bool:
        window = getattr(app.state, "window", None)
        return window is not None and window.pet

    def heard() -> bool:
        return available() and app.state.window.heard()

    def said() -> None:
        # The pet asks for the line at once, not at its next look (the window app only).
        window = getattr(app.state, "window", None)
        if window is not None:
            window.pet_look()

    panel.available, panel.heard, panel.said = available, heard, said

    @app.get("/api/remark/next")
    async def remark_next():
        # A video in a window in front, or a call: the pet keeps still, and the line waits for after it.
        if quiet.state()["video_front"] or activity.on_call():
            return {"remark": None, "wait": True}
        return {**panel.take(), "wait": False}

    @app.get("/api/remarks/settings")
    async def remarks_settings():
        return await asyncio.to_thread(panel.settings)

    @app.post("/api/remarks/settings")
    async def remarks_save(request: Request):
        saved = await asyncio.to_thread(panel.set_settings, await body(request))
        panel.switched.set()
        return saved
