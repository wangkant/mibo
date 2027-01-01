"""Acting at a point of a window's picture, through its surface (desk/surface.py).

`Sight` gates every action by what the structure names at the point; an unnamed spot needs the person's lease, asked
once per window for the task. A password, payment detail or code is never typed. The second picture after an
action shows dispatch, never proof of the outcome."""
from __future__ import annotations

import asyncio
import inspect
import re
import secrets
from collections.abc import Callable
from typing import Any

from mibo.safety.cardwait import reviewed_risk
from mibo.safety.review import DOWN
from mibo.safety.reviewfloor import carries_secret
from mibo.see import capture, words
from mibo.see.cost import read_onto, reviewed_as
from mibo.see.frame import Frame, b64, change, ring

SETTLE_S = 0.5
DRAG_STEPS = 12
# A nameless element covering this share of the window is the drawing, not a control.
DRAWN_SHARE = 0.15
# Marks are drawn only for a few named parts. On 2026-11-19 a Calculator with its 37 buttons marked had
# claude-haiku-5.5 looping on Clear and wrong digits for 16 calls (the tags are digits too); marks on dense windows
# also lost to plain pointing in the pointing study.
MARKS_MAX = 12
# Keys that may send or commit what was typed: asked each time by sight.
SENDING_KEYS = re.compile(r"^(?:(?:Ctrl|Shift|Alt)\+)*Enter$|^Ctrl\+(?:S|P)$|^Alt\+S$", re.IGNORECASE)


# --- a window

def _point_type():
    """System.Windows.Point, from WindowsBase, which UI Automation's assemblies do not load by themselves."""
    import clr  # noqa: PLC0415 platform
    clr.AddReference("WindowsBase, Version=4.0.0.0, Culture=neutral, PublicKeyToken=31bf3856ad364e35")
    from System.Windows import Point  # noqa: PLC0415 platform
    return Point


# --- the gate, the cards and the check after

