"""What a person can see of the walks in a running app: the "+" menu's walk entry (shown, with its reason, or
missing) and Settings' sections, as headless Edge draws them; the walks' own settings as GET /api/walks gives them.

    python tools/walkvisible.py --home <home> [--shot <folder>] [--out run.json]

The app must be running on that home (runtime/desktop/welcome.json). Nothing of the home's .env is read.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, required=True)
    parser.add_argument("--shot", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    url = json.loads((args.home / "runtime" / "desktop" / "welcome.json").read_text(encoding="utf-8"))["url"]
    address = urlsplit(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(path: str):
        request = urllib.request.Request(f"{address.scheme}://{address.netloc}/api/{path}",
                                         headers={"x-mibo-setup-token": address.fragment.partition("token=")[2]})
        try:
            with opener.open(request, timeout=60) as answer:
                return answer.status, json.loads(answer.read().decode())
        except urllib.error.HTTPError as error:
            return error.code, None

    status, walks = call("walks")
    row = {"compose": call("compose")[1], "walks_api": status, "walks": walks, "menu": [], "sections": []}
    with sync_playwright() as play:
        browser = play.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page(viewport={"width": 1240, "height": 900})
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)[:200]))
        page.goto(url)
        page.wait_for_selector("#side-main", timeout=60000)
        time.sleep(2)
        # The main chat's "+": every entry with its hint.
        page.locator("#side-main").click()
        time.sleep(1)
        page.locator(".chat-attach:visible").first.click()
        time.sleep(1)
        row["menu"] = [" | ".join(t.strip() for t in item.inner_text().split("\n") if t.strip())
                       for item in page.locator(".plus-menu:visible .plus-item").all()]
        if args.shot:
            args.shot.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.shot / "menu.png"))
        page.keyboard.press("Escape")
        page.locator("#side-settings").click()
        time.sleep(1.5)
        row["sections"] = [n.strip() for n in page.locator(".setup-nav-item").all_inner_texts()]
        row["page_errors"] = errors
        browser.close()
    print(json.dumps(row, ensure_ascii=False, indent=1))
    if args.out:
        args.out.write_text(json.dumps(row, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
