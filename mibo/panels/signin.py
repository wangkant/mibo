"""The signin panel: sign in with OpenRouter, or with ChatGPT to use the plan paid for there, instead of pasting a key.
The page starts an attempt, the system's browser shows the service's approval, and the service sends the browser back
to this server's callback with a code, which the server exchanges (for a key, or for the plan's tokens) and saves the
way the form's own save does. The key, the tokens and the PKCE verifier never reach the page."""
from __future__ import annotations

import asyncio
import html
import logging
import secrets
import threading
import time
import webbrowser

from fastapi import Request
from fastapi.responses import HTMLResponse

from mibo import guards
from mibo.config import chatgpt_signin, setupform
from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.model import chatgpt, spend, usage
from mibo.model.endpoints import model_problem
from mibo.panels.page import another_user
from mibo.text import i18n, langs

logger = logging.getLogger("agent")

ERRORS: frozenset[str] = frozenset({"signin_provider", "signin_plan_empty", "signin_chatgpt_unreachable", "invalid_allowed"})
# Where each service sends the browser back; outside /api/, as a navigation carries no token. ChatGPT takes
# 127.0.0.1 alone, and lets only the port differ from the first sign-in's: its path stays as it is.
CALLBACK_PATH = "/signin/openrouter"
PLAN_CALLBACK_PATH = "/signin/chatgpt"
HOSTS = {CALLBACK_PATH: "localhost", PLAN_CALLBACK_PATH: "127.0.0.1"}
# The form's own fields the save takes; the key comes only from the exchange.
FORM_FIELDS = ("baseUrl", "model", "name", "character", "lang")
# What the save may refuse with, which the page explains in its own words.
SAVE_ERRORS = frozenset({"busy", "model_unreachable", "model_timeout", "model_down", "model_rejected", "model_required",
                         "invalid_character", "name_required", "invalid_url", "https_required", "key_malformed",
                         "signin_plan_empty", *setupform.PROBLEMS.values()})


def _refusal(refused: chatgpt.Refused) -> str:
    """The save's own error for an account or a region OpenAI does not serve."""
    return setupform.PROBLEMS[model_problem(403, str(refused))]


def open_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


