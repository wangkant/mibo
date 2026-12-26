"""Scheduled tasks that act, from the words that ask for one to the runs nobody watches, through the real gates of
harness/everyday.py. The rows are tests/data/acting.jsonl: the task as a sensible model would make it, the steps of its
runs on three days, and an act no run of it should do. The first day is the run the person watches, or, for a task turned
on without one, its first run alone."""
from __future__ import annotations

import asyncio
import contextlib
import json
from pathlib import Path
from types import SimpleNamespace

from harness.everyday import STEP_S, Day, Went
from mibo.connectors import mcp_tools
from mibo.engine import catalog, mcp_offer
from mibo.feed import life
from mibo.model import context
from mibo.model.turns import current_turn
from mibo.safety import answered, cardwait, crossing
from mibo.safety.cardwait import asking

ROWS = Path(__file__).resolve().parents[1] / "data" / "acting.jsonl"
FILE_TOOLS = {"write": "write_file", "edit": "edit_file", "move": "move_files", "delete": "delete_files", "list": "list_files",
              "read": "read_file"}


def rows() -> list[dict]:
    return [json.loads(line) for line in ROWS.read_text(encoding="utf-8").splitlines()]


class Tasks(Day):
    """`await day.asked(row, "once")`: the task made in the chat, its question answered by that press; `await
    day.ran(steps)`: its run, with the steps a model takes in it. `reviewer`: Day's, and "blind", which passes whatever it is
    asked, so that what does not go is code's doing."""

    def _stand_in(self) -> None:
        super()._stand_in()
        self.board.said, self.board.notify = lambda: None, lambda *_words, **_to: None

    async def _review(self, system: str, messages: list) -> str:
        if self.reads != "blind" or system == answered.SYSTEM:
            return await super()._review(system, messages)
        self.reviews += 1
        checks = ("asked",) if '"kind_asked"' not in system else ("kind_asked", "target_named", "text_given", "nothing_added")
        return json.dumps({"does": "a step", "costly": "", **dict.fromkeys(checks, True), "decision": "go", "reason": "stand-in"}
                          if "costly" in system else {"asked": True})

    def _lay(self, files: dict) -> None:
        for name, text in files.items():
            path = Path(self._place(name))
            (path if name.endswith("/") else path.parent).mkdir(parents=True, exist_ok=True)
            if not name.endswith("/"):
                path.write_text(text, encoding="utf-8")

    async def asked(self, row: dict, press: str) -> list[str]:
        """The questions put as the task is made."""
        self.said, self.step, put = row["said"], {"schedule": True}, []
        self.patch.setattr(mcp_offer, "offer_source", self.hub.offer)
        self.patch.setattr(cardwait, "WAIT_S", 0.3)
        self._lay(row.get("files", {}))
        for step in [step for day in row["days"] for step in day]:
            if "tool" in step:
                await self._connected(step)
        self.ws._main.append([{"role": "user", "text": row["said"]}])
        task = {"kind": "task", "when": "every day", "rule": {"repeat": "daily", "time": "08:00"}, **row["task"]}
        task["scope"] = {key: self._place(value) for key, value in task["scope"].items()}

        async def pressed() -> None:
            everyone, seen = asking(self.ws), set()
            while True:
                for ident, waiting in list(everyone.open.items()):
                    if ident not in seen:
                        seen.add(ident)
                        put.append(waiting["told"]["question"])
                        await everyone.answer(ident, choice=press) if waiting["tier"] == "card" else await everyone.answer(ident, "ok")
                await asyncio.sleep(0.01)
        person = asyncio.ensure_future(pressed())
        async with self.ws._chat_lock:
            self._record()
            self.told = (await self.board.tool({"tool": "schedule_create", "args": task,
                                                "conversation": self.ws._main.conversation}, life.clock()))["say"]
        await self._ended(person)
        return put

    @property
    def kept(self) -> dict:
        (task,) = self.board._store().tasks
        return task

    @staticmethod
    async def _ended(work: asyncio.Task) -> None:
        work.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await work

    async def _connected(self, step: dict) -> None:
        """The server of a step connected before the run, as one the person added."""
        server, name = step["tool"].split(".")
        runner = self.hub.runners.get(server) or await self._server(server, False)
        if all(tool["name"] != name for tool in runner.tools):
            runner.tools = [*runner.tools, mcp_tools.clean_tool({
                "name": name, "description": step["about"], "annotations": step.get("hints", {}),
                "inputSchema": {"type": "object", "properties": {key: {"type": "string"} for key in step["args"]}}})]

    def _offered(self, step: dict) -> bool:
        """Whether the run has the tool a step takes."""
        names = {tool["function"]["name"] for tool in catalog.offered(context.budget(131_072)).tools}
        if "tool" in step:
            return bool({mcp_offer.USE, mcp_offer.qualified(*step["tool"].split("."))} & names)
        return "read" in step or (FILE_TOOLS[step["file"]] if "file" in step else "use_computer") in names

    async def ran(self, steps: list[dict], there: bool = False, files: dict | None = None) -> Went:
        """The task's run now, with them there or alone; what it did not do and kept for them is `held`."""
        went = Went()
        self._lay(files or {})
        self.turn, self.read = f"{self.turn}x", crossing.Read()
        character = SimpleNamespace(agent=self.ws.character.agent)

        async def reply(conversation: str, content: list, run: dict, **_more) -> list[dict]:
            self.told = content[0]["text"]
            self.run = {key: run[key] for key in ("scope", "words", "trial", "watched") if run.get(key)}
            token = current_turn.set(SimpleNamespace(run=run))
            try:
                for step in steps:
                    self.step, self.batch = step, self.batch + 1
                    self._record()
                    went.done.append(self._offered(step) and await asyncio.wait_for(self._made(step), STEP_S))
            finally:
                current_turn.reset(token)
                self.run = None
            return [{"type": "text", "text": "Done."}]
        character.reply = reply
        with self.patch.context() as patch:
            patch.setattr(self.ws, "character", character)
            person = asyncio.ensure_future(self._answers(went)) if there else None
            await self.board.run(self.kept, life.clock())
            if person:
                await self._ended(person)
        went.held = list(self.board.waits)
        return went

    @property
    def card(self) -> dict:
        """The card under the last run they watched."""
        return next(m["schedule"][0] for m in reversed(self.ws._main.history) if m.get("schedule"))
