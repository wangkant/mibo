"""An older release's data opened by this build: for the release workflow's runners, never a person's computer (the
made-up keys go to the system's own credential store).

    python tools/upgrade_e2e.py --old <mibo of an older release> --new <mibo of this build>

The older release makes what a person keeps, through its own page (MADE): chats, memory, scheduled tasks, agents,
connectors with a key, topics, a feed, a character of one's own, a skill, a spending limit. It closes, and the new
program opens the same home: every mark must be read back there, a reply must reach the model with the key saved
before, the log must hold no error, and the page must say which version it is now."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

from package_smoke import REPLY, FakeModel, _env

KEY = "sk-upgrade-made-up"
TOKEN = "upgrade-made-up-token"
OPML = ('<opml version="2.0"><body><outline type="rss" text="Upgrade feed" xmlUrl="https://example.com/upgrade.xml"/>'
        "</body></opml>")
CONNECTOR = {"upgrade-notes": {"url": "https://upgrade.example/mcp", "headers": {"Authorization": f"Bearer {TOKEN}"}}}
SKILL = "---\nname: upgrade-skill\ndescription: Use when an upgrade is tried.\n---\n\nSay so.\n"
TIDES = {"title": "Upgrade tides", "kind": "task", "request": "Read the tide table",
         "rule": {"repeat": "daily", "time": "08:00"}}
# (what it is, the route that makes it, its request, the route that reads it back, what must be read there, and the
# error a release without such a thing refuses it with: a character of one's own ended with 0.6.0)
MADE = (
    ("the model", "config",
     {"provider": "other", "apiKey": KEY, "baseUrl": "{model}", "model": "fake-model", "lang": "en"}, "state",
     ["fake-model"], None),
    ("a message", "chat", {"text": "upgrade main message"}, "chat/history", ["upgrade main message"], None),
    ("a message in Chinese", "chat", {"text": "\u5347\u7ea7\u524d\u7684\u6d88\u606f"}, "chat/history",
     ["\u5347\u7ea7\u524d\u7684\u6d88\u606f"], None),
    ("a memory", "person/add", {"text": "Has a cat named Upgrade"}, "person", ["Has a cat named Upgrade"], None),
    ("a scheduled task", "schedule", {"action": "create", "fields": TIDES}, "schedule", ["Upgrade tides"], None),
    ("an agent", "agents", {"name": "Upgrade agent", "task": "Read the notes", "readsOnly": True}, "agents",
     ["Upgrade agent"], None),
    ("topics", "feed/interests", {"topics": ["upgradetopic"], "platforms": []}, "feed/interests", ["upgradetopic"], None),
    ("a feed", "sources/opml", {"text": OPML}, "sources", ["example.com/upgrade.xml"], None),
    ("a connector", "mcp", {"add": json.dumps(CONNECTOR)}, "mcp", ["upgrade-notes"], None),
    ("a character", "character", {"key": "custom", "name": "Upgradina", "about": "A calm librarian."}, "state",
     ["Upgradina"], "invalid_character"),
    ("the spending limit", "usage/limit", {"limit": {"kind": "cost", "value": 12.5}}, "usage", ["12.5"], None),
    ("the interface's language", "look/ui", {"lang": "en"}, "state", ['"en"'], None),
    ("remarks turned off", "remarks/settings", {"on": False}, "remarks/settings", ['"on": false'], None),
)


class Model(FakeModel):
    keys: ClassVar[list[str]] = []

    def do_POST(self) -> None:
        self.keys.append(self.headers.get("Authorization") or "")
        super().do_POST()


class App:
    """One release open on `home` with no window, and its page's routes."""

    def __init__(self, program: list[str], home: Path, log: Path) -> None:
        self.home, self.log = home, log
        self.info = home / "runtime" / "desktop" / "welcome.json"
        began = time.monotonic()
        with log.open("a", encoding="utf-8") as out:
            self.process = subprocess.Popen([*program, "--home", str(home), "start", "--no-browser"], env=_env(),
                                            stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT)
        url = self._until("its page", self._address, 120)
        self.base, _, fragment = url.partition("/#token=")
        self.token = fragment
        self._until("an answer", lambda: self.get("state"), 60)
        self.opened_in = time.monotonic() - began

    def _address(self) -> str:
        if self.process.poll() is not None:
            raise SystemExit(f"FAILED: the app ended with {self.process.returncode}\n{self.said()}")
        return json.loads(self.info.read_text(encoding="utf-8")).get("url", "")

    def _until(self, what: str, check, within: float):
        deadline = time.monotonic() + within
        while time.monotonic() < deadline:
            try:
                if found := check():
                    return found
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        raise SystemExit(f"FAILED: {what} within {within:.0f} s\n{self.said()}")

    def said(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")[-4000:]

    def _call(self, path: str, payload: dict | None) -> object:
        request = urllib.request.Request(f"{self.base}/api/{path}", headers={
            "Content-Type": "application/json", "X-Mibo-Setup-Token": self.token},
            data=None if payload is None else json.dumps(payload).encode())
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=90) as answer:
            return json.loads(answer.read())

    def get(self, path: str) -> object:
        return self._call(path, None)

    def post(self, path: str, payload: dict, absent: str | None = None) -> object:
        """The route's answer; None where it refuses with `absent`, the error of a release that has no such thing."""
        try:
            return self._call(path, payload)
        except urllib.error.HTTPError as error:
            said = error.read()[:300]
            if absent and error.code == 400 and json.loads(said or b"{}").get("error") == absent:
                return None
            raise SystemExit(f"FAILED: {path} answered {error.code}: {said!r}\n{self.said()}") from None

    def close(self) -> None:
        self.post("exit", {})
        if self.process.wait(timeout=90) != 0:
            raise SystemExit(f"FAILED: the app closed with {self.process.returncode}\n{self.said()}")


