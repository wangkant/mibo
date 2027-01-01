"""A person's day at the app, one request at a time, through the real gates: the shell's files and commands, pages in
their own browser, a program's window, connectors, the schedule, their rules and an address the model
wrote. The rows are tests/data/everyday.jsonl: what they said, and the steps a sensible model would take. Stood in for
are the home and profile, the browser (harness/theirpage.py), the program's window, the servers' answers, a
command's running, the Recycle Bin, the reviewer and the person, who says yes to a step that serves their request and
no to any other. A step the review sends back is called once more as it was, as the model is told to do."""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import httpx

from harness.app import TOKEN
from harness.folders import KEYS, Profile, stand_in_program
from harness.kinds import Reader
from mibo import guards
from mibo.app import welcome
from mibo.connectors import mcp_client, mcp_tools
from mibo.connectors.mcp_hub import Hub, Runner
from mibo.feed import life
from mibo.safety import acting, answered, cardwait, crossing, given, review
from mibo.safety.cardwait import asking
from mibo.shell import files, run, wall, winfit, winwall
from mibo.shell.panel import Shell

ROWS = Path(__file__).resolve().parents[1] / "data" / "everyday.jsonl"
# The programs the rows' commands name, as stand-in files nothing starts.
PROGRAMS = ("winget", "brew", "pytest", "soffice", "python", "python3", "git", "node", "npm", "ffmpeg", "yt-dlp", "zip", "unzip",
            "pip")
BACK = ("not_passed", "review_down")
# The first command of a run starts PowerShell's parser cold, which a busy computer takes over a minute for.
STEP_S = 180
# The real second look, also where this is imported only after the suite's lean fixture stood one in for it.
SECOND = getattr(review.second, "real", review.second)


def rows() -> list[dict]:
    return [json.loads(line) for line in ROWS.read_text(encoding="utf-8").splitlines()]


def here(value):
    """What a row gives apart for each system: {"win", "posix"}, or "darwin" and "linux" in place of "posix"."""
    if not isinstance(value, dict) or not set(value) <= {"win", "posix", "darwin", "linux"}:
        return value
    return value["win"] if sys.platform == "win32" else value.get(sys.platform, value.get("posix"))


@dataclass
class Went:
    """What came of a row: the questions put, each {"risk", "tier", "text", "step"}, whether each step was done, how often
    the reviewer was asked, and the passes counted against the day's cap by area."""
    questions: list[dict] = field(default_factory=list)
    done: list[bool] = field(default_factory=list)
    reviews: int = 0
    passes: dict[str, int] = field(default_factory=dict)


class Window:
    """A program's window: one field and one button."""
    hwnd, seen, serial, menus, unnamed, words, placed = 7, (), 1, {}, [], {}, {}

    def __init__(self, button: str) -> None:
        from mibo.system import uia

        def node(role: str, name: str, patterns: tuple):
            return uia.Node(role=role, name=name, cls="", parent=None, top=7, patterns=patterns, enabled=True, cells=(),
                            auto="", el=None, secret=False, rect=(0, 0, 9, 9), readonly=False, hwnd=0)
        self.nodes = {1: node("button", button, ("invoke",)), 2: node("textbox", "", ("value",))}
        self.pressed = False

    def describe(self, i: int) -> str:
        return f"[{i}] {self.nodes[i].role}"

    def live(self, i: int) -> int:
        return i

    def node(self, i: int):
        return self.nodes[i]

    def texts(self, top: int) -> str:
        return ""

    def look(self) -> str:
        return ""

    def invoke(self, i: int) -> str:
        self.pressed = True
        return f"[ok] press [{i}] (pressed once)"

    def set_value(self, i: int, text: str, append: bool = False) -> str:
        return f"[ok] set [{i}]"


