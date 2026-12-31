"""Settings > Device's reset and restore in the installed Windows app, end to end: for the release workflow's runners.

    python tools/reset_e2e.py --mibo <installed mibo.exe> --out <folder> [--cases reset,reset-bare,restore,twice,busy,held,login]

Each case opens the installed app as its icon does: the shell starts it, so it has no output of its own, with the home as
its working folder. It sets up a stand-in model
and a message, then presses the route the page presses: a reset with its backup (the box on, as by default), a reset
without one, or the restore of a backup made before a later message. For WITHIN seconds it watches which programs of
the app run, whether a window of the app is up, the home's page address and app.log, with pictures of the screen. The
app must open again on the same home with its window, as a fresh home after a reset and as the backup after a restore.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import psutil
from package_smoke import FakeModel, _env
from update_e2e import _shown

WITHIN = 60
SAMPLE_S = 0.25
# busy (a reply under way, up to 45 s on a runner) and login (an entry in the runner's sign-in) are asked for by name.
CASES = ("reset", "reset-bare", "restore", "twice", "held")
# A reply that outlasts the press: the app closes it within its STOP_S.
SLOW_S = 90
HOLD = threading.Event()


class Page:
    def __init__(self, url: str) -> None:
        self.base, _, self.token = url.partition("/#token=")

    def call(self, path: str, payload: dict | None = None, timeout: float = 60) -> dict:
        request = urllib.request.Request(f"{self.base}/api/{path}", headers={
            "Content-Type": "application/json", "X-Mibo-Setup-Token": self.token},
            data=None if payload is None else json.dumps(payload).encode())
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout) as answer:
            return json.loads(answer.read() or b"null")


def _address(home: Path) -> str:
    try:
        return json.loads((home / "runtime" / "desktop" / "welcome.json").read_text(encoding="utf-8")).get("url", "")
    except (OSError, ValueError):
        return ""


def _programs(folder: Path, home: Path) -> list[dict]:
    """The app's programs from `folder`, and the WebView2 programs of the home's window."""
    found = []
    for process in psutil.process_iter(["pid", "ppid", "name", "exe", "cmdline", "create_time"]):
        info = process.info
        line = " ".join(info["cmdline"] or ())
        mine = (info["name"] or "").lower() == "mibo.exe" and str(folder).lower() in (info["exe"] or "").lower()
        if mine or ((info["name"] or "").lower() == "msedgewebview2.exe" and str(home).lower() in line.lower()
                    and "--type=" not in line):
            found.append({"pid": info["pid"], "ppid": info["ppid"], "name": info["name"], "line": line[:300],
                          "since": round(info["create_time"], 1)})
    return found


def _picture(out: Path, name: str) -> None:
    from PIL import ImageGrab
    try:
        ImageGrab.grab(all_screens=True).save(out / f"{name}.png")
    except OSError as error:
        print(f"  no picture {name}: {error}", flush=True)


class Watch:
    """Every SAMPLE_S from the press: the app's programs, its window, the page's address and app.log as it changes."""

    def __init__(self, folder: Path, home: Path, out: Path) -> None:
        self.folder, self.home, self.out = folder, home, out
        self.t0 = time.monotonic()
        self.events: list[str] = []
        self.logs: list[str] = []
        self.last: tuple = ()
        self.state: dict = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        log = self.home / "runtime" / "desktop" / "app.log"
        shots = [0, 3, 8, 15, 30, 45, 59]
        while not self._stop.is_set():
            at = time.monotonic() - self.t0
            programs = _programs(self.folder, self.home)
            every: list = []
            window, _ = _shown(self.folder, every)
            titles = sorted(title for name, title, *_ in every if Path(name).name.lower() == "mibo.exe" and title)
            url = _address(self.home)
            self.state = {"programs": programs, "window": window, "url": url}
            seen = (tuple(sorted((p["pid"], p["name"]) for p in programs)), window, url, tuple(titles))
            if seen != self.last:
                self.events.append(f"{at:6.2f}s window={window} titles={titles} url={url.partition('#')[0] or '-'} "
                                   "programs=" + json.dumps([(p["pid"], p["ppid"], p["name"], p["line"]) for p in programs]))
                self.last = seen
            try:
                text = log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = "(no app.log)"
            if not self.logs or text != self.logs[-1]:
                self.logs.append(text)
                self.events.append(f"{at:6.2f}s app.log is now {len(text)} characters")
            if shots and at >= shots[0]:
                _picture(self.out, f"t{shots.pop(0):02d}")
            time.sleep(SAMPLE_S)

    def now(self) -> float:
        return time.monotonic() - self.t0

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(15)


def _until(what: str, check, within: float):
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            if found := check():
                return found
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(SAMPLE_S)
    raise TimeoutError(what)


def _open(program: Path, home: Path) -> tuple[psutil.Process, Page]:
    """As the Start menu's icon opens it (ShellExecute, no standard handles, as Explorer gives a program it opens):
    `start --home` with the home as the working folder, its window up."""
    home.mkdir(parents=True, exist_ok=True)
    os.startfile(program, "open", subprocess.list2cmdline(["start", "--home", str(home)]), str(home))
    page = Page(_until("the page's address", lambda: _address(home), 120))
    _until("the page answering", lambda: page.call("state"), 60)
    _until("the window", lambda: _shown(program.parent)[0], 60)
    started = [p for p in _programs(program.parent, home) if p["name"].lower() == "mibo.exe"]
    return psutil.Process(started[0]["pid"]), page


def _messages(page: Page) -> str:
    return json.dumps(page.call("chat/history"), ensure_ascii=False)


class SlowModel(FakeModel):
    """FakeModel that, while HOLD is set, holds a chat's answer for SLOW_S, as a long reply would."""

    def do_POST(self) -> None:
        if HOLD.is_set() and not self.path.endswith("/embeddings"):
            time.sleep(SLOW_S)
        super().do_POST()