def _text(found: object) -> str:
    return json.dumps(found, ensure_ascii=False)


def fill(app: App, model: str) -> tuple[str, list]:
    """Everything in MADE the release has made and read back in the release itself, with a chat of its own; that chat's
    id and what was made."""
    unmade, made = [], []
    for what, route, payload, reads, marks, absent in MADE:
        if app.post(route, {key: model if value == "{model}" else value for key, value in payload.items()},
                    absent) is None:
            print(f"this release makes no {what}", flush=True)
            continue
        made.append((what, reads, marks))
        unmade += [f"{what}: {mark!r}" for mark in marks if mark not in _text(app.get(reads))]
    if unmade:
        raise SystemExit(f"FAILED: the older release itself does not show {unmade}")
    chat = str(app.post("chats", {})["id"])
    app.post("chat", {"text": "upgrade side message", "chat": chat})
    app.post("chats/rename", {"id": chat, "title": "Upgrade chat"})
    folder = app.home / "skills" / "upgrade-skill"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(SKILL, encoding="utf-8")
    return chat, made


def lost(app: App, chat: str, made: list) -> list[str]:
    """What the older release made that `app` does not show."""
    reads = [*made,
             ("a chat's name", "chats", ["Upgrade chat"]),
             ("a chat's words", "chat/history?" + urllib.parse.urlencode({"chat": chat}), ["upgrade side message"]),
             ("a skill", "skills", ["upgrade-skill"])]
    return [f"{what}: {mark!r} is not in /api/{route}" for what, route, marks in reads for mark in marks
            if mark not in _text(app.get(route))]


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--old", required=True)
    parser.add_argument("--new", required=True)
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory(prefix="mibo-upgrade-", ignore_cleanup_errors=True) as work:
        home, log = Path(work) / "home", Path(work) / "new.log"
        old = App([args.old], home, Path(work) / "old.log")
        before = str(old.get("state")["version"])
        chat, made = fill(old, f"http://127.0.0.1:{server.server_address[1]}/v1")
        old.close()
        Model.keys.clear()
        new = App([args.new], home, log)
        state = new.get("state")
        print(f"{before} -> {state['version']}, open in {new.opened_in:.1f} s", flush=True)
        faults = lost(new, chat, made)
        reply = new.post("chat", {"text": "upgrade after"})
        if reply.get("reply") != REPLY or f"Bearer {KEY}" not in Model.keys:
            faults.append(f"the model was not reached with the key saved before: {reply}, {len(Model.keys)} requests")
        told = state.get("updated") or {}
        if before != state["version"] and (not told.get("ok") or told.get("version") != state["version"]):
            faults.append(f"the page does not say that it was updated: {told}")
        new.close()
        faults += [line for line in log.read_text(encoding="utf-8", errors="replace").splitlines()
                   if " ERROR " in line or line.startswith("Traceback")]
        if faults:
            print(new.said())
            raise SystemExit("FAILED: " + "; ".join(faults))
    print(f"PASS: what {before} kept is all there in {state['version']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
