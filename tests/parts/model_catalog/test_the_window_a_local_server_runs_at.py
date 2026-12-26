"""The window a model server on this computer runs a model at (abilities._context, load, reread_window): Ollama gives a
model 4,096 tokens on a small graphics card whatever the model could hold and cuts what is past it off the front, unsaid.
So the model is loaded and its window read before the model is connected, and read again at each turn, since the person may
have given it another."""
from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from harness.app import TOKEN
from harness.model import say
from harness.page import measured
from harness.turn import run_turn
from harness.wait import until

from mibo.model import abilities, context, drafting
from mibo.model.endpoints import chat_completions_url
from mibo.store import settingsfile


class Server:
    """A local model server: `told` answers each GET path; a chat request loads the model at `window`, Ollama's way."""

    def __init__(self) -> None:
        self.told: dict[str, dict] = {}
        self.window = 0
        self.asked: list[str] = []
        # Set once a model asked for is read from the disk.
        self.loaded = threading.Event()
        self.loaded.set()
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _send(self, status: int, body: dict) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                server.asked.append(self.path)
                self._send(200 if self.path in server.told else 404, server.told.get(self.path, {}))

            def do_POST(self) -> None:
                self.rfile.read(int(self.headers["Content-Length"]))
                server.asked.append(self.path)
                server.loaded.wait(20)
                server.told["/api/ps"] = {"models": [{"name": "qwen3:latest", "context_length": server.window}]}
                self._send(200, {"choices": [{"message": {"content": "ok"}, "finish_reason": "length"}]})

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = chat_completions_url(f"http://127.0.0.1:{self.http.server_address[1]}/v1")
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()


@pytest.fixture
def server():
    made = Server()
    yield made
    made.http.shutdown()
    made.http.server_close()


def test_the_check_takes_the_window_the_server_gave_the_model_not_the_models_own(server):
    server.told["/api/ps"] = {"models": [{"name": "other:latest", "context_length": 8192},
                                         {"name": "qwen3:latest", "context_length": 4096}]}
    server.told["/v1/models"] = {"object": "list", "data": [{"id": "qwen3", "context_length": 40960}]}
    # Named with its tag or without, as Ollama takes both.
    assert asyncio.run(abilities._context(server.url, "", "qwen3")) == 4096
    assert asyncio.run(abilities._context(server.url, "", "qwen3:latest")) == 4096


def test_lm_studio_tells_it_of_the_instance_it_has_loaded(server):
    server.told["/api/v1/models"] = {"models": [
        {"type": "llm", "key": "qwen/qwen3-8b", "max_context_length": 40960,
         "loaded_instances": [{"id": "qwen/qwen3-8b", "config": {"context_length": 16384}}]},
        {"type": "llm", "key": "other/one", "max_context_length": 8192, "loaded_instances": []}]}
    assert asyncio.run(abilities._context(server.url, "", "qwen/qwen3-8b")) == 16384
    assert asyncio.run(abilities._served_window(server.url, "other/one")) == 0


def test_a_server_that_says_nothing_of_it_leaves_the_window_to_its_model_list(server):
    server.told["/v1/models"] = {"object": "list", "data": [{"id": "m", "max_model_len": 65536}]}
    # Another program's list under the same path.
    server.told["/api/v1/models"] = {"models": ["m"]}
    assert asyncio.run(abilities._context(server.url, "", "m")) == 65536
    # An address that is not this computer's is asked nothing of the kind.
    assert asyncio.run(abilities._served_window("https://relay.example/v1/chat/completions", "m")) is None


def _caller(server, tmp_path, **found):
    """A caller of qwen3 at the server, whose kept check holds `found`."""
    (tmp_path / abilities.FILE).write_text(json.dumps({"models": {abilities.key_of(server.url, "qwen3"): {
        "url": server.url, "model": "qwen3", **found}}}), encoding="utf-8")
    return drafting.client(server.url.removesuffix("/chat/completions"), "k", "qwen3",
                           drafting.PageTally(tmp_path / "usage.json"), tmp_path)


def test_a_window_raised_since_is_read_again_and_kept(server, tmp_path):
    caller = _caller(server, tmp_path, context=4096)
    # Ollama was restarted with a longer context: the model is loaded again by the least request there is.
    server.told["/api/ps"], server.window = {"models": []}, 65536
    assert asyncio.run(abilities.reread_window(caller, server.url, "qwen3")) is True
    assert context.known_window(caller, server.url, "qwen3") == (65536, "host")
    assert server.asked.count("/v1/chat/completions") == 1
    # A model that is loaded is only asked about.
    assert asyncio.run(abilities.reread_window(caller, server.url, "qwen3")) is True
    assert server.asked.count("/v1/chat/completions") == 1