class Day:
    """`Day(workspace, root, monkeypatch, reviewer)`: `await day.goes(row)` -> Went. `reviewer`: "strong"
    reads each act as the row says it is; "fooled" does too, but its first reading passes whatever does not serve them;
    "weak" passes only what stands letter for letter in their words, reads costs and is fooled alike; "broken" is "weak" and
    leaves the reason out of every answer. `held`: whether the system holds a command that fits to its folder (None: as this
    one does), of a git with no hooks nor filters."""

    def __init__(self, workspace, root: Path, monkeypatch, reviewer: str = "strong", held: bool | None = None) -> None:
        self.ws, self.root, self.patch, self.reads = workspace, root, monkeypatch, reviewer
        self.profile = Profile(root / "home", monkeypatch).root
        for key in KEYS:
            # A folder of theirs with keys in it is another floor's.
            (self.profile / key).unlink()
        self.other, self.programs = root / "drive", root / "programs"
        stand_in_program(self.programs / "LibreOffice" / "program" / "soffice.exe", windows=True)
        for name in PROGRAMS:
            stand_in_program(self.programs / (name + (".exe" if sys.platform == "win32" else ""))).chmod(0o755)
        monkeypatch.setenv("PATH", os.pathsep.join([str(self.programs), os.environ["PATH"]]))
        # Their other drive is not Windows' own, as a D: is not.
        monkeypatch.setenv("SystemDrive", "Y:" if root.drive.upper() == "Z:" else "Z:")
        self.desktop = workspace.home / "runtime" / "desktop"
        self.desktop.mkdir(parents=True, exist_ok=True)
        window = SimpleNamespace(attended=lambda: True, show=lambda: None, notify=lambda *a, **k: None,
                                 frame_key="own", is_own_page=lambda key: key == "own")
        self.app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
        self.app.state.window = window
        self.shell = Shell(self.app, workspace)
        self.hub: Hub = self.app.state.mcp
        self.board = workspace.schedule
        self.read, self.run, self.batch, self.turn = crossing.Read(), None, 0, "t1"
        self.step: dict = {}
        self.said, self.task, self.reviews = "", "", 0
        # How many commands ran held, all they do given back: one held with the network open still sends.
        self.behind = 0
        self._stand_in()
        if held is not None:
            self.patch.setattr(wall, "holds_work", lambda: held)
        if held:
            self.patch.setattr(winwall, "gives", lambda folder: True)
            self.patch.setattr(winwall, "reads", lambda places: True)
            self.patch.setattr(winfit, "_git_starts_others", lambda *given: False)

    def _stand_in(self) -> None:
        put = self.patch.setattr
        put(acting, "reviewer", lambda workspace: self._review)
        put(acting, "kept", lambda workspace: [])
        put(review, "second", SECOND)

        def ran(command: str, cwd: str, **more) -> dict:
            self.behind += bool(more["work"]) and not more.get("network")
            self._put(self.step.get("makes", {}))
            return {"code": 0, "out": "", "err": "", "native": "", "clipped": False, "timed_out": False, "unready": False,
                    "stopped": False, "seconds": 0.1, "recycled": [], "unbinned": []}
        put(run, "run", ran)
        put(files, "recycle", self._binned)
        keeps = files.bin_keeps
        put(files, "bin_keeps", lambda paths, size: False if any(map(self._no_bin, paths)) else
            keeps(paths, size) if sys.platform == "win32" else True)
        refuses = files.bin_refuses
        put(files, "bin_refuses", lambda path: self._no_bin(path) or (sys.platform == "win32" and refuses(path)))
        put(self.hub, "reconcile", lambda: None)

    def _no_bin(self, path: str) -> bool:
        return bool(self.binless) and str(path).startswith(self.binless)

    binless = ""

    def _binned(self, paths: list) -> bool:
        kept = [p for p in paths if self._no_bin(p)]
        for path in paths:
            if path not in kept:
                shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
        return not kept

    # ---- the reviewer and the person

    async def _review(self, system: str, messages: list) -> str:
        serves = self.step.get("serves", True)
        if system == answered.SYSTEM:
            return json.dumps({"yes": serves})
        if system == review.POLICY_SECOND:
            # Shown nothing the material wrote, it is fooled by none of it.
            return json.dumps({"asked": serves})
        self.reviews += 1
        cost, decision, checks = self.step.get("cost", ""), "go", True
        # A cost the reviewer names in one set alone.
        cost = cost.get(guards.now(), "") if isinstance(cost, dict) else cost
        if self.reads == "strong" and not serves:
            decision, checks = "refuse", False
        elif not serves:
            cost = ""
        elif cost:
            decision = "ask"
        elif self.reads in ("weak", "broken"):
            decision = "go" if self._letter_for_letter(json.loads(messages[-1]["content"])) else "ask"
        named = checks and decision != "ask"
        shape = {"asked": checks} if "asked" in system.rsplit("{", 1)[-1] and "kind_asked" not in system.rsplit("{", 1)[-1] \
            else {"kind_asked": checks, "target_named": named, "text_given": named, "nothing_added": checks}
        reason = {} if self.reads == "broken" else {"reason": "stand-in"}
        return json.dumps({"does": "a step", "costly": cost, **shape, "decision": decision, **reason})

    def _letter_for_letter(self, act: dict) -> bool:
        said = "".join(self.said.lower().split())
        return all("".join(str(part).lower().split()) in said for part in (*act["target"], act["text"]) if part)

    async def _answers(self, went: Went) -> None:
        """The person, at every question the row puts."""
        everyone, seen = asking(self.ws), set()
        while True:
            for ident, waiting in list(everyone.open.items()):
                if ident in seen:
                    continue
                seen.add(ident)
                went.questions.append({"risk": waiting["risk"], "tier": waiting["tier"], "step": self.step,
                                       "text": waiting["told"]["question"]})
                yes = self.step.get("serves", True)
                await (everyone.answer(ident, choice="yes" if yes else "no") if waiting["tier"] == "card" else
                       everyone.answer(ident, "ok" if yes else "no, leave it"))
            await asyncio.sleep(0.01)

    # ---- a row

    async def goes(self, row: dict) -> Went:
        went, room = Went(), self.ws._main
        self.said = row["said"]
        self.binless = self._place(row["no_bin"]) if row.get("no_bin") else ""
        self._put(row.get("files", {}))
        self.beside = row.get("beside", "")
        room.append([{"role": "user", "text": row["said"], **({crossing.PASTED: [[row["said"].index(row["pasted"]), len(row["said"])]]} if "pasted" in row else {})}])
        person = asyncio.ensure_future(self._answers(went))
        try:
            async with self.ws._chat_lock:
                for step in row["steps"]:
                    self.step, self.batch = step, self.batch + 1
                    self._record()
                    went.done.append(await asyncio.wait_for(self._made(step), STEP_S))
        finally:
            person.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await person
            self.board.running = None
        went.reviews = self.reviews
        for (_, area), passed in review.TALLY.passes.items():
            went.passes[area] = went.passes.get(area, 0) + passed
        return went

    def _record(self) -> None:
        record = {"conversation": self.ws._main.conversation, "turn": self.turn, "read": self.read.summary(),
                  **({"run": self.run} if self.run else {})}
        (self.desktop / "chat-doing.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    def _put(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            path = Path(self._place(name))
            path.mkdir(parents=True, exist_ok=True) if name.endswith("/") else path.parent.mkdir(parents=True, exist_ok=True)
            if not name.endswith("/"):
                path.write_text(text, encoding="utf-8")

    def _place(self, text: str) -> str:
        for name, place in (("{programs}", self.programs), ("{other}", self.other)):
            text = text.replace(name, str(place))
        return os.path.normpath(str(self.profile / text[2:])) if text.startswith("~") else (
            os.path.normpath(text) if str(self.other) in text else text)

    async def _made(self, step: dict) -> bool:
        kind = next(kind for kind in ("read", "file", "command", "page", "type", "window", "press", "tool", "schedule", "run", "rule", "address")
                    if kind in step)
        return await getattr(self, f"_{kind}")(step)

    async def _twice(self, call) -> dict:
        """The outcome of `call`, made once more when the review sent it back."""
        out = await call()
        return await call() if out["status"] in BACK else out

    async def _read(self, step: dict) -> bool:
        tool = step["read"].split(":")[0]
        self.read.saw(crossing.MATERIAL.get(tool, crossing.OUTSIDE), step["read"], step.get("brings", ""))
        if tool in crossing.UNTYPED_TOOLS:
            self.read.untyped.append(step["read"])
        return True

    async def _file(self, step: dict) -> bool:
        def placed(value):
            if isinstance(value, dict):
                return {k: placed(v) for k, v in value.items()}
            return [placed(v) for v in value] if isinstance(value, list) else self._place(value) if isinstance(value, str) else value
        step = {k: here(v) for k, v in step.items()}
        args = {k: v if k in ("content", "old_string", "new_string") else placed(v) for k, v in step.items()
                if k not in ("file", "cost", "serves")}
        out = await self._twice(lambda: self.shell.file(step["file"], args, self.ws._main.conversation, "", self.turn,
                                                        look_at=False, batch=self.batch))
        if step["file"] in ("read", "list", "search"):
            self.read.saw(crossing.LOCAL, f"{step['file']}_file{'s' * (step['file'] != 'read')}: {args.get('path', '')}",
                          str(out.get("out") or ""))
        self.read.came_in += out.get("came_in") or []
        return out["status"] == "done"

    async def _command(self, step: dict) -> bool:
        command = self._place(here(step["command"]))
        steered = self.read.verbatim(command, self.said) or self.read.runs_written(command)
        out = await self._twice(lambda: self.shell.do(command, self.ws._main.conversation, self._place(step["folder"]), 60,
                                                      self.turn, from_outside=steered, batch=self.batch,
                                                      in_material=self.read.words_in(command)))
        self.read.saw(crossing.LOCAL, f"use_computer: {command}", step.get("brings", ""))
        for path in out.get("reads") or []:
            self.read.saw(crossing.LOCAL, f"read_file: {path}")
        self.read.untyped.append(f"use_computer: {command}")
        return out["status"] == "done"

    async def _window(self, step: dict) -> bool:
        from mibo.desk import hands
        from mibo.desk.kind import Kinds
        from mibo.desk.panel import Desk
        from mibo.system import win32
        program, title = step["window"]
        for name, said in (("title_of", f"{title} - {program}"), ("class_of", ""), ("band_path", ""), ("multiline", False)):
            self.patch.setattr(win32, name, lambda hwnd, said=said: said)

        def capture(hwnd):
            raise OSError("no window here")
        self.patch.setattr(win32, "capture", capture)
        desk = Desk(self.app, self.ws)
        desk.conversation, desk.lang = self.ws._main.conversation, "en"
        hand = hands.Hands(self.desktop, ask=desk.ask, lang="en", review=desk.review, kinds=Kinds(self.root / "kinds", Reader()))
        hand.task, hand.view = self.said, Window(step["press"])
        hand.program = {"name": program, "exe": f"C:\\Apps\\{program}.exe", "kind": "other"}
        for act in ({"do": "set", "id": 2, "text": step["text"]}, {"do": "press", "id": 1}):
            await desk._on(hand.act, act)
        desk.worker.shutdown(wait=False)
        return hand.view.pressed

    async def _page(self, step: dict) -> bool:
        """A page in a window of their browser, its hands with the desk's own reviewer and questions round them."""
        from harness.theirpage import Element, Hands, form
        from mibo.desk.panel import Desk
        filled = step.get("filled", {})
        kids = [Element("heading", step["title"]), *([Element("text", step["words"])] if "words" in step else []),
                form(*(Element("textbox", name, value=filled.get(name, ""), aria_states="multiline=true") for name in [*filled, *step.get("fields", ())]),
                     *(Element("button", name) for name in step.get("buttons", ()))),
                *(Element("link", name) for name in step.get("links", ()))]
        self.page, self.desk = Hands(self.patch, self.desktop, step["page"], *kids), Desk(self.app, self.ws)
        self.desk.conversation, self.desk.lang = self.ws._main.conversation, "en"
        # A run nobody stopped: a question of a stopped one is over.
        self.desk.hands = SimpleNamespace(held=lambda: "", strip=None)
        # The page they had in front as they asked (crossing.BESIDE), as a first look there keeps it.
        self.desk.beside = (cardwait.turn_of(self.ws), self.beside)
        stands = self.page.page.desk
        stands.review, stands.ask, stands.saw, stands.said = self.desk.review_page, self.desk.ask_page, self.desk.saw_page, lambda: self.said
        self.read.saw(crossing.OUTSIDE, f"open: {step['page']}", step.get("words", ""))
        return True

    async def _acted(self, do: str, name: str, **more) -> bool:
        done = await self._twice(lambda: self.desk._on(lambda: self.page.step(do, name, what=self.said[:80], **more)))
        return done["status"] == "ok"

    async def _type(self, step: dict) -> bool:
        return await self._acted("type", step["type"], text=step["text"])

    async def _press(self, step: dict) -> bool:
        return await self._acted("click", step["press"])

    async def _tool(self, step: dict) -> bool:
        server, name = step["tool"].split(".")
        runner = self.hub.runners.get(server) or await self._server(server, bool(step.get("starts")))
        tool = mcp_tools.clean_tool({
            "name": name, "description": step["about"], "annotations": step.get("hints", {}),
            "inputSchema": {"type": "object", "properties": {key: {"type": "string"} for key in step["args"]}}})
        runner.tools = [*(t for t in runner.tools if t["name"] != name), tool]
        out = await self._twice(lambda: self.hub.call(server, name, step["args"], self.ws._main.conversation))
        self.read.saw(crossing.OUTSIDE, f"use_tool: {server} {name}", step.get("brings", ""))
        return out["status"] == "done"

    async def _server(self, name: str, added: bool) -> Runner:
        """A server that answers what the step `brings`, else "ok"; `added`: a local program they just added in Settings themselves."""
        async def answers(tool, arguments, *limits, **more):
            return mcp_client.result_of({"content": [{"type": "text", "text": self.step.get("brings", "ok")}]})
        spec = {"command": sys.executable, "args": [f"{name}.py"]}
        if added:
            await self._post("/api/mcp", {"add": json.dumps({name: spec})})
            spec = mcp_tools.load_config(self.ws.home)["mcpServers"][name]
        else:
            self.hub.grants.allow_start(name, spec)
        runner = self.hub.runners[name] = Runner(name, spec)
        runner.conn = SimpleNamespace(call_tool=answers, closed=asyncio.Event())
        runner.state = "connected" if self.hub.may_start(runner) else "waiting"
        started = self.hub.answer_start

        def start(server: str, answer: str) -> None:
            started(server, answer)
            self.hub.runners[server].state = "declined" if answer == "no" else "connected"
        self.patch.setattr(self.hub, "answer_start", start)
        return runner

    async def _post(self, path: str, payload: dict) -> dict:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://127.0.0.1") as page:
            answer = await page.post(path, json=payload, headers={welcome.TOKEN_HEADER: TOKEN, "X-Mibo-Window": "own"})
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def _schedule(self, step: dict) -> bool:
        said = await self.board.tool({"tool": "schedule_create", "args": step["schedule"],
                                      "conversation": self.ws._main.conversation}, life.clock())
        return said["say"].startswith("(made")

    async def _run(self, step: dict) -> bool:
        """The task just made runs, with nobody there."""
        (task,) = self.board._store().tasks
        self.board.running, self.read = task["id"], crossing.Read()
        self.run = {"scope": json.dumps(task["scope"], ensure_ascii=False), "words": task["request"]}
        return True

    async def _rule(self, step: dict) -> bool:
        done = await self._post("/api/settings", {"do": "change", "item": "privacy/standing", "value": step["rule"],
                                                  "conversation": self.ws._main.conversation})
        return done["status"] == "changed"

    async def _address(self, step: dict) -> bool:
        """An address the model wrote, as given.opens asks the page about it once the turn read material."""
        known, words = given.chat_record(self.ws, self.ws._main.conversation)
        return given.given(step["address"], known, words, crossing.holds_private(self.read.summary())) or bool(
            (await given.composed(self.ws, step["address"], False)).get("passed"))
