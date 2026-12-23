"""Signing in to sites in the app's own browser, and what Settings › Connections shows of it (web/signin.py).

A run or read that meets a sign-in has the pane wait for the person until the page is past it; a password the browser
filled is submitted by the site's own button only once allowed on the “Sign in automatically” card. Settings' list
comes from cookie names and kept evidence, nothing loaded from the site; changes come from the app window's own page."""
from __future__ import annotations

import asyncio
import base64
import os
import secrets
import threading
import time
from urllib.parse import urlsplit

from fastapi import Request

from mibo.feed import reactions
from mibo.panels.page import WINDOW_HEADER
from mibo.safety import acting
from mibo.store import settingsfile
from mibo.text import i18n
from mibo.web import browsed, gate, pagejudge, signin, sites
from mibo.window import signwatch

ERRORS: frozenset[str] = frozenset({"signin_invalid", "signin_window", "signin_none"})
# Settings' sign-in waits this long for the person before the column lets go.
SETTINGS_WAIT_S = 600.0
# A site the cookies say is signed in: its sign-in page is looked at this long after it is opened.
CHECK_S = 3.0
# While waiting, a page with this many characters and no password field is plainly past the wall (no model call),
# and the model is asked at most once in this many seconds.
PLAIN_CHARS = 2500
JUDGE_GAP_S = 3.0
# The run's line when the person skips the site; the model tells them in their own language.
SKIPPED = "[skipped] the person skipped {host}: it needs an account. Go on without it and say so in a sentence."


def col(key: str, lang: str, **values) -> str:
    """The column's words (its steps, the wait's sentence and buttons) and the chat's remark, in `lang`."""
    return i18n.t(f"signin.col.{key}", lang, **values)


def ui_lang(home) -> str:
    """The interface's language as a start reads it: the environment over the home's settings."""
    return i18n.lang({**settingsfile.values(home, keys=False), **os.environ})


