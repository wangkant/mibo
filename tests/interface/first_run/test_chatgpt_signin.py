"""Signing in with ChatGPT, against a stand-in for auth.openai.com that keeps the flow OpenAI describes for open-source apps
(harness/plan.OpenAI): the registration at the first sign-in, each way it ends, the token renewed, the account changed, and
the sign-out. No answer to the page carries a token."""
from __future__ import annotations

import html
import json
import shutil
import threading
import time
from pathlib import Path

import jwt
import keyring
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from harness import plan
from harness.app import TOKEN
from keyring.errors import NoKeyringError, PasswordSetError

from mibo.app import welcome
from mibo.config import openrouter_signin as osr
from mibo.config import setup_wizard as sw
from mibo.model import chatgpt, spend
from mibo.panels import desk, signin
from mibo.store import secretstore, settingsfile
from mibo.text import i18n

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
PORT = 18912


@pytest.fixture(scope="module")
def stand_in():
    server = plan.OpenAI()
    yield server
    server.close()


@pytest.fixture
def auth(stand_in, monkeypatch):
    stand_in.reset()
    plan.point(monkeypatch, stand_in, stand_in.base + "/v1")
    return stand_in


class Page:
    def __init__(self, workspace, client, auth, opened, probed, answers) -> None:
        self.workspace, self.home, self.client, self.auth = workspace, workspace.home, client, auth
        self.opened, self.probed, self.answers = opened, probed, answers

    def get(self, path: str = "/api/signin") -> dict:
        return self.client.get(path, headers=HEADERS).json()

    def post(self, path: str, payload: dict | None = None) -> dict:
        answer = self.client.post(path, headers=HEADERS, json=payload or {})
        assert "access-" not in answer.text and "refresh-" not in answer.text
        return answer.json()

    def start(self, **more) -> str:
        """The approval page's address, as the system's browser was given it."""
        told = self.post("/api/signin/start", {"provider": "chatgpt", "pageLang": "en", "form": {
            "name": "Mira", "character": "mibo", "lang": "en"}, **more})
        assert told["state"] == "waiting" and told["opened"] and self.opened[-1] == told["url"]
        return told["url"]

    def back(self, query: dict):
        """What the browser brings to the callback."""
        return self.client.get(signin.PLAN_CALLBACK_PATH, params=query, headers={"host": f"127.0.0.1:{PORT}"})

    def sign_in(self, **more):
        return self.back(self.auth.approve(self.start(**more)))

    def settings(self) -> dict:
        return settingsfile.values(self.home)

    def tokens(self) -> dict:
        return chatgpt._read(self.home)["tokens"]


@pytest.fixture
def page(workspace, monkeypatch, auth):
    opened: list[str] = []
    monkeypatch.setattr(signin, "open_browser", lambda url: opened.append(url) or True)
    probed: list = []
    answers: list = []
    monkeypatch.setattr(sw, "probe_key", lambda base, key, model, timeout=30: probed.append((base, key, model)) or (
        answers.pop() if answers else sw.Probe(base, 200)))
    app = welcome.create_app(workspace.home, TOKEN, workspace=workspace)
    client = TestClient(app, base_url=f"http://127.0.0.1:{PORT}", client=("127.0.0.1", 50000))
    return Page(workspace, client, auth, opened, probed, answers)


def failed(page) -> str:
    told = page.get()
    assert told["state"] == "failed" and "LLM_API_KEY" not in page.settings() and chatgpt.account(page.home) is None
    return told["error"]