class Attempt:
    def __init__(self, form: dict, lang: str, provider: str = "openrouter", callback: str = "", known: dict | None = None):
        self.provider, self.callback, self.known = provider, callback, known
        self.state = secrets.token_urlsafe(32)
        self.nonce = secrets.token_urlsafe(32)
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
            return {"state": a.status, "error": a.error, "url": a.url if a.status == "waiting" else "",
                    "provider": a.provider}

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
        provider = str(payload.get("provider") or "")
        if provider not in sw.SIGN_INS:
            raise ValueError("signin_provider")
        form, lang = self._asked(payload)
        path = PLAN_CALLBACK_PATH if provider == "chatgpt" else CALLBACK_PATH
        callback = f"http://{HOSTS[path]}:{port}{path}"
        known = self._known(payload) if provider == "chatgpt" else None
        with self._lock:
            if self.attempt and self.attempt.status == "verifying":
                raise ValueError("busy")
            a = Attempt(form, lang, provider, callback, known)
            a.url = (chatgpt_signin.authorize_url(a.verifier, callback=callback, state=a.state, nonce=a.nonce, known=known,
                                                  host=chatgpt.host_id(self.workspace.home)) if provider == "chatgpt"
                     else osr.authorize_url(a.verifier, callback=callback, state=a.state))
            self.attempt = a
        opened = open_browser(a.url)
        return {**self.status(), "opened": opened}

    def _known(self, payload: dict) -> dict | None:
        """The registration a sign-in with ChatGPT takes: the account the page names, none for another one ("new"), else
        the last one signed in with."""
        accounts = chatgpt.accounts(self.workspace.home)
        named = str(payload.get("account") or "")
        return None if named == "new" else next((one for one in accounts if not named or one["client"] == named), None)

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

    def claim(self, code: str, state: str, provider: str = "openrouter", error: str = "") -> tuple[Attempt | None, str]:
        """The attempt a callback finishes, or None and the reason it finishes none."""
        with self._lock:
            self._expire()
            a = self.attempt
            if a is None or a.status != "waiting" or a.provider != provider:
                return None, "signin_link_invalid"
            if not state:
                if code:
                    return None, "signin_link_invalid"
                # A refusal comes back without the state the attempt sent, and so can a
                # request from any page the person visits: the attempt keeps waiting.
                return None, "signin_chatgpt_denied" if provider == "chatgpt" else "signin_denied"
            if not secrets.compare_digest(state.encode(), a.state.encode()):
                return None, "signin_link_invalid"
            if not code:
                # ChatGPT says why: the person's no is `access_denied`, anything else its own failure.
                a.status, a.error = "failed", ("signin_denied" if provider == "openrouter" else "signin_chatgpt_failed"
                                               if error != "access_denied" else "signin_chatgpt_denied")
                logger.warning("[Agent] the sign-in with %s came back without a code: %.80r", provider, error)
                return a, a.error
            # Used once: a replayed link finds the attempt no longer waiting.
            a.status = "verifying"
            return a, ""

    def connect(self, form: dict) -> None:
        """The plan of the account signed in made the model service, at the model in use there, else at the first of the
        account's own list that Standard protection is offered for; one the plan does not answer with is passed over."""
        home = self.workspace.home
        try:
            names = [one["id"] for one in chatgpt.models(home)]
        except chatgpt.SignedOut:
            raise ValueError("model_signed_out") from None
        except chatgpt.Refused as refused:
            raise ValueError(_refusal(refused)) from None
        except chatgpt.Unreachable:
            raise ValueError("signin_chatgpt_unreachable") from None
        for model in sorted(names, key=lambda one: (one != form.get("model"), not guards.placed(one))):
            try:
                self.workspace.save({**form, "provider": "chatgpt", "baseUrl": chatgpt.URL, "apiKey": chatgpt.KEY, "model": model})
                return
            except ValueError as refused:
                if str(refused) != "model_not_found":
                    raise
        raise ValueError("signin_plan_empty")

    def _plan(self, a: Attempt, code: str, client: str) -> None:
        home = self.workspace.home
        before = next((one["sub"] for one in chatgpt.accounts(home) if one["sub"]), "")
        client = chatgpt_signin.issued(client, a.known)
        chatgpt.register(home, client)
        who, tokens = chatgpt_signin.exchange(home, code, a.verifier, callback=a.callback, client=client, nonce=a.nonce)
        other = a.known is not None and a.known["sub"] not in ("", who["sub"])
        if other or not chatgpt_signin.allows_plan(tokens):
            # A session of no use here is ended rather than left behind.
            chatgpt.end(client, tokens.get("refresh_token"))
            if not other:
                chatgpt.declined(home, client)
            raise osr.SignInError("signin_chatgpt_account" if other else "signin_plan_declined")
        if before != who["sub"]:
            spend.ask_about_plan(self.workspace.runtime())
        chatgpt.signed_in(home, client, who, tokens)
        self.connect(a.form)

    def finish(self, a: Attempt, code: str, client: str = "") -> str:
        """Exchange the code and save; '' when the character is set up with the new key, or with the plan."""
        try:
            if a.provider == "chatgpt":
                self._plan(a, code, client)
            else:
                key = osr.exchange(code, a.verifier)
                self.workspace.save({**a.form, "provider": "openrouter", "apiKey": key})
            error = ""
        except osr.SignInError as caught:
            error = str(caught)
        except chatgpt.Refused as caught:
            error = _refusal(caught)
        except ValueError as caught:
            error = str(caught) if str(caught) in SAVE_ERRORS | PAGE_ERRORS else "generic"
            if error == "key_rejected":
                error = "signin_key_rejected"
        except Exception as caught:
            logger.warning("[Agent] the sign-in with %s failed: %s", a.provider, type(caught).__name__)
            error = "generic"
        with self._lock:
            a.status, a.error = ("failed", error) if error else ("done", "")
        return error


# The failures the tab names in the setup form's own words (setup_model.errors), what the service refused the model for
# among them; any other is the key's check.
PAGE_ERRORS = frozenset({"signin_denied", "signin_link_invalid", "signin_timeout", "signin_code_rejected",
                         "signin_exchange_failed", "signin_unreachable", "signin_chatgpt_denied", "signin_chatgpt_code",
                         "signin_chatgpt_failed", "signin_chatgpt_clock", "signin_chatgpt_unreachable", "signin_chatgpt_account",
                         "signin_plan_declined", "signin_plan_empty", "model_rejected", "model_down", "model_timeout",
                         *setupform.PROBLEMS.values()})