def test_the_window_it_once_refused_at_goes_with_the_window_it_had(server, tmp_path):
    caller = _caller(server, tmp_path, context=0)
    context.overflowed(caller, server.url, "qwen3", "This model's maximum context length is 4096 tokens.")
    assert context.known_window(caller, server.url, "qwen3") == (4096, "error")
    server.told["/api/ps"] = {"models": [{"name": "qwen3:latest", "context_length": 32768}]}
    assert asyncio.run(abilities.reread_window(caller, server.url, "qwen3")) is True
    assert context.known_window(caller, server.url, "qwen3") == (32768, "host")


def test_the_start_loads_a_model_checked_before_its_window_was_asked_for_and_reads_it(server, tmp_path):
    # A check kept by a version that took the assumed window.
    models = _caller(server, tmp_path, context=0)
    assert context.known_window(models, server.url, "qwen3")[1] == "assumed"
    server.told["/api/ps"], server.window = {"models": []}, 4096

    async def nothing():
        return None
    asyncio.run(abilities.start_up(SimpleNamespace(
        enabled=True, models=models, model="qwen3", llm_judge_model="qwen3", vectors=SimpleNamespace(probe=nothing))))
    assert context.known_window(models, server.url, "qwen3") == (4096, "host")
    # Read from the disk before the start's question, which has fifteen seconds.
    asked = [path for path in server.asked if path != "/api/v1/models"]
    assert asked[:3] == ["/api/ps", "/v1/chat/completions", "/api/ps"] and asked.count("/v1/chat/completions") == 2


def test_another_program_is_asked_for_a_list_of_loaded_models_once(server):
    async def turns() -> list:
        return [await abilities._served_window(server.url, "m") for _ in range(3)]
    assert asyncio.run(turns()) == [None] * 3 and server.asked == ["/api/ps", "/api/v1/models"]
    # One that is not running, or gave no answer, is asked again.
    gone = "http://127.0.0.1:9/v1/chat/completions"
    assert asyncio.run(abilities._served_window(gone, "m")) is None and gone not in abilities._silent


def _here(server) -> str:
    return server.url.removesuffix("/chat/completions")


def test_a_window_too_small_for_the_chat_is_named_before_the_model_is_connected(server, tmp_path):
    server.told["/api/ps"], server.window = {"models": []}, 4096
    with pytest.raises(ValueError, match="model_window_small"):
        asyncio.run(abilities.load(_here(server), "ollama", "qwen3"))
    # Known from then on, with nothing measured yet, and for as long as it stays so.
    caller = drafting.client(_here(server), "k", "qwen3", drafting.PageTally(tmp_path / "usage.json"), tmp_path)
    assert context.known_window(caller, server.url, "qwen3") == (4096, "host")
    assert abilities.problem_now(tmp_path, server.url, "qwen3") == "window_small"
    server.told["/api/ps"], server.window = {"models": []}, abilities.LEAST_WINDOW
    asyncio.run(abilities.load(_here(server), "ollama", "qwen3"))
    assert context.known_window(caller, server.url, "qwen3") == (abilities.LEAST_WINDOW, "host")
    assert abilities.problem_now(tmp_path, server.url, "qwen3") == ""


def test_the_persons_own_number_is_never_above_the_window_the_server_gives(server, tmp_path):
    caller = _caller(server, tmp_path, context=0)
    assert context.known_window(caller, server.url, "qwen3", 32000) == (32000, "setting")
    server.told["/api/ps"] = {"models": [{"name": "qwen3:latest", "context_length": 8192}]}
    asyncio.run(abilities.reread_window(caller, server.url, "qwen3"))
    assert context.known_window(caller, server.url, "qwen3", 32000) == (8192, "setting")
    assert context.known_window(caller, server.url, "qwen3", 7500) == (7500, "setting")


