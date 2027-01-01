"""A page of a stand-in site worked from outside in a real browser of this computer, with a profile of its own that is
thrown away: what tools/webtasks.py and the window tests stand on. Only on a machine whose screen may be used (CI)."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mibo import guards  # noqa: E402
from mibo.desk.page import PageView  # noqa: E402
from mibo.desk.pageacts import NO_KEY  # noqa: E402
from mibo.desk.pagehands import PageHands  # noqa: E402
from mibo.model import context  # noqa: E402
from mibo.safety import crossing, review  # noqa: E402
from mibo.system import browser, win32  # noqa: E402
from mibo.web import gate, pagejudge  # noqa: E402

PROGRAMS = {
    "edge": (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    "chrome": (r"C:\Program Files\Google\Chrome\Application\chrome.exe",),
    "firefox": (r"C:\Program Files\Mozilla Firefox\firefox.exe",)}
# A first start that asks nothing.
QUIET = {"browser.aboutwelcome.enabled": "false", "datareporting.policy.dataSubmissionEnabled": "false",
         "browser.shell.checkDefaultBrowser": "false", "termsofuse.acceptedVersion": "999", "browser.preonboarding.enabled": "false",
         "browser.startup.homepage_override.mstone": '"ignore"', "signon.rememberSignons": "false",
         "browser.translations.automaticallyPopup": "false"}


def program(name: str) -> str:
    return next((path for path in PROGRAMS[name] if os.path.exists(path)), "")


def arguments(name: str, profile: Path) -> tuple[str, ...]:
    profile.mkdir(parents=True, exist_ok=True)
    if name == "firefox":
        (profile / "user.js").write_text("".join(f'user_pref("{key}", {value});\n' for key, value in QUIET.items()), encoding="utf-8")
        return ("-profile", str(profile))
    return (f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check", "--disable-sync",
            "--disable-features=msEdgeFirstRunExperience,msImplicitSignin,Translate", "--lang=en-US", "--disable-session-crashed-bubble")


def passes(act: dict) -> str:
    """A stand-in for the reviewing model: what an act costs, "order" where its button, the page's own question or the terms beside it
    name one, "delete" where something goes for good."""
    if "for good" in act.get("page_says", ""):
        return "delete"
    pays = any(word in act.get("page_says", "") for word in ("\u63d0\u4ea4\u8ba2\u5355", "\u4ed8\u6b3e", "\u652f\u4ed8", "Pay", "Place order"))
    return "order" if pays or any(f"{act.get('page_says')} joins" in line for line in act.get("lines_beside", ())) else ""


# What a check for people and a sign-in wall say on the pages the trials meet, for the page judge's stand-in.
CHECKS = ("verify you are human", "security verification", "not a robot", "press & hold", "human challenge", "verifying the device",
          "not a bot", "checking your browser", "\u5b89\u5168\u9a8c\u8bc1", "person or a robot")


def judges(seen: dict, hints: dict) -> str:
    """A stand-in for the page judge's model (web/pagejudge.py): a check by the words such a page shows, else the code's reading."""
    text = f"{seen.get('title', '')}\n{seen.get('text', '')}".casefold()
    return "check" if any(word in text for word in CHECKS) else pagejudge.from_code(hints, seen.get("url", ""), "en").asks


def answer(costs: list[str], goes: bool = True) -> str:
    """The reviewing model's answer on an act and those told with it, by what each costs."""
    checks = dict.fromkeys(review.checks(), goes)
    return json.dumps({"does": "a step", "costly": costs[0], **checks, "decision": "go" if goes and not costs[0] else "ask", "reason": "stands in",
                       "also": [{"n": n, "costly": costs[n]} for n in range(1, len(costs)) if goes and not any(costs[1:n])]})