def _press(name: str, program: Path, home: Path, out: Path, page: Page, route: str, payload: dict,
           started: psutil.Process) -> tuple[list[str], Page | None, dict]:
    """One press of `route`, watched for WITHIN seconds: the faults, the new start's page and the press's answer."""
    out.mkdir(parents=True, exist_ok=True)
    before = _address(home)
    _picture(out, "before")
    watch = Watch(program.parent, home, out)
    try:
        answer = page.call(route, payload, timeout=120)
    except (OSError, urllib.error.URLError) as error:
        answer = {"error": repr(error)}
    print(f"[{name}] {route} answered {answer} after {watch.now():.1f} s", flush=True)
    faults = []
    try:
        again = Page(_until("a new page address", lambda: (lambda u: u if u and u != before else "")(_address(home)),
                            WITHIN))
        _until("the new page answering", lambda: again.call("state", timeout=5), WITHIN - watch.now())
        _until("its window", lambda: watch.state.get("window"), max(1.0, WITHIN - watch.now()))
        print(f"[{name}] open again with its window {watch.now():.1f} s after the press", flush=True)
    except TimeoutError as missing:
        faults.append(f"{name}: no {missing} within {WITHIN} s of the press")
        again = None
    time.sleep(max(0.0, min(5.0, WITHIN - watch.now())))
    watch.stop()
    _picture(out, "after")
    with contextlib.suppress(psutil.Error):
        started.wait(30)
    if started.is_running():
        faults.append(f"{name}: the app that was pressed did not end")
    (out / "events.txt").write_text("\n".join(watch.events), encoding="utf-8")
    for i, text in enumerate(watch.logs):
        (out / f"app-{i:02d}.log").write_text(text, encoding="utf-8")
    print(f"--- [{name}] what was seen", *watch.events, f"--- [{name}] app.log, last seen", watch.logs[-1][-6000:],
          sep="\n", flush=True)
    return faults, again, answer