def test_the_first_sign_in_registers_the_app_and_makes_the_plan_the_model_service(page):
    done = page.sign_in()
    assert done.status_code == 200 and "Signed in with ChatGPT" in done.text
    (asked,) = page.auth.asked
    # siwc/token-sharing-open-source/sign-in, "Start authorization".
    assert {name: asked[name] for name in ("client_id", "agent_name_hint", "response_type", "scope", "resource",
                                           "redirect_uri", "code_challenge_method")} == {
        "client_id": "dynamic_agent_client", "agent_name_hint": "Mibo", "response_type": "code",
        "scope": "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct", "resource": chatgpt.API,
        "redirect_uri": f"http://127.0.0.1:{PORT}/signin/chatgpt", "code_challenge_method": "S256"}
    assert asked["ext_agent_host_id"].startswith("urn:uuid:") and "id_token_hint" not in asked
    traded = page.auth.seen[0][1]
    # The issued id trades the code, never the one a registration starts with.
    assert traded["client_id"] == "oaiapp_1" and traded["resource"] == chatgpt.API and "client_secret" not in traded
    kept = page.settings()
    assert (kept["LLM_BASE_URL"], kept["LLM_API_KEY"], kept["PERSONA_NAME"]) == (chatgpt.URL, chatgpt.KEY, "Mira")
    # The first of the account's own models that Standard protection is offered for, else the first.
    assert kept["LLM_MODEL"] in ("scripted", "gpt-6.2-sol") and page.probed == [(chatgpt.URL, chatgpt.KEY, kept["LLM_MODEL"])]
    assert page.get()["state"] == "done"
    state = page.get("/api/state")
    assert state["configured"] and state["provider"] == "chatgpt"
    told = page.get("/api/signin/plan")
    assert (told["email"], told["inUse"], told["asked"]) == ("ada@example.com", True, False)
    # Only what is needed to tell the account: its mail address, not the name that came with it.
    assert "Ada" not in json.dumps(told) and "Ada" not in secretstore.get(page.home, chatgpt.ENTRY)


def test_a_model_supported_for_standard_protection_is_taken_before_another(page, monkeypatch):
    monkeypatch.setattr(signin.guards, "placed", lambda name: name == "gpt-6.2-sol")
    page.sign_in()
    assert page.settings()["LLM_MODEL"] == "gpt-6.2-sol"


def test_a_second_sign_in_takes_the_same_registration_and_the_same_host(page):
    page.sign_in()
    page.post("/api/signin/plan/out")
    page.sign_in()
    first, second = page.auth.asked
    assert second["client_id"] == "oaiapp_1" and "agent_name_hint" not in second
    assert second["login_hint"] == "ada@example.com" and second["ext_agent_host_id"] == first["ext_agent_host_id"]
    assert len({one["state"] for one in page.auth.asked}) == len({one["nonce"] for one in page.auth.asked}) == 2
    assert page.get("/api/signin/plan")["email"] == "ada@example.com"


def test_another_account_is_registered_beside_the_first_whose_session_ends(page):
    page.sign_in()
    first = page.auth.seen[0][1]
    page.auth.email, page.auth.sub = "bo@example.com", "user-bo"
    page.sign_in(account="new")
    assert page.auth.asked[-1]["client_id"] == "dynamic_agent_client"
    told = page.get("/api/signin/plan")
    assert told["email"] == "bo@example.com" and [one["email"] for one in told["accounts"]] == ["bo@example.com", "ada@example.com"]
    ended = [form for name, form in page.auth.seen if name == "revoke"]
    assert [form["client_id"] for form in ended] == [first["client_id"]]
    # The first again, by its own registration.
    page.auth.email, page.auth.sub = "ada@example.com", "user-ada"
    page.sign_in(account=first["client_id"])
    assert page.auth.asked[-1]["client_id"] == first["client_id"]
    assert page.get("/api/signin/plan")["email"] == "ada@example.com"


@pytest.mark.parametrize("error, code", [("access_denied", "signin_chatgpt_denied"), ("server_error", "signin_chatgpt_failed")])
def test_a_no_on_the_page_and_a_failure_of_the_page_are_told_apart(page, error, code):
    asked = page.auth.approve(page.start())
    assert page.back({"state": asked["state"], "error": error}).status_code == 400
    assert failed(page) == code and page.auth.seen == []


