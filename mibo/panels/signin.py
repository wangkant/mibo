"""The signin panel: sign in with OpenRouter instead of pasting a key. The page
starts an attempt, the system's browser shows OpenRouter's approval, and
OpenRouter sends the browser back to this server's callback with a code, which
the server exchanges for a key and saves the way the form's own save does. The
key and the PKCE verifier never reach the page."""
from __future__ import annotations

import asyncio
import html
import secrets
import threading
import time
import webbrowser

from fastapi import Request
from fastapi.responses import HTMLResponse

from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.text import i18n, langs

ERRORS: frozenset[str] = frozenset({"signin_provider"})
# Where OpenRouter sends the browser back; outside /api/, as a navigation carries no token.
CALLBACK_PATH = "/signin/openrouter"
# The form's own fields the save takes; the key comes only from the exchange.
FORM_FIELDS = ("baseUrl", "model", "name", "character", "avatar", "lang")
# What the save may refuse with, which the page explains in its own words.
SAVE_ERRORS = frozenset({"busy", "key_rejected", "model_limited", "model_unreachable", "model_required",
                         "invalid_character", "name_required", "invalid_url", "https_required",
                         "key_malformed"})


def open_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


class Attempt:
    def __init__(self, form: dict, lang: str):
        self.state = secrets.token_urlsafe(32)
        self.verifier = osr.new_verifier()
        self.started = time.monotonic()
        self.form = form
        self.lang = lang
        self.status = "waiting"
        self.error = ""
        self.url = ""


class SignIn:
    """One attempt at a time; a new one replaces a waiting one."""

    def __init__(self, workspace):
        self.workspace = workspace
        self._lock = threading.Lock()
        self.attempt: Attempt | None = None

    def _expire(self) -> None:
        a = self.attempt
        if a and a.status == "waiting" and time.monotonic() - a.started > osr.CODE_LIFETIME_S:
            a.status, a.error = "failed", "signin_timeout"

    def status(self) -> dict:
        with self._lock:
            self._expire()
            a = self.attempt
            if a is None:
                return {"state": "idle", "error": "", "url": ""}
            return {"state": a.status, "error": a.error, "url": a.url if a.status == "waiting" else ""}

    @staticmethod
    def _asked(payload: dict) -> tuple[dict, str]:
        """What the page asks a sign-in to save, and the page's own language."""
        given = payload.get("form") if isinstance(payload.get("form"), dict) else {}
        form = {name: str(given[name]) for name in FORM_FIELDS if isinstance(given.get(name), str)}
        # The key works at openrouter.ai only; another address falls back to its own.
        known = sw.provider_for_base(form.get("baseUrl", ""))
        if not known or known.key != "openrouter":
            form.pop("baseUrl", None)
        return form, str(payload.get("pageLang") or "en")[:8]

    def start(self, payload: dict, port: int) -> dict:
        if str(payload.get("provider") or "") != "openrouter":
            raise ValueError("signin_provider")
        form, lang = self._asked(payload)
        with self._lock:
            if self.attempt and self.attempt.status == "verifying":
                raise ValueError("busy")
            a = Attempt(form, lang)
            a.url = osr.authorize_url(a.verifier, callback=f"http://localhost:{port}{CALLBACK_PATH}", state=a.state)
            self.attempt = a
        opened = open_browser(a.url)
        return {**self.status(), "opened": opened}

    def change(self, payload: dict) -> dict:
        """The character or the language chosen while the browser waits: the attempt saves what stands then."""
        with self._lock:
            if self.attempt and self.attempt.status == "waiting":
                self.attempt.form, self.attempt.lang = self._asked(payload)
        return self.status()

    def cancel(self) -> dict:
        with self._lock:
            if self.attempt and self.attempt.status != "verifying":
                self.attempt = None
        return self.status()

    def claim(self, code: str, state: str) -> tuple[Attempt | None, str]:
        """The attempt a callback finishes, or None and the reason it finishes none."""
        with self._lock:
            self._expire()
            a = self.attempt
            if a is None or a.status != "waiting":
                return None, "signin_link_invalid"
            if not state:
                if code:
                    return None, "signin_link_invalid"
                # A refusal comes back without the state the attempt sent, and so can a
                # request from any page the person visits: the attempt keeps waiting.
                return None, "signin_denied"
            if not secrets.compare_digest(state.encode(), a.state.encode()):
                return None, "signin_link_invalid"
            if not code:
                a.status, a.error = "failed", "signin_denied"
                return a, "signin_denied"
            # Used once: a replayed link finds the attempt no longer waiting.
            a.status = "verifying"
            return a, ""

    def finish(self, a: Attempt, code: str) -> str:
        """Exchange the code and save; '' when the character is set up with the new key."""
        try:
            key = osr.exchange(code, a.verifier)
            payload = {**a.form, "provider": "openrouter", "apiKey": key}
            self.workspace.save(payload)
            error = ""
        except osr.SignInError as caught:
            error = str(caught)
        except ValueError as caught:
            error = str(caught) if str(caught) in SAVE_ERRORS else "generic"
            if error == "key_rejected":
                error = "signin_key_rejected"
        except Exception:
            error = "generic"
        with self._lock:
            a.status, a.error = ("failed", error) if error else ("done", "")
        return error