def _ready(page: Page, model: str, text: str) -> None:
    page.call("config", {"provider": "other", "apiKey": "sk-reset-made-up", "baseUrl": model, "model": "fake-model",
                         "lang": "en"})
    page.call("chat", {"text": text})


def _current(program: Path, home: Path) -> psutil.Process:
    return psutil.Process(next(p["pid"] for p in _programs(program.parent, home) if p["name"].lower() == "mibo.exe"))


def case(name: str, program: Path, work: Path, out: Path, model: str) -> list[str]:
    """The faults of one case, with its record in out/<name>. `twice` resets the start a reset made, and restores in the
    start after that; `busy` resets while a reply is under way; `held` while another program holds a file of the
    home; `login` with start at sign-in on and the pet shown."""
    out = out / name
    home = work / name
    started, page = _open(program, home)
    _ready(page, model, "reset e2e kept message")
    faults: list[str] = []
    if name == "login":
        page.call("desk/shortcut", {"on": True})
        with contextlib.suppress(OSError, urllib.error.URLError):
            page.call("pet", {"shown": True})
    # Another program holds a file of the home open, as an editor would: the reset leaves it and goes on.
    held = (home / "held.txt").open("a", encoding="utf-8") if name == "held" else None
    if name == "busy":
        HOLD.set()
        threading.Thread(target=lambda: contextlib.suppress(Exception)(page.call)("chat", {"text": "a long one"},
                                                                                    timeout=SLOW_S + 30),
                         daemon=True).start()
        time.sleep(3)
    presses = [("restore", "") if name == "restore" else ("reset", "backups" if name in ("reset", "login") else "")]
    if name == "twice":
        presses = [("reset", ""), ("reset", ""), ("restore", "")]
    again = page
    for step, (kind, backup) in enumerate(presses):
        if step:
            started = _current(program, home)
            _ready(again, model, "reset e2e kept message")
        if kind == "restore":
            made = again.call("desk/backup", {"to": "backups", "secrets": False})
            again.call("chat", {"text": "reset e2e later message"})
            route, payload = "desk/restore", {"place": "backups", "name": made["name"]}
        else:
            route, payload = "desk/reset", {"backupTo": backup, "secrets": False}
        found, again, answer = _press(f"{name}#{step + 1}", program, home, out / f"press-{step + 1}", again, route,
                                      payload, started)
        faults += found
        HOLD.clear()
        if again is None:
            break
        said = _messages(again)
        if kind == "restore" and ("reset e2e kept message" not in said or "reset e2e later message" in said):
            faults.append(f"{name}: the restored home does not hold what the backup held: {said[:300]}")
        if kind == "reset" and "reset e2e" in said:
            faults.append(f"{name}: the reset home still holds the message: {said[:300]}")
        if backup and not answer.get("path"):
            faults.append(f"{name}: the reset said of no backup: {answer}")
    if held:
        held.close()
    if again is not None:
        with contextlib.suppress(OSError, urllib.error.URLError):
            again.call("exit", {})
    try:
        _until("the app closed", lambda: not _programs(program.parent, home), 30)
    except TimeoutError:
        left = _programs(program.parent, home)
        faults.append(f"{name}: still running after the case: {[(p['pid'], p['line']) for p in left]}")
        for one in left:
            with contextlib.suppress(psutil.Error):
                psutil.Process(one["pid"]).kill()
    return faults


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--mibo", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--cases", default=",".join(CASES))
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    # The shell's start hands the app this environment.
    env = _env()
    os.environ.clear()
    os.environ.update(env)
    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowModel)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    model = f"http://127.0.0.1:{server.server_address[1]}/v1"
    faults = []
    with tempfile.TemporaryDirectory(prefix="mibo-reset-", ignore_cleanup_errors=True) as work:
        for name in args.cases.split(","):
            faults += case(name, args.mibo.resolve(), Path(work).resolve(), args.out, model)
    if faults:
        print("FAILED:", *faults, sep="\n  ")
        return 1
    print("PASS: the app opened again after", args.cases)
    return 0


if __name__ == "__main__":
    sys.exit(main())