def test_a_callback_that_is_not_the_attempts_leaves_it_waiting(page):
    good = page.auth.approve(page.start())
    for changed in ({"state": "other"}, {"state": ""}, {"iss": "https://evil.example"}):
        assert page.back({**good, **changed}).status_code == 400
    # Another name for this computer, OpenRouter's callback, and a page seen through a proxy.
    path = signin.PLAN_CALLBACK_PATH
    assert page.client.get(path, params=good, headers={"host": f"localhost:{PORT}"}).status_code == 403
    assert page.client.get(signin.CALLBACK_PATH, params=good, headers={"host": f"localhost:{PORT}"}).status_code == 400
    assert page.client.get(path, params=good, headers={"host": f"127.0.0.1:{PORT}", "forwarded": "x"}).status_code == 403
    assert page.get()["state"] == "waiting" and page.auth.seen == []
    assert page.back(good).status_code == 200
    # Its code and state hold once.
    assert page.back(good).status_code == 400


def test_the_plan_not_allowed_leaves_no_token_and_is_asked_for_again(page):
    page.auth.scopes = "openid profile email"
    page.sign_in()
    assert failed(page) == "signin_plan_declined"
    # What it did bring back is ended there.
    assert page.auth.seen[-1][0] == "revoke" and page.auth.refresh == {}
    page.auth.scopes = None
    page.sign_in()
    # With the registration it made, and the question shown again.
    assert page.auth.asked[-1]["client_id"] == "oaiapp_1" and page.auth.asked[-1]["prompt"] == "consent"
    assert page.get()["state"] == "done"


@pytest.mark.parametrize("claims", [
    {"nonce": "other"}, {"aud": "oaiapp_other"}, {"iss": "https://evil.example"},
    {"aud": ["oaiapp_1", "oaiapp_other"]}, {"azp": "oaiapp_other"}])
def test_an_identity_that_does_not_verify_signs_nobody_in(page, claims):
    page.auth.claims = claims
    page.sign_in()
    assert failed(page) == "signin_chatgpt_failed"
    # The session that came with it is ended rather than left behind.
    assert page.auth.refresh == {}


@pytest.mark.parametrize("algorithm", ["none", "HS256"])
def test_an_identity_that_chooses_its_own_way_to_be_verified_signs_nobody_in(page, monkeypatch, algorithm):
    def forged(client, nonce):
        now = int(time.time())
        return jwt.encode({"iss": page.auth.base, "aud": client, "sub": "user-eve", "nonce": nonce, "iat": now, "exp": now + 60},
                          "" if algorithm == "none" else "k" * 32, algorithm=algorithm, headers={"kid": "k1"})
    monkeypatch.setattr(page.auth, "identity", forged)
    page.sign_in()
    assert failed(page) == "signin_chatgpt_failed"


@pytest.mark.parametrize("hours", [-9, 9])
def test_a_clock_that_is_hours_off_is_named_as_what_to_mend(page, hours):
    now = int(time.time()) - hours * 3600
    page.auth.claims = {"iat": now, "exp": now + 3600}
    page.sign_in()
    assert failed(page) == "signin_chatgpt_clock" and page.auth.refresh == {}


def test_a_code_is_not_spent_where_the_identity_could_not_be_checked(page):
    page.auth.instead["jwks.json"] = (503, {})
    page.sign_in()
    assert failed(page) == "signin_chatgpt_failed" and page.auth.seen == []


def test_a_clock_a_minute_behind_does_not_stop_a_sign_in(page):
    page.auth.claims = {"iat": int(time.time()) + 60}
    page.sign_in()
    assert page.get()["state"] == "done"


def test_an_identity_signed_by_another_key_signs_nobody_in(page):
    page.auth.signing = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    page.sign_in()
    assert failed(page) == "signin_chatgpt_failed"


def test_a_saved_registration_that_comes_back_as_another_account_is_refused(page):
    page.sign_in()
    page.post("/api/signin/plan/out")
    page.auth.email, page.auth.sub = "bo@example.com", "user-bo"
    page.sign_in()
    assert failed(page) == "signin_chatgpt_account" and page.auth.refresh == {}


