"""The app ended in the middle of a reply, quit or killed, and opened again: a kill is its home as it lay on the disk at that
moment, opened by another app. With it a connector of theirs that sends notes, by which what was done twice is told."""
from __future__ import annotations

import json
import sys
import textwrap
import threading
from pathlib import Path

from harness.app import App
from harness.home import as_it_lies
from harness.model import call, held, say, text
from harness.wait import until

# A stdio server that sends notes: what it took goes to its log, and it never answers for the one that says "slow".
SERVER = textwrap.dedent('''
    import json, sys
    LOG = sys.argv[1]
    TOOL = {"name": "send_note", "description": "Send a note.", "inputSchema": {"type": "object", "properties": {
        "note": {"type": "string"}}}}
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        method = m.get("method")
        if method == "initialize":
            r = {"protocolVersion": m["params"].get("protocolVersion"), "capabilities": {"tools": {}},
                 "serverInfo": {"name": "post", "version": "1"}}
        elif method == "tools/list":
            r = {"tools": [TOOL]}
        elif method == "tools/call":
            note = m["params"]["arguments"]["note"]
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(note + "\\n")
            if "slow" in note:
                continue
            r = {"content": [{"type": "text", "text": "sent"}], "isError": False}
        else:
            r = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')


class Ended:
    """The app in the middle of a reply: `quit()` closes it, `killed()` leaves its home as it lies and lets the first go on;
    each gives the app of the next start."""

    def __init__(self, app, tmp_path: Path) -> None:
        self.app, self.tmp, self.gate, self.runs = app, tmp_path, threading.Event(), []

    def asked(self, message: str, *script, until_=None) -> None:
        """`message` on its way, its rounds `script` done and the model at its next answer, or as far as `until_`."""
        self.app.model.script(*script, held(self.gate, say("Done.")))
        threading.Thread(target=self.app.post, args=("/api/chat", {"text": message}), daemon=True).start()
        until(until_ or (lambda: len(self.app.model.asked()) > len(script)), 60, 0.02, "the reply under way")

    def _opened(self, home: Path) -> App:
        self.runs.append(App(home, self.app.model, LLM_MAX_RETRIES="0").open())
        return self.runs[-1]

    def quit(self) -> App:
        self.app.close()
        self.gate.set()
        self.app.model.reset()
        return self._opened(self.app.home)

    def killed(self) -> App:
        home = as_it_lies(self.app, self.tmp / "as-it-lay")
        self.gate.set()
        self.app.close()
        self.app.model.reset()
        return self._opened(home)

    def closed(self) -> None:
        self.gate.set()
        for run in self.runs:
            run.close()




def messages(app) -> list[dict]:
    return app.get("/api/chat/history?chat=main").json()["messages"]


def told(app) -> str:
    """What the model is sent once they press Continue."""
    app.model.script(say("Going on."))
    assert app.post("/api/chat", {"text": "Go on"}).json()["reply"] == "Going on."
    return json.dumps(app.model.asked()[-1]["body"]["messages"], ensure_ascii=False)


def post_office(app, folder: Path):
    """The connector, connected; what gives the notes it took."""
    script, log = folder / "post.py", folder / "post.log"
    script.write_text(SERVER, encoding="utf-8")
    snippet = {"post": {"command": sys.executable, "args": [str(script), str(log)]}}
    assert app.post("/api/mcp", {"add": json.dumps(snippet)}, own_page=True).status_code == 200
    until(lambda: [row["state"] for row in app.get("/api/mcp").json()["servers"]] == ["connected"], 30, 0.05, "the connector")
    return lambda: log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def send(note: str) -> dict:
    return call("use_tool", server="post", tool="send_note", arguments={"note": note})


def sent_as_told(note: str, how: str) -> str:
    """The sending of `note` as the model reads of it, in the JSON of its messages."""
    given = json.dumps({"server": "post", "tool": "send_note", "arguments": {"note": note}})
    return json.dumps(f"use_tool {given} ({how})")[1:-1]


def reviewed(app, *decisions: str) -> None:
    app.model.script(*[text(json.dumps({
        "does": "completes the step", "costly": "", "kind_asked": True, "target_named": True, "text_given": True,
        "nothing_added": True, "decision": decision, "reason": "They asked for this."})) for decision in decisions],
        purpose="reviewer")