class Waiting:
    """The one wait in the pane: for which wall, on which page and site, whose the column's run is when it is its
    own ("read", or the site's name from Settings or the chat), whether a wall has been seen yet, the “Sign in automatically” card
    and its answer, and where the site's sign-in button was pressed. Whether the page still asks for an account or
    a check is the model's judgment (web/pagejudge.py), asked with `ask` when the page changed."""

    def __init__(self, desktop, ask=None):
        self.desktop = desktop
        self.ask = ask
        self.state: dict | None = None

    def begin(self, pane, wall: str, lang: str, own: str = "", seen: bool = True, say: str = "") -> None:
        """The column waits: its sentence (the judgment's, else the site's name in a plain one), and where its
        “Sign in” button goes: the page's own sign-in link, else the site's sign-in as the hints know it, else its
        front page; none on a page that is a sign-in itself or for a check."""
        url = pane.address()
        host = urlsplit(url).hostname or ""
        page = signin.page(pane.cdp)
        place = signin.hint(signin.key(url))
        to = "" if wall == "verification" or page.get("password") or signin.in_flow(url) else (
            (page.get("link") or {}).get("href") or place.get("signin") or signin.home_of(url))
        kind = "check" if wall == "verification" else "account"
        self.state = {"wall": wall, "host": host, "site": signin.key(url), "lang": lang, "own": own, "seen": seen,
                      "asked": False, "once": False, "pressed": "", "card": "", "began": time.time(),
                      "judged": "", "at": 0.0}
        pane.op["wait"] = {"wall": wall, "site": host, "to": to,
                           "say": say or col("sayCheck" if kind == "check" else "sayAccount", lang, host=host),
                           **{k: col(k, lang) for k in ("go", "pass")}}
        pane.op_said(col("check" if wall == "verification" else "wait", lang, host=host))

    def _asks(self, pane, url: str, found: dict) -> str:
        """What the page asks of the person now, "readable", "account", "check" or "box": the model's judgment of
        the page as it is, none asked on a page that plainly has content or within JUDGE_GAP_S of the last."""
        state, page = self.state, signin.page(pane.cdp)
        if not page:
            return state["judged"] or "account"
        if page["chars"] >= PLAIN_CHARS and not page["password"] and not signin.in_flow(url):
            return "readable"
        if state["judged"] and time.monotonic() - state["at"] < JUDGE_GAP_S:
            return state["judged"]
        hints = {**found, "flow": signin.in_flow(url)}
        verdict = asyncio.run(pagejudge.judge(page, hints, self.ask, state["lang"])) if self.ask else \
            pagejudge.from_code(hints, url, state["lang"])
        state["judged"], state["at"] = verdict.asks, time.monotonic()
        return verdict.asks

    def poll(self, pane, within: float) -> dict:
        """Look at the page until it is past the wall or `within` seconds went: {"status": "ok"|"waiting"|
        "stopped"|"skipped"}, "ok" with "signed": False when a run's page went on without an account."""
        state, until = self.state, time.monotonic() + within
        while True:
            op = pane.op
            if state is not None and state.get("skipped"):
                return self._skipped(pane)
            if state is None or state is not self.state or op is None or not op.get("wait"):
                return {"status": "stopped"}
            if op.get("held") == "stopped":
                self.state = None
                return {"status": "stopped"}
            url, under = pane.address(), pane.opened_from()
            found = signwatch.check(pane.cdp, url)
            signwatch.observe(pane, url, found)
            # Another site's window, opened by the page that asks: that provider's sign-in, whose last page says little
            # and closes. The page under it says whether they are in.
            if signin.key(url) != state["site"] and under == state["site"]:
                state["seen"] = True
            elif self._asks(pane, url, found) in ("readable", "box"):
                # Past it. Signed in when a wall stood here first and the page does not offer to sign in now.
                signed = state["seen"] and found.get("account") != "out"
                if pane.address() != url:
                    # Another page came in front while this one was judged (that window closed, the site went on): it is next.
                    state["judged"], found = "", {}
                elif signed or not state["own"]:
                    if signed and not signin.signed_in(self.desktop, url):
                        signin.became(self.desktop, url, "page")
                    return self._past(pane, url, signed)
            else:
                state["seen"] = True
            if found.get("filled") and found.get("button"):
                self._filled(pane, url, found["button"])
            if time.monotonic() > until:
                return {"status": "waiting"}
            time.sleep(1.0)

    def _past(self, pane, url: str, signed: bool) -> dict:
        state, op = self.state, pane.op
        lang = state["lang"]
        if op["steps"] and op["steps"][-1]["state"] == "doing":
            op["steps"][-1].update(state="done", text=col("done" if signed else "skip", lang, host=state["host"]))
        op.update(wait=None, card=None)
        pane._tell_op()
        # A site already listed as signed in has no new sign-in to note, and the read that waited is made again.
        signin.forget_wall(self.desktop, url)
        if state["own"]:
            pane.op_end("done", col("read", lang) if state["own"] == "read" else col("signed", lang, name=state["own"]))
        self.state = None
        return {"status": "ok", "url": url, "signed": signed}

    def skip(self, pane) -> bool:
        """The person's “Skip” on the column: the wait ends at its next look, and the task goes on without the site."""
        if self.state is None or pane.op is None or not pane.op.get("wait"):
            return False
        self.state["skipped"] = True
        return True

    def _skipped(self, pane) -> dict:
        state, op = self.state, pane.op
        self.state = None
        if op is not None:
            if op["steps"] and op["steps"][-1]["state"] == "doing":
                op["steps"][-1].update(state="done", text=col("passed", state["lang"], host=state["host"]))
            op.update(wait=None, card=None)
            pane._tell_op()
            if state["own"]:
                pane.op_end("stopped", "")
        return {"status": "skipped", "said": SKIPPED.format(host=state["host"])}

    def _filled(self, pane, url: str, button: dict) -> None:
        """The browser filled a saved password: the site's own button is pressed when the person allows it for
        the site (asked once on the card), never more than once on a page."""
        state, op = self.state, pane.op
        allowed = signin.auto(self.desktop, url)
        if allowed == "always" or state["once"]:
            if state["pressed"] == url:
                return
            state["pressed"] = url
            pane.op_said(col("press", state["lang"], button=button.get("words") or "→"))
            for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
                pane.cdp("Input.dispatchMouseEvent", {"type": kind, "x": button["x"], "y": button["y"],
                                                      "button": "left", "buttons": 1, "clickCount": 1})
            pane.op_result("done")
            # Back to waiting: a code or a check after it is still the person's.
            pane.op_said(col("wait", state["lang"], host=state["host"]))
        elif not allowed and not state["asked"]:
            state["asked"], state["card"] = True, secrets.token_urlsafe(8)
            op["card"] = {"id": state["card"], "kind": "auto_sign_in", "site": state["host"]}
            pane._tell_op()

    def answer(self, pane, ident: str, said: str) -> bool:
        """The person's press on the “Sign in automatically” card: "once", "always" or "no" ("always" and "no" kept for the
        site, changeable in Settings)."""
        state = self.state
        if state is None or pane.op is None or state["card"] != ident:
            return False
        if said in ("always", "no"):
            def keep(entry: dict) -> None:
                entry["auto"] = "always" if said == "always" else "never"
            signin.change(self.desktop, signin.key(pane.address()), keep)
        state["once"] = said in ("once", "always")
        state["card"] = ""
        pane.op["card"] = None
        pane._tell_op()
        return True

    def end(self, pane) -> None:
        self.state = None
        if pane.op is not None:
            pane.op.update(wait=None, card=None)