@pytest.mark.parametrize("instead, code", [
    ((400, {"error": "invalid_grant"}), "signin_chatgpt_code"), ((500, {}), "signin_chatgpt_failed"),
    ((200, {"access_token": "access-x"}), "signin_chatgpt_failed")])
def test_a_code_that_cannot_be_traded_is_asked_for_again_with_the_same_registration(page, instead, code):
    page.auth.instead["token"] = instead
    page.sign_in()
    assert failed(page) == code
    page.auth.instead.clear()
    page.sign_in()
    assert page.auth.asked[-1]["client_id"] == "oaiapp_1" and page.get()["state"] == "done"


def test_a_registration_openai_no_longer_knows_is_made_anew(page):
    page.sign_in()
    page.auth.instead["token"] = (401, {"error": "invalid_client"})
    page.sign_in()
    assert page.get()["error"] == "signin_chatgpt_failed" and page.get("/api/signin/plan")["accounts"] == []
    page.auth.instead.clear()
    page.sign_in()
    assert [one["client_id"] for one in page.auth.asked] == ["dynamic_agent_client", "oaiapp_1", "dynamic_agent_client"]
    # Told at a renewal, the same.
    nearly_over(page)
    page.auth.instead["token"] = (401, {"error": "invalid_client"})
    with pytest.raises(chatgpt.SignedOut):
        chatgpt.token(page.home)
    told = page.get("/api/signin/plan")
    assert told["email"] is None and told["inUse"] and told["accounts"] == []


def test_openai_out_of_reach(page, monkeypatch):
    good = page.auth.approve(page.start())
    monkeypatch.setattr(chatgpt, "TOKEN_URL", "http://127.0.0.1:1/token")
    page.back(good)
    assert failed(page) == "signin_chatgpt_unreachable"


REGION = {"error": {"code": "unsupported_country_region_territory", "message": "Country, region, or territory not supported"}}


@pytest.mark.parametrize("body, code", [(REGION, "model_region"), ({"detail": "Forbidden"}, "model_plan_off")], ids=["region", "policy"])
@pytest.mark.parametrize("at", ["openid-configuration", "token", "models"])
def test_a_region_or_an_account_openai_does_not_serve_is_named_wherever_it_says_so(page, at, body, code):
    # "403: a policy or permission check, such as the permitted serving region" (errors-and-recovery).
    page.auth.instead[at] = (403, body)
    assert i18n.t(f"setup_model.errors.{code}", "en") in html.unescape(page.sign_in().text)
    assert page.get()["error"] == code and "LLM_API_KEY" not in page.settings()
    # With the list of models alone refused the person is signed in, and the plan is one press away.
    assert (page.get("/api/signin/plan")["email"] is not None) is (at == "models")
    page.auth.instead.clear()
    page.sign_in()
    assert page.get()["state"] == "done"


def test_a_no_that_comes_back_alone_is_told_as_chatgpts(page):
    page.start()
    assert i18n.t("setup_model.errors.signin_chatgpt_denied", "en") in html.unescape(page.back({"error": "access_denied"}).text)
    assert page.get()["state"] == "waiting"


def test_a_browser_closed_or_given_up_on(page, monkeypatch):
    good = page.auth.approve(page.start())
    assert page.post("/api/signin/cancel")["state"] == "idle"
    assert page.back(good).status_code == 400
    good = page.auth.approve(page.start())
    monkeypatch.setattr(osr, "CODE_LIFETIME_S", -1)
    assert page.get()["error"] == "signin_timeout" and page.back(good).status_code == 400
    assert page.auth.seen == []


@pytest.mark.parametrize("detail, code", [
    ("subscription_sharing_usage_limit_exceeded", "model_plan_limit"),
    ("subscription_sharing_user_not_eligible", "model_plan_off")])
