"""The setup form's refusals name what to fix (config/setupform.py)."""
from __future__ import annotations

from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.model import abilities
from mibo.store import settingsfile

HEADERS = {welcome.TOKEN_HEADER: TOKEN}


def test_a_service_the_app_does_not_list_is_named_as_such(client, workspace, monkeypatch):
    tried = []
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: tried.append(a) or sw.Probe("url", 200, ""))
    response = client.post("/api/config", headers=HEADERS, json={"provider": "nosuch", "apiKey": "sk-123456789"})
    assert response.status_code == 400 and response.json()["error"] == "invalid_provider"
    assert not tried and "LLM_API_KEY" not in workspace.config()


def test_the_models_named_for_the_service_left_go_with_it_and_a_backup_elsewhere_stays(client, workspace, key_accepted):
    def connect(**choice):
        assert client.post("/api/config", headers=HEADERS, json={"apiKey": "sk-standin-0123456789", **choice}).status_code == 200
        values = workspace.config()
        return {name: values.get(name, "") for name in ("LLM_DM_MODEL", "LLM_JUDGE_MODEL", "LLM_FALLBACK_MODEL", "CONTEXT_WINDOW")}
    connect(provider="deepseek")
    named = {"LLM_DM_MODEL": "deepseek-v4-pro", "LLM_JUDGE_MODEL": "deepseek-flash", "LLM_FALLBACK_MODEL": "deepseek-flash",
             "CONTEXT_WINDOW": "64000"}
    settingsfile.write(workspace.home, named)
    # Another model or key of the same service leaves them.
    assert connect(provider="deepseek", model="deepseek-v4-pro") == named
    # The new service has none of them: replies in a chat would be asked of a model it does not offer.
    assert connect(provider="openai") == dict.fromkeys(named, "")
    settingsfile.write(workspace.home, {"LLM_FALLBACK_MODEL": "claude-haiku-5-5", "LLM_JUDGE_MODEL": "claude-haiku-5-5",
                                        "LLM_FALLBACK_BASE_URL": "https://api.anthropic.com/v1", "LLM_DM_MODEL": "gpt-6-luna"})
    assert connect(provider="mistral") == {"LLM_DM_MODEL": "", "LLM_JUDGE_MODEL": "claude-haiku-5-5",
                                           "LLM_FALLBACK_MODEL": "claude-haiku-5-5", "CONTEXT_WINDOW": ""}


def test_the_chats_control_names_the_model_that_answers_there_and_choosing_one_makes_it_answer(client, workspace, monkeypatch,
                                                                                                  key_accepted):
    # The model's check, which would ask the service.
    monkeypatch.setattr(abilities, "start_check", lambda *asked: None)
    client.post("/api/config", headers=HEADERS, json={"apiKey": "sk-standin-0123456789", "provider": "deepseek"})
    settingsfile.write(workspace.home, {"LLM_DM_MODEL": "deepseek-v4-pro"})
    shown = client.get("/api/modelbar", headers=HEADERS).json()
    assert (shown["short"], shown["model"]) == ("deepseek-v4-pro", "deepseek-flash")
    # Settings changes the main model and leaves the one set for direct messages, which has its own field there.
    client.post("/api/modelbar/model", headers=HEADERS, json={"model": "deepseek-next"})
    assert workspace.config()["LLM_DM_MODEL"] == "deepseek-v4-pro"
    chosen = client.post("/api/modelbar/model", headers=HEADERS, json={"model": "deepseek-flash", "chat": True}).json()
    assert chosen["short"] == "deepseek-flash" and not workspace.config().get("LLM_DM_MODEL")