class Sight:
    """Seeing and acting by picture on one surface, for one task the person asked for in chat.

    `ask(card)` shows the person a card and gives back their answer ({"yes": bool}) or None (nobody
    answered); it may be a coroutine. `held()` says why to stop now ("" to go on): the stop, the take over,
    the person using the window. Nothing the model writes counts as the person's answer."""

    def __init__(self, surface, profile, *, ask: Callable[[dict], Any], review: Callable[[str, dict], Any], task: str,
                 lang: str = "zh", who: str = "Mibo", held: Callable[[], str] = lambda: ""):
        self.surface = surface
        self.profile = profile
        self.ask = ask
        # The reviewer on one act (awaited: review.decide's Verdict), or None for a kind that is the person's.
        self.review = review
        # The text typed last, which an Enter would send.
        self.typed = ""
        self.task = " ".join(str(task).split())[:300]
        self.lang = lang
        self.who = who
        self.held = held
        self.frame: Frame | None = None
        self.lease: str = ""
        self.cards: list[dict] = []

    async def look(self) -> Frame:
        """A new picture, with the structure's few named parts as marks (none when it names many: then the
        structure is not poor and the loops read it instead)."""
        if self.surface.kind == "window":
            # Working a window brings it in front first (as the desk loop does for real input); a window that
            # still does not come in front is not captured (capture.covering).
            await self.surface.ready(None, None)
        frame = await self.surface.capture(self.profile.long_edge)
        # Read every look: a window's point lookups use what it names now.
        found = await self.surface.marks()
        if self.profile.marks and len(found) <= MARKS_MAX:
            frame.marks = {n + 1: (b[0] + b[2] / 2, b[1] + b[3] / 2, what, b) for n, (b, what) in enumerate(found)
                           if frame.inside(*frame.to_image(b[0] + b[2] / 2, b[1] + b[3] / 2))}
        self.frame = frame
        return frame

    async def _card(self, card: dict) -> dict | None:
        card = {"id": secrets.token_urlsafe(8), "task": self.task, "window": self.surface.name, **card}
        self.cards.append(card)
        answer = self.ask(card)
        if inspect.isawaitable(answer):
            answer = await answer
        return answer

    def _picture(self, at: tuple[float, float] | None) -> str:
        """The picture for the person's card, with a ring where it points."""
        image = ring(self.frame.image, *at) if at else self.frame.image.copy()
        image.thumbnail((720, 720))
        return b64(image, "JPEG", quality=65)

    async def _allowed(self, a: dict, hit: dict | None, at: tuple | None) -> tuple[str, str]:
        """("", why) to go on, or (status, line) when the person said no or was not asked."""
        do = a["do"]
        if do == "scroll":
            return "", "scrolling"
        if do in ("click", "double_click", "drag") or (do == "type" and at is not None):
            decided = await self._point_allowed(do, hit, at)
            if decided is not None:
                return decided
        if do == "type":
            if carries_secret(a["text"]):
                return "refused", ("[refused] the text looks like a password, code, key or card number; the person "
                                   "types it themselves")
            # Typing into the window is free; what an Enter sends goes to the reviewer with it.
            self.typed = a["text"]
            return "", "typing into the window"
        if do == "key":
            decided = await self._key_allowed(a["key"])
            if decided is not None:
                return decided
        return "", "moving about"

    async def _point_allowed(self, do: str, hit: dict | None, at: tuple | None) -> tuple[str, str] | None:
        """A pointer action: a spot the structure names goes by its own rules, an unsorted one needs the lease.
        None when nothing here decides it."""
        if hit and hit.get("known"):
            kind, why = await self.surface.gate("drag" if do == "drag" else "click", hit)
            if not kind:
                return None
            # What was typed by sight goes with the press that may send it.
            verdict = await self._reviewed(kind, {"target": [hit["what"]], "page_says": hit["what"], "text": self.typed})
            if verdict is not None and (verdict.decision != "ask" or verdict.down == "again"):
                return self._verdict(verdict, kind)
            card = {"type": "see_action", "kind": kind, "why": why, "target": hit["what"], "text": self.typed,
                    "picture": self._picture(at), "risk": reviewed_risk(kind, verdict), **self._why(verdict)}
            # A cost the reviewer read is the card's kind, asked every time.
            kind = read_onto(card, verdict)
            answer = await self._card(card)
            if not _yes(answer):
                return "declined", (f"[declined] the person {'said no to' if answer else 'did not answer'} "
                                    f"{kind} ({hit['what']}); nothing was done")
            return "", f"{kind}, confirmed by the person"
        if self.lease != self.surface.place() and not await self._lease(hit["what"] if hit else "", at):
            return "declined", "[declined] the person did not allow working by sight in this window; nothing was done"
        return None

    async def _key_allowed(self, key: str) -> tuple[str, str] | None:
        """A key: one that may send goes to the reviewer and, unpassed, to a card; one into nothing the
        structure names needs the lease. None when nothing here decides it."""
        focus = await self.surface.focused()
        kind, why = "", ""
        if focus.get("known") and self.surface.kind == "window":
            kind, why = await self.surface.key_gate(key, focus)
        elif focus.get("known") and key in ("Enter", "Space"):
            kind, why = await self.surface.gate("enter" if key == "Enter" else "click", focus)
        if kind or SENDING_KEYS.match(key):
            verdict = await self._reviewed(kind or "submit", {"target": [], "text": self.typed, "page_says": key})
            if verdict is not None and (verdict.decision != "ask" or verdict.down == "again"):
                return self._verdict(verdict, kind or "submit")
            card = {"type": "see_key", "key": key, "kind": kind or "submit",
                    "why": why or "a key that may send, pressed by sight", "picture": self._picture(None),
                    "text": self.typed, "risk": reviewed_risk(kind or "submit", verdict), **self._why(verdict),
                    "said": words.say(words.KEY, self.lang, who=self.who, window=self.surface.name, key=key)}
            read_onto(card, verdict)
            answer = await self._card(card)
            if not _yes(answer):
                return "declined", f"[declined] the person did not let {key} be pressed; nothing was done"
            return "", "a key confirmed by the person"
        if not focus.get("known") and self.lease != self.surface.place() and not await self._lease("", None):
            return "declined", "[declined] the person did not allow working by sight here; nothing was done"
        return None

    async def _lease(self, target: str, at: tuple | None) -> bool:
        """The card that lets the character work by sight in this window for this task; True when the person allowed
        it, and the lease is held from then on."""
        answer = await self._card({"type": "see_lease", "text": words.say(words.LEASE, self.lang, who=self.who,
                                                                           window=self.surface.name),
                                   "target": target, "picture": self._picture(at), "choices": ["allow", "no"]})
        if not _yes(answer):
            return False
        self.lease = self.surface.place()
        return True

    async def _reviewed(self, kind: str, action: dict):
        """The reviewer's verdict on an act of `kind` in this window, None when the kind is the person's. A press the
        gate could not read is judged as an outward act (see/cost.reviewed_as)."""
        return await self.review(reviewed_as(kind), {"where": self.surface.name, **action})

    @staticmethod
    def _verdict(verdict, kind: str) -> tuple[str, str]:
        """What a pass, a refusal or the reviewer's first outage this turn makes of the act: ("", line) to go on, or
        the status and line of an act not done. A second outage this turn goes to the card."""
        if verdict.down == "again":
            return "review_down", f"[not done] {kind}: {DOWN}"
        if verdict.decision == "go":
            return "", f"{kind}, passed by the app's review: {verdict.reason}"
        return "declined", f"[declined] {kind}, nothing was done. {verdict.declined()}" + (
            "; turned down three times in a row: stop and hand the task back" if verdict.stop else "")

    def _why(self, verdict) -> dict:
        """The card's line on why the reviewer did not pass it, and the reading itself for how far a yes reaches."""
        return {"review": verdict.line(self.lang), "verdict": verdict} if verdict is not None else {}

    async def act(self, a: dict) -> dict:
        """One action read by ask.read: {"status", "line"}; status ok, failed, declined, refused, handover (the
        window stopped answering) or why held."""
        try:
            return await self._act(a)
        except capture.Refused as e:
            return {"status": "handover", "line": str(e)}

    async def _act(self, a: dict) -> dict:
        why = self.held()
        if why:
            return {"status": why, "line": f"[{why}] nothing was done"}
        before = self.frame
        if before is None:
            return {"status": "failed", "line": "[failed] no picture yet: look first"}
        if a["do"] == "wait":
            await asyncio.sleep(a["seconds"])
            return {"status": "ok", "line": f"[ok] waited {a['seconds']:g}s"}
        old = capture.stale(before)
        if old:
            return {"status": "failed", "line": f"[changed] {old}; nothing was done, look again"}
        at = a.get("at")
        real = before.to_real(*at) if at else None
        hit = await self.surface.at(*real) if real else None
        if hit and hit.get("obscured"):
            return {"status": "refused", "line": f"[refused] that point is on {hit['obscured']}; nothing was done"}
        asked = len(self.cards)
        status, line = await self._allowed(a, hit, at)
        if status:
            return {"status": status, "line": line}
        if self.held():
            return {"status": self.held(), "line": f"[{self.held()}] nothing was done"}
        not_ready = await self.surface.ready(*(real or (None, None)))
        if not_ready:
            # Held (paused while the person kept using the computer), or no way to the window.
            return {"status": self.held() or "refused", "line": f"[{self.held() or 'refused'}] {not_ready}"}
        if len(self.cards) > asked:
            moved = await self._moved(a, before, real, hit)
            if moved:
                return {"status": "failed", "line": f"[changed] {moved}; nothing was done, look again"}
        refused = await self._send(a, real, before)
        if refused:
            return {"status": "failed" if refused.startswith("[failed]") else "refused", "line": refused}
        return await self._after(a, before, real, hit)

    async def _moved(self, a: dict, before: Frame, real: tuple[float, float] | None, hit: dict | None) -> str:
        """Why the act no longer lands on what the question showed, after the minutes the answer may have taken, or "".
        A part the structure names is told by its name, and by which one of that name it is (every row has a Delete);
        never by its picture, which a caret or a live row changes all the time."""
        old = capture.stale(before)
        if old or real is None:
            return old
        if hit and hit.get("known"):
            now = await self.surface.at(*real)
            if (now.get("what"), now.get("ident")) == (hit["what"], hit.get("ident")):
                return ""
            return f"{now.get('what') or 'something else'} is at that point since the question"
        fresh = await self.surface.capture(self.profile.long_edge)
        if not change(before, fresh, real, *([before.to_real(*a["to"])] if a["do"] == "drag" else []))["near"]:
            return ""
        self.frame = fresh
        return "the picture changed at that point since the question"

    async def _send(self, a: dict, real: tuple[float, float] | None, before: Frame) -> str:
        """The action itself, through the surface: a refusal line when the keyboard focus forbids it or the line the surface
        failed with (input Windows did not take), else ""."""
        do = a["do"]
        if do in ("click", "double_click"):
            return await self.surface.click(*real, count=2 if do == "double_click" else 1) or ""
        if do == "drag":
            return await self.surface.drag(*real, *before.to_real(*a["to"])) or ""
        if do == "scroll":
            return await self.surface.scroll(*real, a["amount"] if a["direction"] == "up" else -a["amount"]) or ""
        if do == "type":
            if real:
                failed = await self.surface.click(*real)
                if failed:
                    return failed
                await asyncio.sleep(0.15)
            focus = await self.surface.focused()
            if focus.get("secret"):
                return "[refused] the focus is in a password field: that is for the person to type; nothing was typed"
            if focus.get("elsewhere"):
                return "[refused] the keyboard focus is not in this window; nothing was typed"
            return await self.surface.type(a["text"]) or ""
        if do == "key":
            focus = await self.surface.focused()
            if focus.get("elsewhere"):
                return "[refused] the keyboard focus is not in this window"
            return await self.surface.key(a["key"]) or ""
        return ""

    async def _after(self, a: dict, before: Frame, real: tuple[float, float] | None, hit: dict | None) -> dict:
        """The second picture once an action was sent, and the line on what was sent and whether the picture
        changed where it pointed."""
        do, at = a["do"], a.get("at")
        where = f" at {round(at[0])},{round(at[1])} of the picture" if at else ""
        if do == "drag":
            where += f" to {round(a['to'][0])},{round(a['to'][1])}"
        on = f" on {hit['what']}" if hit else ""
        await asyncio.sleep(SETTLE_S)
        try:
            after = await self.surface.capture(self.profile.long_edge)
        except capture.Refused as e:
            return {"status": "failed", "line": f"[ok] {do}{where}{on} was sent; then {e}"}
        seen = change(before, after, *([real] if real else []), *([before.to_real(*a["to"])] if do == "drag" else []))
        self.frame = after
        if not seen["any"]:
            said = "no visible change in the picture"
        elif real is None or seen["near"]:
            said = "the picture changed where it pointed" if real else "the picture changed"
        else:
            x0, y0 = before.to_image(seen["box"][0], seen["box"][1])
            x1, y1 = before.to_image(seen["box"][0] + seen["box"][2], seen["box"][1] + seen["box"][3])
            said = (f"the picture changed, but not near the point: only from {round(x0)},{round(y0)} to "
                    f"{round(x1)},{round(y1)} of the picture")
        small = ""
        if hit and hit.get("known") and min(hit.get("size") or (99, 99)) < self.profile.floor:
            small = "; a small target, check the next picture"
        text = f" {a['text'][:60]!r}" if do == "type" else (f" {a['key']}" if do == "key" else "")
        return {"status": "ok", "line": f"[ok] {do}{text}{where}{on} was sent -> {said}{small}",
                "changed": seen["any"]}


def _yes(answer: dict | None) -> bool:
    """The person answered a card yes; no answer counts as no."""
    return bool(answer and answer.get("yes"))