def test_a_plan_that_answers_with_its_limit_stays_signed_in_and_is_taken_later(page, detail, code):
    page.answers.append(sw.Probe(chatgpt.URL, 429 if "limit" in detail else 403, detail))
    page.sign_in()
    assert page.get()["error"] == code
    assert page.get("/api/signin/plan")["email"] == "ada@example.com" and "LLM_API_KEY" not in page.settings()
    assert page.post("/api/signin/plan/use", {"form": {"name": "Mira", "lang": "en"}})["inUse"] is True
    # No second trip to the browser.
    assert len(page.auth.asked) == 1


@pytest.mark.parametrize("status, detail, code", [
    (400, '{"detail": "Unsupported request"}', "model_rejected"), (503, '{"detail": "Direct routing is unavailable"}', "model_down"),
    (500, "server_error", "model_down"), (0, "ConnectTimeout", "signin_chatgpt_unreachable")])
def test_a_plan_whose_test_fails_for_no_known_reason_is_not_called_a_wrong_address(page, status, detail, code):
    page.answers.append(sw.Probe(chatgpt.URL, status, detail))
    assert i18n.t(f"setup_model.errors.{code}", "en") in html.unescape(page.sign_in().text) and page.get()["error"] == code
    # The same where the plan is taken without the browser, and where one in use is tested.
    page.answers.append(sw.Probe(chatgpt.URL, status, detail))
    assert page.post("/api/signin/plan/use", {"form": {"name": "Mira", "lang": "en"}})["error"] == code
    assert page.post("/api/signin/plan/use", {"form": {"name": "Mira", "lang": "en"}})["inUse"] is True
    page.answers.append(sw.Probe(chatgpt.URL, status, detail))
    assert page.post("/api/look/check")["error"] == code


def test_an_account_with_no_model_is_said_to_have_none(page):
    page.auth.models = []
    page.sign_in()
    assert page.get()["error"] == "signin_plan_empty"


@pytest.mark.parametrize("told", [{"supported_in_api": False}, {"supported_reasoning_levels": ["low", "high"]},
                                  {"supported_reasoning_levels": None, "context_window": "272k", "input_modalities": "text"}])
def test_a_field_no_page_describes_ends_no_sign_in(page, told):
    page.auth.models = [{"slug": "one", "display_name": "One", "visibility": "list", **told}]
    page.sign_in()
    assert page.get()["state"] == "done" and page.settings()["LLM_MODEL"] == "one"
    assert chatgpt.models(page.home) == [{"id": "one", "name": "One"}]


def test_a_model_the_plan_does_not_answer_with_is_passed_over_for_the_next(page):
    gone = sw.Probe(chatgpt.URL, 404, "model_not_found")
    page.answers.append(gone)
    page.sign_in()
    assert page.get()["state"] == "done" and len({model for *_, model in page.probed}) == 2
    page.post("/api/signin/plan/out")
    page.answers += [gone] * 2
    page.sign_in()
    assert page.get()["error"] == "signin_plan_empty"


def test_a_token_is_renewed_before_its_end_once_however_many_ask(page):
    page.auth.lifetime = 400
    page.sign_in()
    before = page.tokens()
    chatgpt._write(page.home, {**chatgpt._read(page.home), "tokens": {**before, "until": time.time() + 60}})
    page.auth.lifetime, page.auth.seen = 3600, []
    found: list = []
    asking = [threading.Thread(target=lambda: found.append(chatgpt.token(page.home))) for _ in range(4)]
    for one in asking:
        one.start()
    for one in asking:
        one.join()
    after = page.tokens()
    assert set(found) == {after["access"]} and after["refresh"] != before["refresh"]
    assert page.auth.seen == [("token", {"grant_type": "refresh_token", "client_id": "oaiapp_1", "resource": chatgpt.API,
                                         "refresh_token": before["refresh"]})]


def nearly_over(page, left: float = 60) -> dict:
    page.sign_in()
    held = {**page.tokens(), "until": time.time() + left}
    chatgpt._write(page.home, {**chatgpt._read(page.home), "tokens": held})
    return held