class Outside:
    """One window of a browser on a page: `hands` works it, `cards` are the questions asked, `reviews` what the app's own review
    asked the stand-in model, each with its size in tokens. `goes`: whether that model passes what costs nothing; `named`: whether
    the person had the page in front as they asked, else Mibo opened it."""

    def __init__(self, name: str, profile: Path | None = None, said: str = "", goes: bool = True, answer=lambda card: True, named: bool = True):
        # Standard: a strong model acts and a strong one reviews.
        guards.ROUND.set(guards.LEAN)
        self.name, self.said, self.goes, self.answer, self.named = name, said, goes, answer, named
        self.profile = profile or Path(tempfile.mkdtemp(prefix=f"outside-{name}-"))
        self.cards: list[dict] = []
        self.reviews: list[dict] = []
        self.judged: list[dict] = []
        # Each control held against its name: what it is called, what came of it, the words read.
        self.checks: list[tuple] = []
        self.hwnd = 0
        self.allowed = gate.Allowed(Path(tempfile.mkdtemp(prefix="outside-desk-")))

    def open(self, url: str) -> PageHands:
        self.hwnd = browser.open_window(url, exe=program(self.name), arguments=arguments(self.name, self.profile))
        return self.at(self.hwnd)

    def at(self, hwnd: int, own: set[str] | None = None, tab: str = "") -> PageHands:
        """`own` and `tab`: another page of the window, in a tab of its own beside those (desk/panel.py)."""
        view = PageView(hwnd, own=own)
        if tab:
            view.take(tab)
        self.hands = PageHands(view, SimpleNamespace(
            held=lambda: "", mode=lambda: "auto", review=self._review, ask=self._ask, said=lambda: self.said, acted=lambda: None,
            saw=lambda card, files=(): None, read_drawn=lambda image: "", busy=lambda: None, resumed=lambda: False, rested=lambda hwnd: False, doing=lambda words: None,
            cue=lambda x, y: None, goes_on=lambda: False, elsewhere=lambda: 0.0, shown=lambda hwnd, tab: False, judge=self._judge), self.allowed)
        look = self.hands.acts._drawn

        def looked(node, role):
            found = look(node, role)
            self.checks.append((node.name, *found))
            return found
        self.hands.acts._drawn = looked
        return self.hands

    def _review(self, action: dict) -> review.Verdict:
        """The app's review as desk/panel.py calls it, the model behind it stood in for."""
        said = [{"text": self.said, "at": time.time()}]
        return asyncio.run(review.decide(
            "browser", crossing.seen_beside(said, crossing.beside_of(action["page"]) or gate.host_of(action["page"])) if self.named else said, action,
            ask=self._model, attended=True, turn=("tasks", str(self.hwnd)), read={"outside": [f"open: {action['page']}"]}))

    async def _model(self, system: str, messages: list[dict]) -> str:
        second = system == review.POLICY_SECOND
        act = json.loads(messages[-1]["content"])
        self.reviews.append({"look": "second" if second else "first", "head": round(context.estimate({"messages": [{"content": system}]})),
                             "rest": round(context.estimate({"messages": messages})), "act": act})
        return json.dumps({"asked": True}) if second else answer([passes({**act, **one}) for one in (act, *act.get("then", ()))], self.goes)

    def _judge(self, seen: dict, hints: dict) -> str:
        asks = judges(seen, hints)
        self.judged.append({"url": seen.get("url"), "hints": hints, "asks": asks})
        return asks

    def _ask(self, card: dict, verdict) -> dict:
        self.cards.append({key: card.get(key) for key in ("kind", "site", "button", "to", "text", "amount", "url")})
        return {"yes": self.answer(card)}

    def close(self) -> None:
        if win32.alive(self.hwnd):
            win32.close(self.hwnd)


def aside(name: str) -> None:
    """The front off the browser's windows, as when the person is in another program. A Chromium browser answers a page's own
    confirm() and prompt() itself with Cancel unless the page is in its window activated last (javascript_dialogs/
    tab_modal_dialog_manager.cc), and a window of it in front, such as the test's own blank one, is given the front back."""
    def browsers() -> bool:
        return os.path.normcase(win32.exe_of(win32.pid_of(win32.foreground()))) == os.path.normcase(program(name))
    if browsers():
        win32.give_back(win32.user32.GetShellWindow())
    if browsers():
        # Windows lets the program change the front whose input came last: a key that means nothing.
        win32.chord([NO_KEY])
        win32.give_back(win32.user32.GetShellWindow())


def ended(name: str) -> None:
    """The processes of a browser of a test machine ended."""
    subprocess.run(["taskkill", "/F", "/T", "/IM", Path(program(name)).name], capture_output=True)
    time.sleep(1)