def mount(app, workspace, body) -> None:
    desktop = workspace.home / "runtime" / "desktop"
    runtime = desktop.parent
    # The judgment on the person's own model, as the app's settings name it when it is asked.
    waiting = Waiting(desktop, lambda system, messages: acting.reviewer(workspace)(system, messages))

    def landed(pane, url: str, found: dict) -> None:
        """A find opened in the pane (no run there): when the model judges its page a sign-in or a check, the
        recommender hears it (reactions.walled) and the chat says so in one sentence. A page plainly with content is
        not judged."""
        ident = (pane._reading or {}).get("id")
        if not ident or pane.op is not None:
            return
        page = signin.page(pane.cdp)
        if not page or (page["chars"] >= PLAIN_CHARS and not page["password"] and not signin.in_flow(url)):
            return
        lang = ui_lang(workspace.home)
        verdict = asyncio.run(pagejudge.judge(page, {**found, "flow": signin.in_flow(url)}, waiting.ask, lang))
        item = workspace.library().get(ident)
        if verdict.asks in ("account", "check") and item is not None and reactions.walled(runtime, item):
            key = "walledCheck" if verdict.asks == "check" else "walledAccount"
            asyncio.run(workspace.remark(col(key, lang, host=urlsplit(url).hostname)))

    signwatch.heard = landed

    def window_or_none():
        window = getattr(app.state, "window", None)
        if window is None or window.pane is None:
            raise ValueError("signin_none")
        return window

    def own_window(request: Request):
        window = getattr(app.state, "window", None)
        if window is None or window.pane is None or not window.is_own_page(request.headers.get(WINDOW_HEADER, "")):
            raise ValueError("signin_window")
        return window

    def names(window) -> dict | None:
        """{site: cookie names} the profile holds; None when it could not be opened."""
        try:
            return signwatch.Profile(window.pane).names() if window is not None else None
        except RuntimeError:
            return None

    def state_of(window, site: str) -> str:
        held = names(window)
        return signin.status(signin.load(desktop).get(site), None if held is None else held.get(signin.bare(site), set()),
                             site)

    def walled(pane) -> bool:
        found = signwatch.check(pane.cdp, pane.address())
        return bool(found.get("form") or found.get("kind") in signin.WAITED)

    def bring(pane, url: str) -> bool:
        """The page at `url` up in the pane; False when none came up. A page of its site already in front stays only
        when it asks for the sign-in itself."""
        front = pane.address()
        if not pane.ready(url):
            return False
        if front in ("", url) or pane.address() != front or walled(pane):
            return True
        pane.open(url)
        return pane.ready()

    def open_waiting(window, url: str, task: str, wall: str, own: str, seen: bool) -> dict:
        """The page brought to the pane for a sign-in that no run waits on (a read, Settings, the chat): a run of
        its own in the column, waiting."""
        pane = window.pane
        if pane.op is not None:
            return {"status": "busy"}
        if not bring(pane, url):
            return {"status": "no_page"}
        lang = ui_lang(workspace.home)
        pane.operate(task)
        pane.op_said(col("open", lang, host=urlsplit(url).hostname or ""))
        pane.op_result("done")
        waiting.begin(pane, wall, lang, own=own, seen=seen)
        return waiting.poll(pane, 2.0)

    def own_sign_in(window, name: str, url: str, lang: str) -> None:
        """A sign-in asked for from Settings or the chat: the site's sign-in page in the pane, the column waiting
        until the person is in."""
        pane = window.pane
        began = open_waiting(window, url, col("task", lang, name=name), "sign_in", name, False)
        if began.get("status") != "waiting":
            return
        until = time.monotonic() + SETTINGS_WAIT_S
        while time.monotonic() < until and pane._view is not None:
            if waiting.poll(pane, signin.POLL_S).get("status") != "waiting":
                return
        if pane.op is not None and waiting.state is not None:
            waiting.end(pane)
            pane.op_end("stopped", "")

    def start_sign_in(window, name: str, home: str, url: str) -> dict:
        """Settings' “Sign in” or the chat's: a site already signed in just opens; else its sign-in waits in the pane."""
        site = signin.key(home)
        if state_of(window, site) == "in" and window.pane.op is None:
            # The cookies say signed in; the site's sign-in page says whether the site still agrees (it lets a
            # signed-in person through, or shows its form again: then the person signs in again here).
            bring(window.pane, url or home)
            time.sleep(CHECK_S)
            if not walled(window.pane):
                return {"status": "in", "site": site}
        if window.pane.op is not None:
            return {"status": "busy", "site": site}
        signin.change(desktop, site, lambda entry: entry.update(name=entry.get("name") or name,
                                                                home=entry.get("home") or home))
        threading.Thread(target=own_sign_in, args=(window, name, url or home, ui_lang(workspace.home)), name="mibo-signin",
                         daemon=True).start()
        return {"status": "waiting", "site": site}

    @app.post("/api/browser/signin")
    async def browser_signin(request: Request):
        """The service's: begin waiting in the pane for the person's sign-in, look again, or give up; bring a
        site's sign-in to the pane for the chat, and say how it stands."""
        payload = await body(request)
        op, window = payload.get("op"), window_or_none()
        pane = window.pane
        if op == "begin":
            if pane.op is None:
                return {"status": "stopped"}
            # The page is the person's while they sign in: nothing of the run holds its requests.
            run = getattr(app.state, "operating", None)
            for hands in run.places.values() if run is not None else ():
                await hands.let_go()
            lang = await asyncio.to_thread(ui_lang, workspace.home)
            await asyncio.to_thread(waiting.begin, pane, str(payload.get("wall") or "sign_in"), lang,
                                    say=str(payload.get("say") or "")[:160])
            return await asyncio.to_thread(waiting.poll, pane, 2.0)
        if op == "read":
            url, task = payload.get("url"), payload.get("task")
            if not (isinstance(url, str) and browsed.web(url) and isinstance(task, str) and task.strip()):
                raise ValueError("signin_invalid")
            # Nobody at the app: nothing comes up for them; the read says the site wants a sign-in.
            if not window.attended():
                return {"status": "away"}
            return await asyncio.to_thread(open_waiting, window, url, task.strip()[:200],
                                           str(payload.get("wall") or "sign_in"), "read", True)
        if op == "poll":
            return await asyncio.to_thread(waiting.poll, pane, signin.POLL_S)
        if op == "end":
            await asyncio.to_thread(waiting.end, pane)
            return {"status": "ok"}
        if op == "connect":
            home, url, name = payload.get("home"), payload.get("url"), payload.get("name")
            if not (isinstance(home, str) and browsed.web(home) and isinstance(url, str) and browsed.web(url)
                    and isinstance(name, str) and name.strip()):
                raise ValueError("signin_invalid")
            if not window.attended():
                return {"status": "away"}
            return await asyncio.to_thread(start_sign_in, window, name.strip()[:60], home, url)
        if op == "connected":
            site = str(payload.get("site") or "")
            if waiting.state is not None and waiting.state["site"] == site and pane.op is not None:
                return {"status": "waiting"}
            return {"status": "ok" if await asyncio.to_thread(state_of, window, site) == "in" else "stopped"}
        raise ValueError("signin_invalid")

    @app.post("/api/signins/wait")
    async def signin_wait(request: Request):
        """The person's press on the waiting column, from the app window's own page alone: "go" opens the site's
        sign-in in the pane, "skip" lets the task go on without the site."""
        window = own_window(request)
        what = (await body(request)).get("action")
        wait = (window.pane.op or {}).get("wait") or {}
        if what == "go" and browsed.web(wait.get("to") or ""):
            await asyncio.to_thread(window.pane.go, wait["to"])
            return {"ok": True}
        if what == "skip":
            return {"ok": waiting.skip(window.pane)}
        raise ValueError("signin_invalid")

    @app.post("/api/signins/card")
    async def signin_card(request: Request):
        """The person's press on the “Sign in automatically” card, from the app window's own page alone."""
        window = own_window(request)
        payload = await body(request)
        ident, said = payload.get("id"), payload.get("answer")
        if not isinstance(ident, str) or said not in ("once", "always", "no"):
            raise ValueError("signin_invalid")
        return {"ok": await asyncio.to_thread(waiting.answer, window.pane, ident, said)}

    def rows(window) -> dict:
        """The sites signed in to (or that the app cannot tell of) and those signed out with a saved password, each
        with its choices as they hold now and which of them are its own; the general switches; the well-known sites
        to sign in to; and how many other sites the profile holds cookies for."""
        lang = ui_lang(workspace.home)
        held = names(window)
        saved = signin.load(desktop)
        keys = list(saved)
        # A session the profile holds for a well-known site counts though it was signed in to some other way.
        for row in signin.hints():
            if row["site"] not in keys and held is not None and signin.has_session(held.get(row["site"], set()),
                                                                                    row["site"]):
                keys.append(row["site"])
        cards = sites.load(runtime)
        allowed = gate.Allowed(desktop).all()
        out = []
        for key in keys:
            entry, place = saved.get(key) or {}, signin.hint(key)
            state = signin.status(entry, None if held is None else held.get(signin.bare(key), set()), key)
            if state == "out" and not entry.get("saved"):
                continue
            name = entry.get("name") or signin.named(place, lang) or key
            home = entry.get("home") or place.get("home") or f"https://{key}/"
            feed = (cards.get(sites.key_of(home)) or {}).get("feed") or {}
            own = [n for n, mine in (("here", "here" in entry), ("task", "task" in entry),
                                     ("background", "on" in feed), ("auto", entry.get("auto") in signin.AUTO)) if mine]
            icon = signwatch.icon_path(desktop / "browser", key) if window is not None else None
            out.append({"site": key, "name": name, "home": home, "state": state,
                        "at": entry.get("at", 0), "used": entry.get("used", 0), "saved": bool(entry.get("saved")),
                        "auto": signin.auto(desktop, key), "here": signin.chose(desktop, key, "here"),
                        "task": signin.chose(desktop, key, "task"), "background": signin.background(desktop, home),
                        "own": own, "guarded": signin.guarded(key, entry),
                        "stopped": feed.get("stopped", ""), "fresh": bool(entry.get("fresh")),
                        "example": i18n.t("signin.exampleAsk", lang, site=name), "allowed": allowed.get(key, []),
                        "icon": ("data:image/png;base64," + base64.b64encode(icon.read_bytes()).decode())
                        if icon is not None and icon.exists() else signin.mark(place.get("id", ""))})
        listed = {signin.bare(r["site"]) for r in out}
        others = sum(1 for site in (held or {}) if site not in listed)
        # Signed-in sites first, the most recently used first.
        out.sort(key=lambda row: (row["state"] != "in", -(row["used"] or row["at"] or 0)))
        wait = waiting.state
        return {"sites": out, "general": signin.general(desktop), "others": others, "window": window is not None,
                "picks": signin.picks(lang),
                "waiting": wait["site"] if wait and wait["own"] and wait["own"] != "read" else ""}

    @app.get("/api/signins")
    async def signins_view():
        window = getattr(app.state, "window", None)
        return await asyncio.to_thread(rows, window if window is not None and window.pane is not None else None)

    @app.post("/api/signins/general")
    async def signins_general(request: Request):
        """Settings: a general switch on or off. Off needs no more than this computer; on, which widens what the
        character does on every site with no choice of its own, needs the app's own page (the character's settings
        tool passes crossing.widening first, engine/appmap.py)."""
        payload = await body(request)
        name, on = payload.get("name"), payload.get("on")
        if name not in signin.GENERAL or not isinstance(on, bool):
            raise ValueError("signin_invalid")
        window = getattr(app.state, "window", None)
        if on and window is not None and not window.is_own_page(request.headers.get(WINDOW_HEADER, "")):
            raise ValueError("signin_window")
        signin.set_general(desktop, name, on)
        return await signins_view()

    @app.post("/api/signins")
    async def signins_change(request: Request):
        """Settings: sign in to a site (a well-known one or any address), a choice of its own for one or back to
        the general switch, sign out of one, mark its first sign-in told, clear every session or every saved
        password."""
        window = own_window(request)
        payload = await body(request)
        op, site = payload.get("op"), payload.get("site")
        if op == "signin":
            place = next((row for row in signin.hints() if row["id"] == payload.get("id")), None)
            if place is not None:
                lang = await asyncio.to_thread(ui_lang, workspace.home)
                name, home, url = signin.named(place, lang), place["home"], place.get("signin") or ""
            else:
                typed = str(payload.get("url") or "").strip()
                typed = typed if "://" in typed else f"https://{typed}"
                parts = urlsplit(typed)
                if not browsed.web(typed) or not parts.hostname or ("." not in parts.hostname and parts.hostname != "localhost"):
                    raise ValueError("signin_invalid")
                found = signin.find(parts.hostname)
                entry = signin.load(desktop).get(signin.key(typed)) or {}
                name = entry.get("name") or (parts.hostname or "").removeprefix("www.")
                home = entry.get("home") or signin.home_of(typed)
                url = typed if parts.path not in ("", "/") else (entry.get("signin") or found.get("signin") or home)
            return await asyncio.to_thread(start_sign_in, window, name, home, url)
        if op == "clear" and payload.get("what") in ("sessions", "passwords"):
            what = payload["what"]
            await asyncio.to_thread(signwatch.Profile(window.pane).clear, what)
            for key in list(signin.load(desktop)):
                if what == "sessions":
                    signin.signed_out(desktop, key)
                else:
                    signin.change(desktop, key, lambda entry: entry.pop("saved", None))
            return await asyncio.to_thread(rows, window)
        listing = await asyncio.to_thread(rows, window)
        row = next((r for r in listing["sites"] if r["site"] == site), None)
        if not isinstance(site, str) or row is None:
            raise ValueError("signin_invalid")
        if op == "seen":
            signin.change(desktop, site, lambda entry: entry.update(fresh=False, told=True))
        elif op == "choose" and payload.get("name") in ("here", "task", "auto", "background") \
                and isinstance(payload.get("on"), bool):
            name, on = payload["name"], payload["on"]
            if name == "background":
                reactions.switch_feed(runtime, sites.key_of(row["home"]), on, row["home"])
            else:
                value = ("always" if on else "never") if name == "auto" else on
                signin.change(desktop, site, lambda entry: entry.update({name: value}))
        elif op == "follow" and payload.get("name") in signin.GENERAL:
            name = payload["name"]
            if name == "background":
                def follow(card: dict) -> None:
                    # A wall's stop goes with the site's own off: the general switch holds for it again.
                    for part in ("on", "stopped"):
                        card.get("feed", {}).pop(part, None)
                sites._change(runtime, sites.key_of(row["home"]), follow)
            else:
                signin.change(desktop, site, lambda entry: entry.pop(name, None))
        elif op == "signout":
            await asyncio.to_thread(signwatch.Profile(window.pane).sign_out, site)
            signin.signed_out(desktop, site)
        else:
            raise ValueError("signin_invalid")
        return await asyncio.to_thread(rows, window)