def test_a_token_that_cannot_be_renewed_now_holds_to_its_end(page):
    held = nearly_over(page)
    page.auth.instead["token"] = (503, {"error": "temporarily_unavailable"})
    assert chatgpt.token(page.home) == held["access"]
    # And is kept for the next try once it is past, as nothing said the session is over.
    chatgpt._write(page.home, {**chatgpt._read(page.home), "tokens": {**held, "until": time.time() - 1}})
    with pytest.raises(chatgpt.Unreachable):
        chatgpt.token(page.home)
    assert page.tokens()["refresh"] == held["refresh"]


@pytest.mark.parametrize("code", sorted(chatgpt.UNUSABLE))
def test_a_session_ended_elsewhere_is_signed_out_here_and_keeps_its_registration(page, code):
    nearly_over(page)
    page.auth.instead["token"] = (400, {"error": code})
    with pytest.raises(chatgpt.SignedOut):
        chatgpt.token(page.home)
    told = page.get("/api/signin/plan")
    assert told["email"] is None and told["inUse"] and told["accounts"][0]["email"] == "ada@example.com"


@pytest.mark.parametrize("status, body, error, code", [
    (401, {"error": "access_denied"}, chatgpt.SignedOut, "access_denied"),
    (400, {"error": {"code": "app_disconnected"}}, chatgpt.SignedOut, "app_disconnected"),
    (403, REGION, chatgpt.Refused, chatgpt.REGION), (403, {"detail": "Forbidden"}, chatgpt.Refused, chatgpt.NOT_ALLOWED)])
def test_a_renewal_refused_in_other_words_asks_for_a_sign_in_or_names_the_region_and_deletes_nothing(page, status, body, error, code):
    held = nearly_over(page)
    page.auth.instead["token"] = (status, body)
    assert chatgpt.token(page.home) == held["access"]
    chatgpt._write(page.home, {**chatgpt._read(page.home), "tokens": {**held, "until": time.time() - 1}})
    with pytest.raises(error, match=code):
        chatgpt.token(page.home)
    page.auth.instead.clear()
    assert chatgpt.token(page.home) != held["access"]


def test_a_store_that_takes_nothing_for_a_while_does_not_end_the_session(page, monkeypatch):
    held, keeps = nearly_over(page), keyring.set_password

    def locked(*_args):
        raise PasswordSetError("locked")
    monkeypatch.setattr(keyring, "set_password", locked)
    renewed = chatgpt.token(page.home)
    assert renewed != held["access"] and chatgpt.token(page.home) == renewed
    monkeypatch.setattr(keyring, "set_password", keeps)
    # The next renewal is stored again, for the next start.
    assert chatgpt.token(page.home, renewed) not in (renewed, held["access"])
    secretstore.forget()
    assert chatgpt._unkept == {} and page.tokens()["refresh"] in page.auth.refresh


def test_signing_out_ends_the_session_and_deletes_the_tokens(page):
    page.sign_in()
    held = page.tokens()
    told = page.post("/api/signin/plan/out")
    assert told["ended"] is True and told["email"] is None and told["inUse"] is False
    assert page.auth.seen[-1] == ("revoke", {"token": held["refresh"], "token_type_hint": "refresh_token",
                                             "client_id": "oaiapp_1"})
    assert page.tokens() is None and page.get("/api/state")["configured"] is False
    assert not {"LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"} & set(page.settings())


def test_a_sign_out_openai_did_not_hear_is_said_and_the_tokens_are_gone_all_the_same(page):
    page.sign_in()
    page.auth.instead["revoke"] = (503, {})
    told = page.post("/api/signin/plan/out")
    assert told["ended"] is False and page.tokens() is None
    assert [name for name, _ in page.auth.seen].count("revoke") == chatgpt.REVOKE_TRIES


def test_another_service_chosen_keeps_the_sign_in_and_signing_out_leaves_that_service(page):
    page.sign_in()
    page.post("/api/config", {"provider": "deepseek", "apiKey": "sk-other", "name": "Mira", "character": "mibo", "lang": "en"})
    told = page.get("/api/signin/plan")
    assert told["email"] == "ada@example.com" and told["inUse"] is False
    page.post("/api/signin/plan/out")
    assert page.settings()["LLM_API_KEY"] == "sk-other"


