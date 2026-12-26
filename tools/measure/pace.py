"""How long a person waits for the app's page and what it costs left open, measured the same way before and after a
change: for a chat of each length, from the command to a page that can be typed in, the page's own part of that, what it
loaded and drew, and its work in a minute left alone.

    python tools/measure/pace.py [--messages 0 1000] [--runs 5] [--idle 60]

Each run is `mibo start --no-browser` on a scratch home (tools/scratchhome.py) with a stand-in model, its page in a
headless browser through Playwright; nothing is shown and no model is called, and the app looks at its public sources as
on any start. Prints one JSON object of medians. Run it with PYTHONPATH at another copy of the package to measure that
copy."""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer
from pathlib import Path

# A page that can be typed in: the message box, or what connects a model, over a chat already drawn.
READY = """(messages) => {
  const shown = [...document.querySelectorAll("#chat-view .chat-input, #chat-view .mp-services")].some((one) => one.getClientRects().length);
  const drawn = !messages || document.querySelector(".chat-messages > .ai");
  return !document.body.classList.contains("starting") && shown && drawn ? performance.now() : 0;
}"""
LOADED = """() => {
  const all = performance.getEntriesByType("resource");
  const files = all.filter((one) => !new URL(one.name).pathname.startsWith("/api/"));
  return [files.length, all.length - files.length, Math.round(all.reduce((sum, one) => sum + one.decodedBodySize, 0) / 1024)];
}"""
WORDS = "The tide comes in twice a day and leaves pools between the rocks, where crabs wait for the next one. "


def _fill(home: Path, messages: int) -> None:
    """A chat of `messages` messages over some weeks: words, lists, code, steps and links, as replies have them."""
    from mibo.engine.pagechat import PageChat
    from mibo.store import db

    chat, began = PageChat(db.at(home / "runtime")), datetime.now().astimezone() - timedelta(minutes=20 * messages)
    for n in range(messages // 2):
        at = (began + timedelta(minutes=40 * n)).isoformat(timespec="seconds")
        text = f"**Pool {n}** is best at low water.\n\n{WORDS * 3}\n\n- Bring a towel\n- Go early\n"
        text += "\n```python\nprint([hour for hour in range(24) if hour % 12 < 6])\n```\n" if n % 10 == 3 else ""
        text += f"\nSee https://shore.example/tides/{n} for more." if n % 8 == 5 else ""
        steps = [{"tool": "search", "what": f"pool {n}"}, {"tool": "shell", "what": "List a folder", "cmd": "ls", "log": "a.txt\n" * 30}]
        chat.append([{"role": "user", "text": f"What about pool {n}?", "at": at},
                     {"role": "assistant", "text": text, "at": at, **({"trace": steps, "took": 9} if n % 3 == 1 else {})}])
    chat.save()
    db.close(home / "runtime")


def _start(home: Path, env: dict) -> tuple[subprocess.Popen, str]:
    """The app started, and its page's address once it answers there."""
    from mibo import consoles

    link = home / "runtime" / "desktop" / "welcome.json"
    link.unlink(missing_ok=True)
    # In its home: `-m` takes the package of the folder it runs in before the one measured.
    app = subprocess.Popen([sys.executable, "-m", "mibo", "start", "--no-browser"], env=env, cwd=home,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=consoles.NO_WINDOW)
    while not link.exists():
        if app.poll() is not None:
            raise SystemExit(f"the app did not start ({app.returncode})")
        time.sleep(0.005)
    return app, json.loads(link.read_text(encoding="utf-8"))["url"]


def _work(cdp) -> float:
    return next(row["value"] for row in cdp.send("Performance.getMetrics")["metrics"] if row["name"] == "TaskDuration")


def _run(browser, home: Path, env: dict, messages: int, idle: float) -> dict:
    began = time.perf_counter()
    app, url = _start(home, env)
    context = browser.new_context(viewport={"width": 1200, "height": 820})
    try:
        page = context.new_page()
        page.goto(url)
        ready = page.wait_for_function(READY, arg=messages, polling=20, timeout=120_000).json_value()
        found = {"start_ms": 1000 * (time.perf_counter() - began), "page_ms": ready}
        # The rest of what it asks for as it opens.
        page.wait_for_timeout(3000)
        found |= dict(zip(("files", "asks", "kb"), page.evaluate(LOADED)))
        cdp = context.new_cdp_session(page)
        cdp.send("Performance.enable")
        cdp.send("HeapProfiler.collectGarbage")
        kept = {row["name"]: row["value"] for row in cdp.send("Performance.getMetrics")["metrics"]}
        found |= {"nodes": kept["Nodes"], "page_mb": kept["JSHeapUsedSize"] / 2**20}
        if idle:
            before = _work(cdp)
            page.wait_for_timeout(1000 * idle)
            found["idle_work_ms"] = 1000 * (_work(cdp) - before)
        return found
    finally:
        context.close()
        app.kill()
        app.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--messages", type=int, nargs="+", default=[0, 1000], help="how long a chat the page opens on")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--idle", type=float, default=60, help="seconds the page is left open in the last run; 0 for none")
    args = parser.parse_args(argv)
    sys.path[:0] = [str(Path(__file__).resolve().parents[1])]
    # Before the package, so PYTHONPATH at another copy comes first.
    sys.path.append(str(Path(__file__).resolve().parents[2]))
    import scratchhome
    from package_smoke import FakeModel
    from playwright.sync_api import sync_playwright

    from mibo.home import PACKAGE_DIR
    from mibo.web import installed_browser

    model = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    out: dict = {"package": str(PACKAGE_DIR), "runs": args.runs, "idle_s": args.idle}
    with sync_playwright() as playwright, tempfile.TemporaryDirectory(prefix="mibo-pace-", ignore_cleanup_errors=True) as folder:
        own = installed_browser.find_browser()
        browser = playwright.chromium.launch(headless=True, **({"executable_path": str(own)} if own else {}))
        for messages in args.messages:
            home = Path(folder) / str(messages)
            env = {**os.environ, **scratchhome.make(home, key="stub", LLM_MODEL="stub", PERSONA_NAME="Mibo", AGENT_LANG="en",
                                                    LLM_BASE_URL=f"http://127.0.0.1:{model.server_address[1]}/v1"),
                   "PYTHONPATH": os.pathsep.join([str(PACKAGE_DIR.parent), str(Path(scratchhome.__file__).parent)])}
            _fill(home, messages)
            rows = [_run(browser, home, env, messages, args.idle if last else 0)
                    for last in (n == args.runs - 1 for n in range(args.runs))]
            out[f"chat_of_{messages}"] = {name: round(statistics.median(row[name] for row in rows if name in row), 1)
                                          for name in rows[-1]}
        browser.close()
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