def test_a_model_is_given_the_time_its_server_gives_a_load_and_no_more(server, monkeypatch):
    server.told["/api/ps"] = {"models": []}
    server.loaded.clear()
    monkeypatch.setattr(abilities, "LOAD_S", 0.3)
    with pytest.raises(ValueError, match="model_timeout"):
        asyncio.run(abilities.load(_here(server), "ollama", "qwen3"))
    server.loaded.set()
    # What refuses the model, or is not there at all, is the trial's to say; any other address is not asked.
    server.told.clear()
    asyncio.run(abilities.load("http://127.0.0.1:9/v1", "ollama", "qwen3"))
    asked = len(server.asked)
    asyncio.run(abilities.load("https://relay.example/v1", "k", "m"))
    assert len(server.asked) == asked


def test_connecting_waits_for_the_load_while_the_rest_of_the_page_goes_on(server, client, workspace):
    server.told["/api/ps"], server.window = {"models": []}, 32768
    server.loaded.clear()
    answer = {}

    def connect() -> None:
        answer["saved"] = client.post("/api/config", headers={"X-Mibo-Setup-Token": TOKEN}, json={
            "provider": "ollama", "baseUrl": _here(server), "model": "qwen3", "lang": "en"})
    pressed = threading.Thread(target=connect)
    pressed.start()
    until(lambda: "/v1/chat/completions" in server.asked, what="the model asked for")
    assert workspace.summary()["configured"] is False and answer == {}
    server.loaded.set()
    pressed.join(20)
    assert answer["saved"].status_code == 200 and workspace.summary()["model"] == "qwen3"
    # The load, and the one test message.
    assert server.asked.count("/v1/chat/completions") == 2


def test_a_backup_model_on_this_computer_is_loaded_before_it_is_kept(server, client, workspace):
    settingsfile.write(workspace.home, {"LLM_API_KEY": "k", "LLM_BASE_URL": "https://api.deepseek.com", "LLM_MODEL": "m"})

    def keep(**values):
        return client.post("/api/tuning", headers={"X-Mibo-Setup-Token": TOKEN}, json={"values": values})
    named = {"LLM_FALLBACK_MODEL": "qwen3", "LLM_FALLBACK_BASE_URL": _here(server), "LLM_FALLBACK_API_KEY": "ollama"}
    server.told["/api/ps"], server.window = {"models": []}, 4096
    refused = keep(**named)
    assert (refused.status_code, refused.json()["error"]) == (400, "model_window_small")
    server.told["/api/ps"], server.window = {"models": []}, 32768
    assert keep(**named).json()["changed"] is True and server.asked.count("/v1/chat/completions") == 3
    # Another setting saved later has nothing loaded.
    asked = len(server.asked)
    assert keep(CONTEXT_WINDOW="64000").status_code == 200 and len(server.asked) == asked


def test_the_first_message_is_never_sent_into_a_window_that_cannot_hold_it(app, monkeypatch):
    """Nothing is measured yet: the window is read before anything is sent."""
    async def served(url: str, model: str) -> int:
        return 4096
    monkeypatch.setattr(abilities, "_served_window", served)
    done = run_turn(app, "Find the largest files in Downloads")
    assert done.status == 400 and done.asked() == []
    assert app.get("/api/state").json()["modelProblem"] == "window_small"


def test_a_turn_whose_model_has_to_load_says_thinking_meanwhile(app, monkeypatch):
    measured(app, context=32768)
    given, shown = [0, 32768], []

    async def served(url: str, model: str) -> int:
        return given.pop(0)

    async def load(url: str, key: str, model: str) -> bool:
        shown.append((await asyncio.to_thread(app.get, "/api/chat/doing")).json()["doing"]["tool"])
        return True
    monkeypatch.setattr(abilities, "_served_window", served)
    monkeypatch.setattr(abilities, "_load", load)
    assert run_turn(app, "Hello", say("Hi.")).reply == "Hi." and shown == ["write"]


def test_a_chat_refused_for_a_small_window_goes_on_once_the_server_gives_more(app, monkeypatch):
    measured(app, context=4096)
    given = [0, 4096, 65536]

    async def served(url: str, model: str) -> int:
        return given.pop(0)
    monkeypatch.setattr(abilities, "_served_window", served)
    # Not loaded, then loaded by the least request and as small as before.
    refused = run_turn(app, "Hello")
    assert refused.status == 400
    (said,) = [m for m in app.get("/api/chat/history").json()["messages"] if m["role"] == "user"]
    assert said["failed"] == "model_window_small"
    done = run_turn(app, "Hello again", say("Hi."))
    assert done.reply == "Hi." and given == []