def test_whether_work_nobody_asked_for_may_use_the_plan_is_the_persons_word(page):
    page.sign_in()
    runtime = page.workspace.runtime()
    assert spend.plan_unasked(runtime) is None
    assert page.client.post("/api/signin/plan/unasked", headers=HEADERS, json={"allowed": "yes"}).status_code == 400
    assert page.post("/api/signin/plan/unasked", {"allowed": False})["asked"] is True and spend.plan_unasked(runtime) is False
    assert page.post("/api/signin/plan/unasked", {"allowed": True})["unasked"] is True


def test_another_persons_account_is_asked_about_anew(page):
    page.sign_in()
    page.post("/api/signin/plan/unasked", {"allowed": True})
    page.post("/api/signin/plan/out")
    page.sign_in()
    assert page.get("/api/signin/plan")["unasked"] is True
    page.auth.email, page.auth.sub = "bo@example.com", "user-bo"
    page.sign_in(account="new")
    told = page.get("/api/signin/plan")
    assert (told["email"], told["unasked"], told["asked"]) == ("bo@example.com", False, False)
    assert page.get("/api/modelbar")["plan"] == {"asked": False}


def test_the_accounts_own_list_is_the_list_of_models(page):
    page.sign_in()
    told = page.get("/api/modelbar/models")
    assert {told["current"], *told["models"]} == {"scripted", "gpt-6.2-sol"} and told["listed"]
    assert told["facts"]["scripted"]["name"] == "Scripted" and told["facts"]["gpt-6.2-sol"]["name"] == "GPT-6.2 Sol"
    assert "price" not in told["facts"]["gpt-6.2-sol"]
    # Another account's is read anew.
    page.auth.models = [{"slug": "other", "display_name": "Other", "visibility": "list"}]
    page.sign_in(account="new")
    assert page.get("/api/modelbar/models")["current"] == "other"
    assert page.get("/api/modelbar/models")["models"] == []


@pytest.mark.parametrize("store", [True, False], ids=["credential store", "a file of the home"])
def test_a_reset_ends_the_session_and_leaves_nothing_of_the_plan(page, monkeypatch, store):
    if not store:
        def none(*_args):
            raise NoKeyringError
        for name in ("get_password", "set_password", "delete_password"):
            monkeypatch.setattr(keyring, name, none)
    page.sign_in()
    desk._reset(page.home)
    assert page.auth.seen[-1][0] == "revoke" and secretstore.get(page.home, chatgpt.ENTRY) == ""


def test_a_reset_of_a_home_that_never_had_the_plan_asks_openai_nothing_and_stores_nothing(page, monkeypatch):
    kept: list = []
    monkeypatch.setattr(keyring, "set_password", lambda *given: kept.append(given))
    desk._reset(page.home)
    assert kept == page.auth.seen == []


def test_the_sign_in_goes_with_a_moved_home_and_not_with_a_copy(tmp_path):
    def start(home) -> str:
        secretstore.forget()
        secretstore.follow(home, desk.key_names(home), alone=[chatgpt.ENTRY])
        return secretstore.get(home, chatgpt.ENTRY)
    first = tmp_path / "first"
    settingsfile.write(first, {"LLM_API_KEY": chatgpt.KEY})
    (first / "persona.txt").write_text("calm", encoding="utf-8")
    start(first)
    secretstore.put(first, chatgpt.ENTRY, '{"tokens": 1}')
    # Two homes with one refresh token would end the session for both.
    assert start(Path(shutil.copytree(first, tmp_path / "copy"))) == "" and start(first)
    moved = Path(shutil.move(first, tmp_path / "moved"))
    assert start(moved) == '{"tokens": 1}'
    assert keyring.get_password(secretstore.service(first), chatgpt.ENTRY) is None


def test_a_backup_with_keys_holds_no_token(page):
    page.sign_in()
    assert chatgpt.ENTRY not in desk.key_names(page.home)
