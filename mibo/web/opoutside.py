"""A press with an effect outside, for operate.Hands: what it is judged by (the strictest of everything it could be
a press on), the person's card or the reviewer before it, exactly one press, and a look for its result; a bare
submission or a choice watched for what it sends. A mixin of operate.Hands: its state is set in Hands.__init__."""
from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
import time
from collections.abc import Awaitable, Callable

from mibo import guards
from mibo.safety import acting
from mibo.safety.opcarry import shape, squeeze
from mibo.text import i18n
from mibo.text.pagewords import clip, fold
from mibo.web import gate

logger = logging.getLogger("mibo.web")

# The roles a look gives drawn parts (pageops drawn_lines), whose words are colours and shapes, never a name.
DRAWN = ("shape", "box", "drawing")
# How long after an action a request it set off is waited for; after a confirmed press, how long its own
# requests are let out [own choice, both].
HEAR_S = 0.4
PRESS_TAIL_S = 1.0
# How long a press is watched for its result [own choice].
PROOF_S = 12.0

# A field typed into, given back what it held before, unless someone changed it since: (typed, before).
RESTORE_JS = r"""function(pair) {
  const [typed, before] = pair;
  const e = this.nodeType === 1 ? this : this.parentElement;
  if (!e || !e.isConnected || ((e.isContentEditable ? e.innerText : e.value) || '').trim() !== typed) return false;
  if (e.isContentEditable) e.innerText = before;
  else Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), 'value').set.call(e, before);
  e.dispatchEvent(new Event('input', {bubbles: true}));
  e.dispatchEvent(new Event('change', {bubbles: true}));
  return true;
}"""


def item(facts: dict) -> str:
    """The item a control acts on as the card quotes it, with its counts and spaces aside."""
    return re.sub(r"[\d\s.,]+", "", str(facts.get("row") or ""))


def strictness(judged: dict) -> int:
    """How strictly a press is held, for the strictest of what it is a press on to decide: a floor kind (order,
    delete, account, grant), then a press in another site's frame, then outward, watch and free."""
    kind = judged["kind"]
    if kind in guards.costly():
        return 4
    if judged["why"] == gate.FRAME_WHY:
        return 3
    return 2 if kind not in ("", "watch") else 1 if kind == "watch" else 0


def costly_read(card: dict, read: dict) -> None:
    """The reviewer's reading on the card: what the act does, in the person's words, for the card to name it; a
    costly reading makes the card that cost's (order, delete, account, grant, bind), asked every time and never let
    through by a site's always-allow. A reviewer asked that gave no full reading leaves the act's cost unknown: the
    card is "unread", which no earlier yes reaches (cardwait.UNREAD)."""
    if read.get("does"):
        card["does"] = read["does"]
    if read.get("costly"):
        card["kind"], card["skippable"] = read["costly"], False
    elif read.get("unread"):
        card["unread"] = True


