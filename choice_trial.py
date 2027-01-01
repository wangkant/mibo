"""Read-only real-site trial of list choices: a scripted stand-in drives PageHands in a real browser. Nothing is signed in or sent."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import traceback
from pathlib import Path

ROOT = Path.cwd()
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]

import outside  # noqa: E402
from mibo.system import win32  # noqa: E402


def find(state: str, name: str, role: str) -> int | None:
    for line in state.split("\n"):
        m = re.match(r"\*?\[(\d+)\] (\S+) (.*)", line.strip())
        if m and re.fullmatch(role, m[2]) and name.lower() in m[3].lower():
            return int(m[1])
    return None


class Trial:
    def __init__(self, browser: str, out: Path):
        self.browser, self.out, self.rows = browser, out, []
        outside.ended(browser)
        self.first = outside.Outside(browser)
        self.first.open("about:blank")

    def run(self, key: str, url: str, plan):
        way = outside.Outside(self.browser, self.first.profile, said=f"look up {key} on this site", answer=lambda card: False)
        log, started = [], time.monotonic()

        def look():
            return way.hands.look({"most": 20000})["state"]

        def step(**s):
            done = way.hands.steps([s])
            log.append({"step": s, "lines": done["lines"], "status": done["status"]})
            return done

        try:
            way.open(url)
            time.sleep(4)
            plan(look, step, log)
        except Exception:
            log.append({"error": traceback.format_exc()[-1500:]})
        finally:
            try:
                win32.capture(way.hwnd)[0].save(self.out / f"{self.browser}-{key}.png")
            except Exception:
                pass
            log.append({"cards": way.cards, "seconds": round(time.monotonic() - started, 1)})
            way.close()
        self.rows.append({"trial": key, "log": log})
        (self.out / f"{self.browser}.json").write_text(json.dumps(self.rows, indent=1, ensure_ascii=False), encoding="utf-8")


def reject(look, step, names=("Reject All", "Reject all", "Decline", "Dismiss sign-in")):
    state = look()
    for name in names:
        ref = find(state, name, "button")
        if ref is not None:
            step(do="click", what="press", ref=ref)
            time.sleep(2)
            return


def pick(look, step, log, field, typed, wanted, role="combobox|textbox|searchbox"):
    state = look()
    ref = find(state, field, role)
    log.append({"field": field, "ref": ref})
    if ref is None:
        log.append({"state_head": state[:3000]})
        return
    done = step(do="type", what="write", ref=ref, text=typed)
    if done["status"] != "ok":
        # The model looks again and finds the field anew, as it would.
        ref = find(look(), field, role) or ref
        step(do="type", what="write", ref=ref, text=typed)
    time.sleep(1.5)
    ref = find(look(), field, role) or ref
    step(do="select_option", what="choose", ref=ref, values=[wanted])


def national_rail(look, step, log):
    reject(look, step)
    pick(look, step, log, "Departing from", "London Eus", "London Euston")
    pick(look, step, log, "Going to", "Manchester Pic", "Manchester Piccadilly")
    log.append({"after": look()[:2500]})


def wikipedia(look, step, log):
    state = look()
    if find(state, "Search Wikipedia", "combobox|textbox|searchbox") is None:
        ref = find(state, "Search", "link|button")
        if ref is not None:
            step(do="click", what="press", ref=ref)
            time.sleep(2)
    pick(look, step, log, "Search Wikipedia", "Marie Cur", "Marie Curie")
    log.append({"after_head": look()[:600]})


def wiki_special(look, step, log):
    state = look()
    log.append({"controls": [l for l in state.split("\n") if "Search" in l][:8]})
    pick(look, step, log, "Search", "Marie Cur", "Marie Curie", role="combobox|searchbox")
    log.append({"after_head": look()[:600]})


def apg(look, step, log):
    pick(look, step, log, "State", "Col", "Colorado")


def booking(look, step, log):
    reject(look, step)
    reject(look, step, ("Dismiss sign-in",))
    pick(look, step, log, "Where are you going", "Lisbon", "Lisbon")


TRIALS = {
    "nationalrail": ("https://www.nationalrail.co.uk/live-trains/", national_rail),
    "apg": ("https://www.w3.org/WAI/ARIA/apg/patterns/combobox/examples/combobox-autocomplete-list/", apg),
    "wiki_special": ("https://en.wikipedia.org/wiki/Special:Search", wiki_special),
    "wikipedia": ("https://en.wikipedia.org/wiki/Main_Page", wikipedia),
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", default="edge")
    ap.add_argument("--out", type=Path, default=Path("trial-out"))
    given = ap.parse_args()
    given.out.mkdir(parents=True, exist_ok=True)
    trial = Trial(given.browser, given.out)
    try:
        for key, (url, plan) in TRIALS.items():
            trial.run(key, url, plan)
    finally:
        trial.first.close()
        outside.ended(given.browser)
    return 0


if __name__ == "__main__":
    sys.exit(main())
