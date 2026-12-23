"""The page's own requests while operate.Hands acts: paused and looked at, what carries text typed in the run (or
a choice made in it, or leaves on a watched press, or takes the page to another site) held for a card, the rest let
through untouched; a held request let go on yes and dropped on no; and at the end, what was typed and never let out
put back. A mixin of operate.Hands: its state is set in Hands.__init__."""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import secrets
import time
from urllib.parse import urlsplit

from mibo import guards
from mibo.safety.crossing import named
from mibo.safety.given import internal, names_host
from mibo.safety.opcarry import (
    bears,
    digest,
    leaves_of,
    leaving,
    method_of,
    only_reads,
    squeeze,
    summary_of,
    texts_of,
)
from mibo.text.pagewords import clip
from mibo.web import gate
from mibo.web.opoutside import HEAR_S, RESTORE_JS, costly_read
from mibo.web.opsaid import SAID

logger = logging.getLogger("mibo.web")

# Requests the page makes while the character operates that are paused and looked at: navigations, and the kinds
# that can send or change something. Images, scripts, styles, fonts and media load untouched until something is
# typed (TYPED_WATCHED): from then on a picture's address could carry it to another site. An event stream comes with
# XHR: named by its own kind, a WebView2 runtime of version 131 refuses the whole watch, and so the typing.
WATCHED = [{"urlPattern": "*", "resourceType": kind, "requestStage": "Request"}
           for kind in ("Document", "XHR", "Fetch", "Ping", "Other")]
TYPED_WATCHED = WATCHED + [{"urlPattern": "*", "resourceType": kind, "requestStage": "Request"}
                           for kind in ("Image", "Script", "Stylesheet", "Font", "Media")]
# After a link the run followed or an address it was let go to, how long the page may go on to other sites by
# itself (a redirect, a search result's hop) without a card [own choice].
FOLLOW_S = 10.0