# The failures the tab names in the setup form's own words (setup_model.errors); any other is the key's check.
PAGE_ERRORS = frozenset({"signin_denied", "signin_link_invalid", "signin_timeout", "signin_code_rejected",
                         "signin_exchange_failed", "signin_unreachable"})


def page(lang: str, error: str) -> str:
    """The tab the browser shows after OpenRouter sends it back, in the page's language (one of the locales, else
    English); `<html lang>` is its BCP 47 tag."""
    code = langs.normalize(lang) or "en"

    def say(key: str) -> str:
        return html.escape(i18n.t(f"setup_model.errors.{key}" if key in PAGE_ERRORS else f"signin.page.{key}", code))

    # A link that finished nothing changed nothing in Mibo either.
    tail = f"<p>{say('close')}</p>" if error not in ("signin_link_invalid", "signin_denied") else ""
    body = f"<p>{say(error if error in PAGE_ERRORS else 'verify')}</p>{tail}" if error else f"<p>{say('ok')}</p>"
    return result_page(code, say("titleFailed" if error else "titleOk"), body, bool(error))


def result_page(code: str, title: str, body: str, failed: bool) -> str:
    """The tab a sign-in's browser lands on, OpenRouter's or a connector's; `title` and `body` are escaped HTML."""
    mark = "signin-mark signin-mark-failed" if failed else "signin-mark"
    # Tagged as the app's own pages tag it (static/welcome/i18n.js).
    tag = "zh-CN" if code == "zh" else code
    return ("<!doctype html>\n"
            f'<html lang="{tag}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{title} - Mibo</title>"
            '<link rel="stylesheet" href="/assets/tokens.css"><link rel="stylesheet" href="/assets/signin.css"></head>'
            f'<body class="signin-page"><main class="signin-result"><span class="{mark}" aria-hidden="true"></span>'
            f"<h1>{title}</h1>{body}</main></body></html>")


def admitted(request: Request) -> bool:
    """A browser navigation on this computer to the address the attempt named,
    and nothing else: a Host header alone is the caller's to choose."""
    client = request.client.host if request.client else ""
    if client not in ("127.0.0.1", "::1"):
        return False
    server = request.scope.get("server") or ("", 0)
    if request.headers.get("host", "").lower() != f"localhost:{server[1]}":
        return False
    return not any(request.headers.get(key) for key in ("x-forwarded-host", "forwarded", "x-forwarded-for"))


def mount(app, workspace, body) -> None:
    signin = SignIn(workspace)
    app.state.signin = signin

    @app.get("/api/signin")
    async def signin_status():
        return signin.status()

    @app.post("/api/signin/start")
    async def signin_start(request: Request):
        payload = await body(request)
        port = (request.scope.get("server") or ("", 0))[1]
        return await asyncio.to_thread(signin.start, payload, port)

    @app.post("/api/signin/change")
    async def signin_change(request: Request):
        return signin.change(await body(request))

    @app.post("/api/signin/cancel")
    async def signin_cancel(request: Request):
        await body(request)
        return signin.cancel()

    @app.post("/api/signin/keypage")
    async def key_page(request: Request):
        """The page where a service gives its keys, in the system's browser: a key shown there stays out of the app's
        own, which the character can read. The address is the catalog's, never the request's."""
        provider = sw.provider_named(str((await body(request)).get("provider") or ""))
        if not provider.key_url:
            raise ValueError("invalid_provider")
        return {"opened": await asyncio.to_thread(open_browser, provider.key_url)}

    @app.get(CALLBACK_PATH)
    async def signin_callback(request: Request, code: str = "", state: str = ""):
        ui = await asyncio.to_thread(lambda: i18n.lang(workspace.config()))
        if not admitted(request):
            return HTMLResponse(page(ui, "signin_link_invalid"), status_code=403)
        a, error = signin.claim(code[:1024], state[:256])
        shown = a or signin.attempt
        lang = (langs.normalize(shown.lang) if shown else "") or ui
        if a is not None and not error:
            error = await asyncio.to_thread(signin.finish, a, code)
            # Approved: the person goes on in the app, not in this tab.
            if not error and getattr(app.state, "show", None):
                threading.Thread(target=app.state.show, name="mibo-signed-in", daemon=True).start()
        return HTMLResponse(page(lang, error), status_code=200 if not error else 400)