def page(lang: str, error: str, provider: str = "openrouter") -> str:
    """The tab the browser shows after the service sends it back, in the page's language (one of the locales, else
    English); `<html lang>` is its BCP 47 tag."""
    code = langs.normalize(lang) or "en"

    def say(key: str) -> str:
        return html.escape(i18n.t(f"setup_model.errors.{key}" if key in PAGE_ERRORS else f"signin.page.{key}", code))

    # A link that finished nothing changed nothing in Mibo either.
    tail = f"<p>{say('close')}</p>" if error not in ("signin_link_invalid", "signin_denied", "signin_chatgpt_denied") else ""
    ok, title, verify = ("okPlan", "titlePlan", "verifyPlan") if provider == "chatgpt" else ("ok", "titleOk", "verify")
    body = f"<p>{say(error if error in PAGE_ERRORS else verify)}</p>{tail}" if error else f"<p>{say(ok)}</p>"
    return result_page(code, say("titleFailed" if error else title), body, bool(error))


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


def admitted(request: Request, name: str = "localhost") -> bool:
    """A browser navigation of this computer's user to the address the attempt named,
    and nothing else: a Host header alone is the caller's to choose."""
    client = request.client.host if request.client else ""
    if client not in ("127.0.0.1", "::1"):
        return False
    server = request.scope.get("server") or ("", 0)
    if request.headers.get("host", "").lower() != f"{name}:{server[1]}":
        return False
    if any(request.headers.get(key) for key in ("x-forwarded-host", "forwarded", "x-forwarded-for")):
        return False
    return not another_user(request)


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

    def plan_state() -> dict:
        """The ChatGPT account signed in and those signed in with before, for the page: no token, and `asked` until the
        person has said whether work they did not ask for may use the plan."""
        known, values = chatgpt.account(workspace.home), workspace.config()
        allowed = spend.plan_unasked(usage.usage_path(workspace.home, values).parent)
        return {"email": known["email"] if known else None,
                "inUse": chatgpt.serves(values.get("LLM_BASE_URL", "")) and bool(values.get("LLM_API_KEY")),
                "accounts": [{"id": one["client"], "email": one["email"]} for one in chatgpt.accounts(workspace.home)],
                "unasked": bool(allowed), "asked": allowed is not None, "usagePage": chatgpt.USAGE_PAGE}

    @app.get("/api/signin/plan")
    async def plan_view():
        return await asyncio.to_thread(plan_state)

    @app.post("/api/signin/plan/use")
    async def plan_use(request: Request):
        """The plan of the account already signed in, with no new sign-in."""
        form, _ = signin._asked(await body(request))
        await asyncio.to_thread(signin.connect, form)
        return await asyncio.to_thread(plan_state)

    @app.post("/api/signin/plan/unasked")
    async def plan_unasked(request: Request):
        allowed = (await body(request)).get("allowed")
        if not isinstance(allowed, bool):
            raise ValueError("invalid_allowed")
        runtime = usage.usage_path(workspace.home, workspace.config()).parent
        await asyncio.to_thread(spend.allow_plan, runtime, allowed)
        return await asyncio.to_thread(plan_state)

    @app.post("/api/signin/plan/out")
    async def plan_out(request: Request):
        """Signed out: the plan is no longer the model service, its session is ended at OpenAI and its tokens are gone.
        `ended` is False where OpenAI did not confirm its part."""
        await body(request)
        ended = await asyncio.to_thread(workspace.leave_plan)
        return {**await asyncio.to_thread(plan_state), "ended": ended}

    @app.get(PLAN_CALLBACK_PATH)
    async def plan_callback(request: Request, code: str = "", state: str = "", error: str = "", client_id: str = "",
                            iss: str = ""):
        # An answer that names another issuer is none of the attempt's (RFC 9207).
        own = state if iss in ("", chatgpt.ISSUER) else ""
        return await returned(request, "chatgpt", code, own, error, client_id)

    @app.get(CALLBACK_PATH)
    async def signin_callback(request: Request, code: str = "", state: str = ""):
        return await returned(request, "openrouter", code, state)

    async def returned(request: Request, provider: str, code: str, state: str, why: str = "", client: str = ""):
        ui = await asyncio.to_thread(lambda: i18n.lang(workspace.config()))
        if not admitted(request, HOSTS[request.url.path]):
            return HTMLResponse(page(ui, "signin_link_invalid"), status_code=403)
        a, error = signin.claim(code[:4096], state[:256], provider, why)
        shown = a or signin.attempt
        lang = (langs.normalize(shown.lang) if shown else "") or ui
        if a is not None and not error:
            error = await asyncio.to_thread(signin.finish, a, code, client[:512])
            # Approved: the person goes on in the app, not in this tab.
            if not error and getattr(app.state, "show", None):
                threading.Thread(target=app.state.show, name="mibo-signed-in", daemon=True).start()
        return HTMLResponse(page(lang, error, provider), status_code=200 if not error else 400)