class Holding:
    """The page's own requests, for operate.Hands."""

    async def _watch(self) -> None:
        """Requests of the operated tab are paused and looked at, from the first look on; a file chooser the page
        opens is caught, never shown, and its dialogs are answered here."""
        if self._paused is not None or self._closed:
            return
        # Kept once the watch is on: a start that broke off (the page did not answer, its tab closed) is made again
        # at the next look, so no step ever runs with the page's requests unwatched; the handlers of a start that
        # broke off hand nothing on.
        paused = self._paused = asyncio.Queue()
        loop = asyncio.get_running_loop()

        # The browser's events come on its own thread: what they set off runs in this request's context, so it
        # reads the guardrail set and marks the record as the act does (guards.now).
        context = contextvars.copy_context()

        def heard(params: dict) -> None:
            # On the browser's own thread: handed to the loop, never answered here.
            if not self._closed and self._paused is paused:
                loop.call_soon_threadsafe(paused.put_nowait, params)

        def chooser(params: dict) -> None:
            if not self._closed:
                self._file = params

        def answer(params: dict) -> None:
            self._answering = loop.create_task(self._dialog(params))

        def dialog(params: dict) -> None:
            # Answered at once on the loop: the page, and the step that opened the dialog, wait for it.
            if not self._closed and self._paused is paused:
                loop.call_soon_threadsafe(answer, params, context=context)

        def answered(params: dict) -> None:
            if self._noting:
                self._status[str(params.get("requestId") or "")] = int((params.get("response") or {}).get("status") or 0)

        def socket(params: dict) -> None:
            # A socket is not a request the browser lets anyone hold (Fetch never sees it): one to another site while
            # typed text waits is told, as what the app could not stop.
            if not self._closed and self._paused is paused:
                loop.call_soon_threadsafe(self._socket, str(params.get("url") or ""))
        try:
            self._address = await self._url()
            self.sites.add(gate.site_of(self._address))
            self._frame = (await self.tab.cdp("Page.getFrameTree", {}))["frameTree"]["frame"]["id"]
            await self.tab.events("Fetch.requestPaused", heard)
            await self.tab.events("Page.fileChooserOpened", chooser)
            await self.tab.events("Page.javascriptDialogOpening", dialog)
            await self.tab.events("Network.responseReceived", answered)
            await self.tab.events("Network.webSocketCreated", socket)
            await self.tab.cdp("Network.enable", {})
            await self.tab.cdp("Fetch.enable", {"patterns": WATCHED})
        except BaseException:
            self._paused = None
            raise
        try:
            await self.tab.cdp("Page.enable", {})
            await self.tab.cdp("Page.setInterceptFileChooserDialog", {"enabled": True})
        except Exception:
            logger.info("[Agent] operate: the browser would not catch file choosers; a page may open one",
                        exc_info=True)
        self._drain = asyncio.create_task(self._let_through())

    async def _let_through(self) -> None:
        """Each paused request in turn: held for a card, set aside beside a confirmed press, or let go."""
        while not self._closed:
            params = await self._paused.get()
            try:
                await self._sort(params)
            except Exception:
                logger.debug("[Agent] operate: a paused request could not be let through", exc_info=True)

    async def _sort(self, params: dict) -> None:
        """One paused request: held (the page's own navigation with its card at once), set aside, or let go, a
        navigation of the page's main frame making its site one of the run's."""
        request = params.get("request") or {}
        site = gate.site_of(str(request.get("url") or ""))
        get = str(request.get("method") or "GET").upper() in ("GET", "HEAD", "OPTIONS")
        top = params.get("resourceType") == "Document" and params.get("frameId") == self._frame
        carried = self._carries(params)
        if not top and not carried and self._covert(params, site):
            # What was typed is on the page and not sent yet: another site's request that may carry it in a form
            # code cannot read does not go, and nobody is asked (`_covert`).
            await self._drop(params, False)
            self._told.append(f"[not sent] the page's {params.get('resourceType') or 'request'} to "
                              f"{urlsplit(str(request.get('url') or '')).hostname or site}, another site, while what "
                              f"was typed was not sent yet; it was stopped")
            return
        shut = self._shut(str(request.get("url") or "")) if top else ""
        if shut:
            # However it is reached (a link pressed, a form, the page's own script, a redirect, a confirmed press):
            # dropped with no card and no reviewer, and the page stays where it was.
            await self._drop(params, True)
            self._told.append(f"[refused] the page tried to go on to {site}: {shut}; it stayed where it was. "
                              f"Ask them")
            self._turned = {"status": "refused", "kind": "leave"}
            return
        hold = self._hold(params, carried, site, get, top)
        if hold is None:
            return
        if hold and top:
            # The page cannot be read while its own navigation waits: that card comes at once.
            self._navs.append((asyncio.create_task(self._held_nav(params, hold)), params))
            return
        if hold:
            self._holding.append((params, hold))
            return
        if top:
            self.sites.add(site)
            self._address = str(request.get("url") or "")
            # What was typed and now goes to its own site in the page's address has gone: a request of that
            # site carrying it later carries nothing new.
            for t in self.typed:
                if t["site"] == site and bears(texts_of(request), t["text"]):
                    t["went"] = True
        if self._noting and not get:
            # What went out while an act call ran, for its Noticed line.
            parts = urlsplit(str(request.get("url") or ""))
            self._went.append((f"{str(request.get('method')).upper()} {parts.hostname or ''}{parts.path}"[:120],
                               str(params.get("networkId") or "")))
        await self.tab.cdp("Fetch.continueRequest", {"requestId": params["requestId"]})

    def _hold(self, params: dict, carried: list[dict], site: str, get: bool, top: bool) -> list[dict] | None:
        """What a paused request is held for, the entries its card is about ([] when it goes on), or None when it
        waits beside a confirmed press."""
        request = params.get("request") or {}
        url = str(request.get("url") or "")
        if top and not carried and site not in self.sites and internal(url) and not internal(
                self._address) and not names_host(url, [self.said()]):
            # A page of the web going on to an address inside the person's own network, whatever led there.
            return [{"leave": True, "inside": True, "field": "", "text": ""}]
        press = self._pressing
        sends = not get and params.get("resourceType") != "Ping"
        if press is not None and not (carried and site != press["site"]):
            # A confirmed press: its own site's requests go, a post only once one is seen carrying the card's
            # words; the others wait for the press to end beside it.
            if not get and press["said"] and not press["matched"]:
                if not bears(texts_of(request), press["said"]):
                    press["aside"].append(params)
                    return None
                press["matched"] = True
            return []
        if not top and only_reads(request, carried, params.get("resourceType") == "Ping"):
            return []
        # A press or a choice watched is judged by what it sends, whatever its address is called and whatever of the
        # person's words the page puts in it: none of its requests goes by rule (the reviewer, then web/older.py).
        if self._watching is not None and sends and self._submits(request):
            return [self._watching, *carried]
        if carried:
            return carried
        if self._choice is not None and sends:
            return [self._choice]
        if top and site not in self.sites and time.monotonic() > self._follow_until and guards.older("web").leaves():
            # The page going by itself to a site that is not the run's, held in the full set (guards web.leave).
            return [{"leave": True, "field": "", "text": ""}]
        return []

    def _covert(self, params: dict, site: str) -> bool:
        """While text typed in the run (not let out, not gone to its own site) is on the page: a request to another
        site that has a body, is an event stream, or asks an address with a query it did not ask before the typing
        (one character a request). It may carry the text in a form no check reads (hex, a cipher), so it does not
        go; what goes to the text's own site, encrypted or not, is that site's own business."""
        request = params.get("request") or {}
        parts = urlsplit(str(request.get("url") or ""))
        pending = {t["site"] for t in self.typed if not t["out"] and not t.get("went")}
        if not pending or site in pending:
            self._queries.setdefault((parts.netloc, parts.path), set()).add(parts.query)
            return False
        if params.get("resourceType") == "EventSource" or request.get("hasPostData") or request.get("postData"):
            return True
        return bool(parts.query) and parts.query not in self._queries.get((parts.netloc, parts.path), ())

    def _socket(self, url: str) -> None:
        site = gate.site_of(url.replace("ws", "http", 1))
        if any(not t["out"] and not t.get("went") and t["site"] != site for t in self.typed):
            self._told.append(f"[socket] the page opened a connection to {site}, another site, while what was typed "
                              f"was on the page; what goes over it cannot be seen or stopped, so tell them")

    def _carries(self, params: dict) -> list[dict]:
        """The typed entries a paused request carries, in its body or address: a GET only when it goes to
        another site than the one the text was typed on (a new tab, a fetch), or to it when it holds an identity
        number (gate.hands_over); a search box's text goes to its own site by any method. The person's own words
        typed on a site they named (`asked`) are carried only to another site."""
        request = params.get("request") or {}
        if not self.typed:
            return []
        get = method_of(request) in ("GET", "HEAD", "OPTIONS")
        site = gate.site_of(str(request.get("url") or ""))
        if not get and request.get("hasPostData") and not request.get("postData") and not request.get("postDataEntries"):
            # A body the browser would not show: whatever was typed may be in it.
            return [t for t in self.typed if not ((t.get("asked") or t.get("search")) and site == t["site"])]
        texts = texts_of(request)
        # Typed a key at a time, a field's text is sent as it grows: to another site, any start of it is carried.
        starts = {squeeze(x) for x in texts if squeeze(x)}
        return [t for t in self.typed if not (site == t["site"] and (t.get("asked") or t.get("went") or (
                    (get or t.get("search")) and not gate.hands_over(t["text"]))))
                and (bears(texts, t["text"]) or (site != t["site"] and any(squeeze(t["text"]).startswith(x)
                                                                           for x in starts)))]

    def _submits(self, request: dict) -> bool:
        """A request that leaves on a watched press and is its act: a DELETE (by a delete word in its path too, in the
        full set), or one to the page's own site or its form's (a save, a submission). The page's monitoring and
        reads to its other hosts on the same click are not the press's act."""
        if method_of(request, words=False) == "DELETE" or guards.older("web").says_delete(request):
            return True
        return gate.site_of(str(request.get("url") or "")) in self._watching["sites"]

    async def _held_cards(self) -> dict:
        """The requests held since the last look, one card per act: {"status", "line", "kind"}, status "declined",
        "waiting" or "not_done" as their answers went; a press confirmed meanwhile never lets out what came before it."""
        lines, ended, results = [], {"status": "ok", "kind": ""}, []
        if self._holding and not guards.older("web").one_by_one():
            results.append(await self._held_press())
        while self._holding:
            # It leaves the list only once answered: if this step breaks off, close() still drops it.
            results.append(await self._held_card(*self._holding[0]))
            self._holding.pop(0)
        for held in results:
            if held["line"]:
                lines.append(held["line"])
            if held["status"] != "ok":
                ended = {k: held[k] for k in ("status", "kind", "result") if k in held}
        return {**ended, "line": "\n".join(lines)}

    async def _held_press(self) -> dict:
        """The lean set's one reading of a press (design 3.1): every request held that it sent to the page's own site
        or its form's, the choice it saves and the words of a dialog the step answered go to the reviewer together;
        all of it goes on a pass or a yes, none of it on a refusal, a no or no answer. What carries their typing to
        another site and the page's own navigation stay one by one (`_held_card`). {"status", "line", "kind"}."""
        def site_of(params: dict) -> str:
            return gate.site_of(str((params.get("request") or {}).get("url") or ""))
        mine = [(params, carried) for params, carried in self._holding if not carried[0].get("leave")
                and all(c.get("site", site_of(params)) == site_of(params) for c in carried)]
        if not mine:
            return {"status": "ok", "kind": "", "line": ""}
        ids = {id(params) for params, _ in mine}
        try:
            return await self._press_read(mine)
        finally:
            # They leave the list only once answered: if this step breaks off, close() still drops them.
            self._holding = [held for held in self._holding if id(held[0]) not in ids]

    async def _press_read(self, mine: list[tuple[dict, list[dict]]]) -> dict:
        cards = [await self._card_of_held(params.get("request") or {}, carried, False) for params, carried in mine]
        # The strictest request leads the reading: a costly one if any.
        lead = next((i for i, (c, _) in enumerate(cards) if c["kind"] in guards.costly()), 0)
        card = dict(cards[lead][0])
        site = card["site"]
        card["text"] = "\n".join(dict.fromkeys(c["text"] for c, _ in cards if c["text"]))[:2000]
        # The same request again (a retry) is the same act.
        card["act"] = act = ("press", card["kind"], site, tuple(dict.fromkeys(c["act"] for c, _ in cards)))
        went = "; ".join(dict.fromkeys(w[0] for _, w in cards))
        would = "; ".join(dict.fromkeys(w[1] for _, w in cards))
        entries = [c for _, carried in mine for c in carried]

        async def drop() -> None:
            for params, _ in mine:
                await self._drop(params, False)
        if any(c.get("declined") for c in entries):
            await drop()
            return {"status": "declined", "kind": card["kind"],
                    "line": f"[declined] {would}; the person said no to this press, so it was dropped"}
        kept, again = self._answer_to(act)
        if kept and kept.get("yes") and kept.get("costly"):
            # A costly yes goes with the step it was given in (`_held_card`).
            if "step" not in kept:
                kept = self.kept[act] = {**kept, "step": self._step}
            elif kept["step"] is not self._step:
                kept = None
        if kept is not None:
            decision, passed, read = "kept", kept.get("line", ""), kept.get("read", {})
        else:
            requests = [summary_of(params.get("request") or {}) for params, _ in mine]
            also = [f"it also sends {r['method']} {r['address']} ({', '.join(r['values'])[:120]})"
                    for i, r in enumerate(requests) if i != lead]
            decision, passed, read = await self._decided(card["kind"], site, {
                "text": card["text"], "page_says": card["button"], "request": requests[lead],
                "effects": (["the page saves the choice the moment it is made"] if any(
                    c.get("choice") for c in entries) else []) + list(dict.fromkeys(also)),
                "facts": [f for c, _ in cards for f in c.get("facts", [])] + list(self._facts.get("facts", []))})
        costly_read(card, read)
        if again and decision in ("go", "ask"):
            decision, passed = "ask", ""
        if decision == "read":
            await drop()
            return {"status": "failed", "kind": card["kind"], "line": f"[read-only] {would}; the person set the "
                    f"browser to read only, so it was dropped"}
        if decision == "turned" or (kept or {}).get("turned"):
            self.kept[act] = {"turned": True, "line": passed, "read": read}
            await drop()
            return {"status": "declined", "kind": card["kind"], "line": f"[declined] {would}; {passed}"}
        if decision == "down":
            await drop()
            return {"status": "review_down", "kind": card["kind"], "line": f"[not done] {would}; {passed}"}
        answer = kept if kept is not None else {"yes": True} if decision == "go" else None
        pressed = next((c for c in entries if c.get("watch") or c.get("choice")), None)
        theirs = any(bears(texts_of(params.get("request") or {}), t["text"]) for params, _ in mine for t in self.typed)
        if (answer is None and decision == "ask" and passed and card["kind"] not in guards.costly() and pressed
                and not theirs and not self._asked_for(pressed)):
            # Not passed, not costly, nothing of theirs in it and not what they asked for: the whole press is dropped
            # and the person is told it was not done (design 5.3), as the full set cancels it request by request.
            await drop()
            return {"status": "not_done", "kind": card["kind"],
                    "line": f"[not done] {would}, and the review did not pass it, so nothing it sends went and the "
                            f"change did not take effect; tell them it was not done"}
        if answer is None:
            try:
                card["picture"] = await asyncio.wait_for(self.page.screenshot(), 3)
            except Exception:
                card["picture"] = ""
            answer = await self.ask(card)
            if answer is not None and not answer.get("waiting"):
                self.kept[act] = {**answer, "read": read, "costly": card["kind"] in guards.costly(),
                                  "step": self._step}
        elif decision == "go":
            self.kept[act] = {"yes": True, "line": passed, "read": read}
        if answer and answer.get("waiting"):
            await drop()
            return {"status": "waiting", "kind": card["kind"], "result": answer["waiting"],
                    "line": f"[waiting] {would}; the card waits for the person's answer, so it was held back"}
        if answer and answer.get("yes"):
            self.confirmed = True
            self.acted()
            for params, carried in mine:
                # A bare submission the person let out took all that was typed for it.
                for t in self.typed if carried[0].get("watch") else carried:
                    t["out"] = True
                await self.tab.cdp("Fetch.continueRequest", {"requestId": params["requestId"]})
            how = (passed or "the person's answer to this act before") if decision == "kept" else (
                passed if decision == "go" else "the person said yes on a card")
            return {"status": "ok", "kind": card["kind"], "line": f"[held] {went}: {how}, and it went"}
        await drop()
        for _, carried in mine:
            for t in self.typed if carried[0].get("watch") else carried:
                t["no"] = True
            if carried[0].get("watch") or carried[0].get("choice"):
                carried[0]["declined"] = True
        return {"status": "declined", "kind": card["kind"], "line": f"[declined] {would}; the person "
                f"{'said no' if answer else 'did not answer'}, so it was dropped"}

    def _asked_for(self, pressed: dict) -> bool:
        """The person's own words name this press or choice and its site: what it sends is asked, not dropped."""
        said = self.said()
        sites = pressed.get("sites") or {pressed.get("site")}
        return named(pressed.get("button") or pressed.get("field") or "", said) and any(
            named(site or "", said, site=True) for site in sites)

    async def _held_nav(self, params: dict, carried: list[dict]) -> None:
        """The page's own navigation, held: its card at once, its outcome among what the page did, for the next
        line."""
        held = await self._held_card(params, carried, top=True)
        self._told.append(held["line"])
        if held["status"] in ("declined", "waiting", "review_down"):
            self._turned = {k: held[k] for k in ("status", "kind", "result") if k in held}

    async def _held_card(self, params: dict, carried: list[dict], top: bool = False) -> dict:
        """One held request's card: let go on yes, dropped on no (a page navigation answered 204, so the page stays),
        {"status", "line", "kind"}; after a no to a press nothing more it sends goes, and nobody is asked again."""
        first = carried[0]
        card, what = await self._card_of_held(params.get("request") or {}, carried, top)
        if first.get("declined"):
            await self._drop(params, top)
            return {"status": "declined", "kind": card["kind"],
                    "line": f"[declined] {what[1]}; the person said no to this press, so it was dropped"}
        act = card["act"]
        kept, again = self._answer_to(act)
        if kept and kept.get("yes") and kept.get("costly"):
            if "step" not in kept:
                # A yes typed for it after its turn ended (Operating.keep): it goes with this step alone.
                kept = self.kept[act] = {**kept, "step": self._step}
            elif kept["step"] is not self._step:
                kept = None
        decision, passed, read = await self._held_decided(card, params.get("request") or {}, carried, kept)
        costly_read(card, read)
        if again and decision in ("go", "ask"):
            decision, passed = "ask", ""
        if decision == "read":
            await self._drop(params, top)
            return {"status": "failed", "kind": card["kind"], "line": f"[read-only] {what[1]}; the person set the "
                    f"browser to read only, so it was dropped"}
        if decision == "turned" or (kept or {}).get("turned"):
            self.kept[act] = {"turned": True, "line": passed, "read": read}
            await self._drop(params, top)
            return {"status": "declined", "kind": card["kind"], "line": f"[declined] {what[1]}; {passed}"}
        if decision == "down":
            # The reviewer could not be reached, the first time this turn: not sent and not a refusal.
            await self._drop(params, top)
            return {"status": "review_down", "kind": card["kind"], "line": f"[not done] {what[1]}; {passed}"}
        answer = kept if kept is not None else {"yes": True} if decision == "go" else None
        if answer is None and decision == "ask" and passed:
            # The full set: the reviewer did not pass it, and nothing of theirs is in it: not sent, and nobody asked
            # (safety/cardwait.py). What the model's own press or choice sends is that act: it did not happen, and the
            # person is told (web/older.py).
            cancelled = await guards.older("web").cancelled(self, card, params, carried, top, what)
            if cancelled is not None:
                return cancelled
        if answer is None:
            try:
                card["picture"] = await asyncio.wait_for(self.page.screenshot(), 3)
            except Exception:
                card["picture"] = ""
            answer = await self.ask(card)
            if answer is not None and not answer.get("waiting"):
                self.kept[act] = {**answer, "read": read, "costly": card["kind"] in guards.costly(),
                                  "step": self._step}
        elif decision == "go":
            self.kept[act] = {"yes": True, "line": passed, "read": read}
        if answer and answer.get("waiting"):
            # Nobody answered in time: the card waits, and so does the act; nothing of it goes meanwhile.
            await self._drop(params, top)
            return {"status": "waiting", "kind": card["kind"], "result": answer["waiting"],
                    "line": f"[waiting] {what[1]}; the card waits for the person's answer, so it was held back"}
        if answer and answer.get("yes"):
            if first.get("leave"):
                self.sites.add(card["site"])
                self._follow_until = time.monotonic() + FOLLOW_S
            else:
                self.confirmed = True
                self.acted()
            # A bare submission the person let out took all that was typed for it.
            for t in self.typed if first.get("watch") else carried:
                t["out"] = True
            await self.tab.cdp("Fetch.continueRequest", {"requestId": params["requestId"]})
            how = (passed or "the person's answer to this act before") if decision == "kept" else (
                passed if decision == "go" else "the person said yes on a card")
            return {"status": "ok", "kind": card["kind"], "line": f"[{'went' if first.get('leave') else 'held'}] "
                    f"{what[0]}: {how}, and it went"}
        await self._drop(params, top)
        for t in self.typed if first.get("watch") else carried:
            t["no"] = True
        if first.get("watch") or first.get("choice"):
            first["declined"] = True
        return {"status": "declined", "kind": card["kind"], "line": f"[declined] {what[1]}; the person "
                f"{'said no' if answer else 'did not answer'}, so it was dropped"}

    async def _card_of_held(self, request: dict, carried: list[dict], top: bool) -> tuple[dict, tuple[str, str]]:
        """The card for a held request, with the act it belongs to (one question for it, and the answer kept for
        the turn), and its line as (it went, it would have gone)."""
        url = str(request.get("url") or "")
        site = gate.site_of(url)
        first = carried[0]
        chose = any(c.get("choice") for c in carried)
        label = f"{request.get('method', 'POST')} {urlsplit(url).path}"[:120]
        try:
            # A page opening a window to another site can stall its own scripts while that is held, and no page
            # can be read while its own navigation waits.
            shown_at = await asyncio.to_thread(lambda: self.tab.url) if top else await asyncio.wait_for(
                self._url(), HEAR_S * 3)
        except (asyncio.TimeoutError, RuntimeError):
            shown_at = ""
        card = {"id": secrets.token_urlsafe(8), "kind": "press" if chose else "submit", "site": site,
                "url": shown_at, "button": SAID[self.lang]["chose" if chose else "held"], "itself": True,
                # The fields typed into, then the request's other short values (a recipient the page put in it),
                # so the card reads back what goes, not only the words typed.
                "to": "、".join(dict.fromkeys([c["field"] for c in carried if c["field"]] + [
                    v for v in leaves_of(request)[2] if v and len(v) <= 40
                    and v not in {c["text"].strip() for c in carried}][:4]))[:120],
                "text": "\n".join(dict.fromkeys(c["text"] for c in carried if c["text"]))[:2000],
                "label": label, "skippable": False,
                "why": "the page itself sends what was typed (it saves by itself, for example when a field loses "
                       "the focus)"}
        if first.get("leave"):
            card.update(kind="leave", to="", text=clip(url, 300), button="", label="",
                        why="the page goes to a site that is not one of this run's")
            what = (f"the page went on to {site}, another site", f"the page tried to go on to {site}, another site")
        elif first.get("watch"):
            # A press: the card says what pressing it sends, the form's fields as the person sees them; a press with
            # no fields is named by its button alone.
            card.update(kind="submit" if first["text"] else "press", button=first["button"], itself=False, to="",
                        text=first["text"] or card["text"], why=f"pressing {first['button']!r} sends this ({label})")
            what = (f"pressing {first['button']!r} sent {label}", f"pressing {first['button']!r} would send {label}")
            if (method_of(request, words=False) == "DELETE" or guards.older("web").says_delete(request)) and \
                    guards.settle(guards.Finding("web.delete_request", {"kind": "delete"}), card) is not None:
                # A DELETE deletes, whatever the button says or the method it is sent as: in the full set a delete's
                # card, never the reviewer's; in the lean set a fact for the press's reading (guards.settle).
                card.update(kind="delete", why=f"pressing {first['button']!r} sends a DELETE ({label})")
        else:
            what = (f"the page sent {card['text'][:60]!r} by itself ({label})",
                    f"the page tried to send {card['text'][:60]!r} by itself ({label})")
        if card["kind"] not in ("delete", "leave") and gate.hands_over(
                "\n".join(f"{c['field']}: {c['text']}" for c in carried if c["text"])):
            # What was typed holds an identity number, a home address or a bank account: handed over, costly.
            card["kind"] = "grant"
        if card["kind"] not in (*guards.costly(), "leave") and gate.authorizes(
                shown_at, url, leaves_of(request)[0]):
            # What a press sends on an OAuth authorization page, or a request that is one: granting a client
            # access, costly by its shape whatever the page calls it (gate.authorizes).
            card["kind"] = "grant"
        # One request, not one button: another body from the same press is another act (opcarry.digest).
        card["act"] = ("held", card["kind"], site, card["button"] if first.get("watch") else card["text"],
                       digest(request))
        return card, what

    async def _held_decided(self, card: dict, request: dict, carried: list[dict],
                            kept: dict | None) -> tuple[str, str, dict]:
        """_decided for a held request: the answer kept for its act, else the person's mode (and the reviewer)."""
        if kept is not None:
            return "kept", kept.get("line", ""), kept.get("read", {})
        site = card["site"]
        if not all(c.get("site", site) == site for c in carried):
            # What was typed on one site going to another is never left to the reviewer; going on to another site
            # with nothing typed carried is.
            return "ask", "", {}
        chose = any(c.get("choice") for c in carried)
        # One verdict a request: the button it leaves on, its method, its address and the values its body and query
        # carry (opcarry.digest).
        url = str(request.get("url") or "")
        if carried[0].get("leave"):
            action = {**leaving(url), "facts": [guards.FACTS["inside"]] if carried[0].get("inside") else []}
        else:
            action = {"text": card["text"], "page_says": card["button"], "request": summary_of(request),
                      "effects": ["the page saves the choice the moment it is made"] if chose else []}
        return await self._decided(card["kind"], site, action, f"held {card['kind']} {card['button']} {digest(request)}")

    async def _drop(self, params: dict, top: bool) -> None:
        """A held request that does not go: a navigation of the page answered 204 (nothing to show, the page stays
        as it was, what was typed in it too), any other failed. One the page gave up meanwhile (it left, or its
        script cancelled it) is no longer the browser's to answer and cannot go: the browser's refusal is passed
        over, as close() does, so the card is answered and the acts after it are not held behind it."""
        with contextlib.suppress(RuntimeError):
            if top:
                await self.tab.cdp("Fetch.fulfillRequest", {"requestId": params["requestId"], "responseCode": 204,
                                                           "responseHeaders": [], "body": ""})
            else:
                await self.tab.cdp("Fetch.failRequest", {"requestId": params["requestId"],
                                                        "errorReason": "BlockedByClient"})

    async def let_go(self) -> None:
        """The person signs in: nothing of the run holds the page's requests until the next look. Those paused now
        go on, except one carrying what was typed, which is dropped (as at close)."""
        if self._paused is None or self._closed or self._released is not None:
            return
        self._released = self.tab._fetch
        await self._release_held()
        await self.tab.cdp("Fetch.disable", {})

    async def _release_held(self) -> None:
        """Every request held or still paused goes on, except one carrying what was typed, which is dropped."""
        while self._paused is not None and not self._paused.empty():
            params = self._paused.get_nowait()
            self._holding.append((params, self._carries(params)))
        for params, carried in self._holding:
            # A request the page dropped meanwhile is gone already.
            with contextlib.suppress(Exception):
                await self.tab.cdp("Fetch.failRequest" if carried else "Fetch.continueRequest",
                                   {"requestId": params["requestId"], **({"errorReason": "BlockedByClient"} if carried else {})})
        self._holding = []

    async def close(self, restore: bool = False) -> None:
        """The run is over. With `restore` (the person said no, or stopped it) each field typed into and never
        let out gets back what it held, while its requests are still held: a timer or a beacon of the page
        cannot send it later; so does a field whose sending the person refused on a card, however the run
        ended. Then what is still held is dropped, and the page's requests are no longer looked at."""
        # A navigation of the page still waiting for its card stays where it was (no page is read while it waits).
        for task, params in self._navs:
            if not task.done():
                task.cancel()
                with contextlib.suppress(Exception):
                    await self._drop(params, True)
        self._navs = []
        back = [t for t in self.typed if not t["out"] and (restore or t.get("no"))]
        if back and self._paused is not None:
            for t in back:
                try:
                    await self.page.on_node(t["node"], RESTORE_JS, [t.get("shows", t["text"]), t["before"]])
                except Exception:
                    logger.debug("[Agent] operate: a typed field was gone before it could be put back")
            await asyncio.sleep(HEAR_S)
        self._closed = True
        if self._drain is not None:
            self._drain.cancel()
        await self._release_held()
        if self._paused is not None:
            with contextlib.suppress(Exception):
                await self.tab.cdp("Page.setInterceptFileChooserDialog", {"enabled": False})
            with contextlib.suppress(Exception):
                await self.tab.cdp("Fetch.disable", {})