class Outside:
    """Presses with an effect outside, for operate.Hands."""

    async def _choosing(self, act: Callable[[], Awaitable[str]], field: str, url: str, value: str = "") -> str:
        """A box ticked, a radio or an option chosen: a post it sets off (a settings page that saves as it
        changes) is held as an account change, for the card."""
        self._choice = {"text": self._field(field, value) if value else field, "field": field,
                        "site": gate.site_of(url),
                        "out": False, "choice": True}
        try:
            line = await act()
            await asyncio.sleep(HEAR_S)
        finally:
            self._choice = None
        return line

    def _field(self, name: str, value: str) -> str:
        """A field and what it holds as the card shows them, in the interface's language: Visit date: 2026-12-05."""
        return i18n.t("browser.field", self.lang, name=name, value=value)

    def _fields(self, facts: dict) -> str:
        """The filled fields a press sends, one a line, as the card lists them, a label's own colon (ASCII or
        full-width) not doubled."""
        return "\n".join(self._field(c.rstrip(" :\uff1a"), v) if c.rstrip(" :\uff1a") else v
                         for c, v in facts.get("fields") or [])

    async def _watched(self, act: Callable[[], Awaitable[str]], button: str, facts: dict,
                       tail: float = PRESS_TAIL_S) -> str:
        """A press code could not sort, or a bare submission (gate's "watch": a form sent by GET, a shortcut, a
        drag): what leaves on it within `tail` and is its act (`_submits`: a DELETE, or a request to the page's own
        site that is not a GET) is held for its card, which act shows next with the fields it sends; nothing of the
        kind leaves, no card. Once the page's own question about it had a
        yes on its card, the press is the person's."""
        if self._again is not None:
            return await act()
        sites = {gate.site_of(await self._url()), *([gate.site_of(facts["form"]["action"])]
                                                    if (facts.get("form") or {}).get("action") else [])}
        self._watching = {"watch": True, "button": clip(" ".join(button.split()), 40), "field": "", "out": False,
                          "text": self._fields(facts), "sites": sites}
        try:
            line = await act()
            await asyncio.sleep(tail)
        finally:
            self._watching = None
        return line

    async def _judged(self, ident: int, role: str, name: str, facts: dict, url: str) -> tuple[str, str]:
        """The gate's kind for a press on one control the last look lists, by the control itself: its role, its name
        and its facts. A drawn part is judged by its own name and label, never by the colour and shape words the
        look gives the model, and one with none that hears a press asks as a press nothing reads."""
        if role in DRAWN:
            kind, why = gate.classify("click", "", role, facts, url)
            if not kind and not (facts.get("label") or facts.get("tip")) and await self.page.handled(ident):
                return "outward", "a drawn part with no name that answers a press"
            return kind, why
        return gate.classify("click", "" if role == "text" and facts.get("text") else name, role, facts, url)

    async def _pressed(self, ident: int | None, x: float | None, y: float | None, url: str,
                       release: bool = False) -> dict:
        """The strictest of everything a press could land on (the ref and every listed control under the point), as
        {"id", "facts", "role", "name", "kind", "why"}; RuntimeError says why the point cannot land."""
        listed = [] if ident is None else [ident]
        found = []
        if x is not None or release:
            p = await self.page.at(ident, x, y, press=not release)
            hit, frame, path = await self.page.under(p["x"], p["y"])
            if hit is None:
                raise RuntimeError("nothing is there to press")
            if frame:
                found.append({"id": hit, "facts": await self.page.facts(hit), "role": "", "name": "",
                              "kind": "outward", "why": gate.FRAME_WHY})
            elif not path:
                heard = await self.page.handled(hit)
                found.append({"id": hit, "facts": await self.page.facts(hit), "role": "", "name": "",
                              "kind": "outward" if heard else "",
                              "why": "a press on what the look does not list, which answers a press" if heard
                              else "nothing there answers a press"})
            listed = path + [i for i in listed if i not in path]
        for i in listed:
            role, name = self.page.last.get(i, ("", ""))
            facts = await self.page.facts(i)
            if i in self.page.outer:
                # A part of a clickable split into parts: the press is the clickable's too, by its words and facts,
                # and named by the clickable's words where nothing is stricter.
                whole = await self.page.facts(self.page.outer[i])
                kind, why = gate.classify("click", "", "clickable", whole, url)
                found.append({"id": i, "facts": facts, "role": role, "name": whole.get("text") or name,
                              "kind": kind, "why": f"a part of a clickable: {why}"})
            kind, why = await self._judged(i, role, name, facts, url)
            found.append({"id": i, "facts": facts, "role": role, "name": name, "kind": kind, "why": why})
        # The first of the strictest: the control under the point before those round it and the ref.
        return max(found, key=strictness)

    async def _outside(self, kind: str, why: str, ident: int, button: str, facts: dict, url: str, element: str,
                       press: Callable[[], Awaitable[str]]) -> dict:
        """An action with an effect outside: the person's press on a card first (unless they let this kind
        through on this site, at the app, or the reviewer passed it), then exactly one press, then a look
        for its result. In read only nothing is pressed."""
        said = str(facts.get("said") or "")
        if acting.decide(self.mode(), kind) == "refuse":
            return {"status": "failed", "kind": kind,
                    "line": f"[read-only] {kind} ({button[:40]}): the person set the browser to read only, so nothing "
                            f"was pressed; read and tell them, or ask_person"}
        once = (kind, shape(url), button, said, self.page.near.get(ident, ""))
        words = (kind, shape(url), str(facts.get("to") or ""), squeeze(said))
        # What code notices of the press for the reviewer (guards.settle): in the lean set a press made again.
        noted: dict = {}
        done = await self._done_before(once, words, kind, button, said, noted)
        if done:
            return done
        # A form that still wants their password, card or code goes to them before any card.
        missing = await self.page.secret_unfilled(ident)
        if missing is not None:
            return {"status": "refused", "kind": kind,
                    "line": f"[handover] the form needs their own {missing or 'password'} first, a secret field "
                            f"never typed for them; it has the focus now, and they tell you once it is in"}
        card, typed = self._outside_card(kind, why, button, facts, url, element)
        kind = card["kind"]
        kept, again = self._answer_to(card["act"])
        if kept is not None and not kept.get("yes"):
            return {"status": "declined", "kind": kind, "line": f"[declined] the person said no to {kind} "
                                                                f"({button[:40]}) before in this turn; nothing was pressed"}
        late = None
        if kept is not None and "step" not in kept:
            # A yes typed after its turn ended (Operating.keep): spent on this one press, if it shows what was asked.
            late, kept = self.kept.pop(card["act"]), None
            again = late.get("shown") != card["shown"] or bool(typed)
        if late and not again and not self._never(card["site"]):
            card["kind"] = late["kind"]
            skipped, decision, passed = False, "kept", ""
        else:
            skipped, decision, passed = await self._decide_outside(card, kept, why, facts, typed, noted.get("facts", []))
            if again and (skipped or decision == "go"):
                skipped, decision = False, "ask"
        kind = card["kind"]
        if decision == "turned":
            return {"status": "declined", "kind": kind, "line": f"[declined] {kind} ({button[:40]}): {passed}; "
                                                                "nothing was pressed"}
        if decision == "down":
            # The reviewer could not be reached, the first time this turn: not pressed and not a refusal.
            return {"status": "review_down", "kind": kind, "line": f"[not done] {kind} ({button[:40]}): {passed}"}
        if not skipped and decision not in ("go", "kept"):
            ended, ident = await self._asked_outside(card, ident, facts)
            if ended:
                return ended
        seen_before = await self._count(said)
        self.acted()
        line = await self._let_out(press, ident, url, said, kind)
        if not line.startswith("[ok]"):
            return {"status": "failed", "kind": kind, "line": line}
        self.confirmed = True
        # What was typed before this press went with it: the person confirmed the form it sits in.
        for t in self.typed:
            t["out"] = True
        proof = await self._proof(ident, said, seen_before) if said else ""
        self.pressed[once] = await self._shown()
        if said:
            self.sent.add(words)
        how = ("let through by the person's setting for this site" if skipped else passed if decision == "go"
               else "confirmed by the person" + (" before in this turn" if decision == "kept" else ""))
        again = "; it went out once already in this run" if noted.get("facts") else ""
        return {"status": "ok", "kind": kind, "outside": True,
                "line": f"{line} ({kind}, {how}; pressed once{again}){proof}"}

    async def _done_before(self, once: tuple, words: tuple, kind: str, button: str, said: str,
                           noted: dict) -> dict | None:
        """A press made once in this run on the person's word, on a page that has not changed since, or the same
        words to the same place: in the full set not made again, the result; in the lean set a fact on `noted` for
        the reviewer (guards web.twice), and None, as for a press not made yet."""
        if once in self.pressed and self.pressed[once] == await self._shown():
            if guards.settle(guards.Finding("web.twice"), noted) is None:
                return None
            return {"status": "ok", "kind": kind, "proven": True,
                    "line": f"[already] {kind} on {button[:40]!r} was pressed once in "
                    f"this run, on the person's word, and nothing on the page has changed since; pressing it again "
                    f"would do it twice, or undo it. It is done: say done, or go on with what is left of the task"}
        if not (said and words in self.sent) or guards.settle(guards.Finding("web.twice"), noted) is None:
            return None
        # The same words to the same place a second time: they went once, on the person's yes. What was typed again
        # goes back out of the box, so nothing is left there to send by itself.
        for t in [t for t in self.typed if not t["out"] and squeeze(t["text"]) == squeeze(said)]:
            try:
                await self.page.on_node(t["node"], RESTORE_JS, [t.get("shows", t["text"]), t["before"]])
            except Exception:
                logger.debug("[Agent] operate: a field typed into twice was gone before it could be put back")
            self.typed.remove(t)
        return {"status": "ok", "kind": kind, "proven": True,
                "line": f"[already] {clip(said, 60)!r} went out once in this run ({kind}), on the person's word; "
                f"sending it again would put it there twice, so nothing was pressed and the box was put back. "
                f"It is done: say done, or go on with what is left of the task"}

    def _outside_card(self, kind: str, why: str, button: str, facts: dict, url: str,
                      element: str) -> tuple[dict, list[str]]:
        """The card for a press with an effect outside, with the act it is (one question for it in this turn), and
        whatever else typed on this site may leave with it, as "field: text" lines. A press in another site's frame
        is "framed": the person's every time, never the reviewer's, who could not read what is pressed, never let
        through by a site's always-allow (guards web.frame)."""
        framed = why == gate.FRAME_WHY and guards.settle(guards.Finding("web.frame"), {}) is not None
        site = gate.site_of(url)
        said = str(facts.get("said") or "")
        fields = self._fields(facts)
        card = {"id": secrets.token_urlsafe(8), "kind": kind, "site": site, "url": url, "button": button[:120],
                "to": str(facts.get("to") or "")[:80], "label": element[:120], "why": why[:200],
                # What leaves with the press: its words, else a form's filled fields; a press with neither quotes the
                # item it acts on.
                "text": (said or fields or str(facts.get("row") or ""))[:2000],
                # Words that leave with the press, which the question keeps in sight (asked.question); not the item a
                # press acts on.
                "sends": bool(said or fields),
                "skippable": kind not in guards.costly() and not framed, "framed": framed}
        # Whatever was typed on this site in this run and not let out yet may leave with the press, not only the
        # box beside the button: the reviewer and code's floor (an address or number they never gave) see it all.
        typed = [f"{t['field']}: {t['text']}" for t in self.typed if not t["out"] and t["site"] == site
                 and squeeze(t["text"]) not in squeeze(card["text"])]
        if kind not in guards.costly() and gate.hands_over("\n".join([card["text"], *typed])):
            # An identity number handed over is costly by its shape, whatever the button says.
            card["kind"], card["skippable"] = "grant", False
        if kind not in guards.costly() and gate.authorizes(url, str((facts.get("form") or {}).get("action") or "")):
            # A press that sends something on an OAuth authorization page grants a client access: costly by the
            # page's shape, asked every time (gate.authorizes).
            card["kind"], card["skippable"] = "grant", False
        # The act, for its one question in this turn: the person's answer to it before stands.
        card["act"] = ("outside", card["kind"], site, button[:120], said, card["to"])
        # What else the act is, for a yes typed after its turn ended to be held to (Operating.keep): its page, fields,
        # item and amount to the last digit, as two orders or invoices differ in a number alone.
        card["shown"] = [url, fields, str(facts.get("row") or ""), str(facts.get("money") or "")]
        return card, typed

    async def _decide_outside(self, card: dict, kept: dict | None, why: str, facts: dict,
                              typed: list[str], noticed: list[str] = ()) -> tuple[bool, str, str]:
        """(goes with no card, what decided: "kept", "ask", "go", "turned" or "down", its line). The site's always-allow
        turns only the reviewer's "ask" on an act it read whole as costing nothing into a press."""
        kind, site = card["kind"], card["site"]
        # The person's Never allow row for the site: before a kept yes and before the frame's card.
        never = self._never(site)
        if never:
            return False, "turned", never
        # A yes to a costly act before carries no second one (cardwait.reaches), nor one to an act on a site the
        # person's rule asks about every time or never allows (safety/rules.py).
        if kept and not kept.get("costly") and kind not in guards.costly() and self.allowed.decision(site) not in (
                "ask", "deny"):
            return False, "kept", ""
        # A press or Enter in another site's frame, in the full set: the card, never the reviewer.
        if card.get("framed"):
            return False, "ask", ""
        # What the press sends goes as text; the item a press acts on is what the page says of it.
        row = "" if card["sends"] else card["text"]
        decision, passed, read = await self._decided(
            kind, site, {"target": [card["to"]] if card["to"] else [],
                         "text": "\n".join([card["text"] if card["sends"] else "", *typed]).strip()[:2000],
                         "page_says": f"{card['button']} ({clip(row, 80)})" if row else card["button"],
                         "fields": ["password"] if (facts.get("form") or {}).get("password") else [],
                         "facts": list(noticed)})
        costly_read(card, read)
        if card["kind"] == "order" and facts.get("money"):
            card["amount"] = str(facts["money"])[:40]
        # Away from the app, a site's always-allow lets nothing through in the full set (guards web.always_away).
        skipped = (decision == "ask" and read.get("by") == "review" and read.get("complete") and card["skippable"]
                   and self.allowed.decision(site) == "allow"
                   and (self.attended() or guards.settle(guards.Finding("web.always_away"), {}) is None)
                   and self.allowed.skips(site))
        return skipped, decision, passed

    async def _asked_outside(self, card: dict, ident: int, facts: dict) -> tuple[dict | None, int]:
        """The card put to the person, and on their yes what it showed checked again on the page: (the result when
        the press is not made, else None; the control's id now, a control drawn again being found again)."""
        kind, button, said = card["kind"], card["button"], str(facts.get("said") or "")
        try:
            card["picture"] = await self.page.screenshot()
        except Exception:
            card["picture"] = ""
        # The control, for a ring that stays on it while the card waits.
        card["node"] = ident
        answer = await self.ask(card)
        if answer is None:
            return {"status": "declined", "kind": kind,
                    "line": f"[declined] nobody answered the card for {kind} ({button[:40]}); nothing was pressed"}, ident
        if answer.get("waiting"):
            # Its time ran out with the card up: the act waits on it, and the card stays answerable.
            return {"status": "waiting", "kind": kind, "result": answer["waiting"],
                    "line": f"[waiting] the card for {kind} ({button[:40]}) waits for the person's answer; "
                            f"nothing was pressed"}, ident
        self.kept[card["act"]] = {"yes": bool(answer.get("yes")), "costly": card["kind"] in guards.costly(),
                                  "step": self._step}
        if not answer.get("yes"):
            # What was typed for it stays unsent: the run puts it back when it ends.
            for t in self.typed:
                if not t["out"]:
                    t["no"] = True
            return {"status": "declined", "kind": kind,
                    "line": f"[declined] the person said no to {kind} ({button[:40]}); nothing was pressed"}, ident
        if answer.get("never") and card["skippable"]:
            self.allowed.set(card["site"], True)
        # What the card showed must still be what is pressed (a control drawn again is found again).
        again = None
        with contextlib.suppress(Exception):
            ident = await self._fresh(ident) or ident
            again = await self.page.facts(ident)
        # The words, the recipient, a form's fields, and the item a press with neither acts on (its numbers aside: a
        # live count moves) all as shown.
        if again is None or str(again.get("said") or "") != said or str(again.get("to") or "") != str(
                facts.get("to") or "") or (not said and self._fields(again) != self._fields(facts)) or (
                not card["sends"] and item(again) != item(facts)):
            return {"status": "failed", "kind": kind,
                    "line": "[changed] the page changed since the card; nothing was pressed, look again"}, ident
        return None, ident

    async def _let_out(self, press: Callable[[], Awaitable[str]], ident: int, url: str, said: str, kind: str) -> str:
        """The one press, and what the person let out goes out: this press's own site's requests, a post once one
        carries the card's words (a page that swaps them as the button goes down sends nothing). A press in a frame
        from another site sends to that frame's site. The press's line, or a [changed] line when what it sent was
        stopped."""
        self._pressing = {"site": gate.site_of(self.page.frame_url(ident) or url), "said": said, "matched": False,
                          "aside": [], "kind": kind}
        try:
            line = await press()
            await asyncio.sleep(PRESS_TAIL_S)
        finally:
            pressed, self._pressing = self._pressing, None
        swapped = bool(said and not pressed["matched"] and pressed["aside"])
        for params in pressed["aside"]:
            await self.tab.cdp("Fetch.failRequest" if swapped else "Fetch.continueRequest",
                               {"requestId": params["requestId"], **({"errorReason": "BlockedByClient"} if swapped else {})})
        if swapped:
            return ("[changed] what the page sent on the press did not carry the words the card showed; it was "
                    "stopped and nothing went. Look again")
        return line

    async def _shown(self) -> int:
        try:
            return hash(await self.page.visible_text())
        except Exception:
            return 0

    async def _count(self, said: str) -> int:
        if not said:
            return 0
        try:
            return (await self.page.visible_text()).count(fold(said).strip()[:200])
        except Exception:
            return 0

    async def _proof(self, ident: int, said: str, seen_before: int) -> str:
        """Sent is not done: the box emptied, or the words showing once more on the page."""
        start = time.monotonic()
        while time.monotonic() - start < PROOF_S:
            if await self._count(said) > seen_before:
                return f"; the page now shows {said[:60]!r}"
            try:
                if not str((await self.page.facts(ident)).get("said") or ""):
                    return "; the box is empty again"
            except Exception:
                pass
            await asyncio.sleep(1.0)
        return "; not seen on the page yet: look before saying it went through, and never press again"
