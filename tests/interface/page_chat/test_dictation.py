"""The message box's microphone as the page reaches it (panels/speech.py): GET /api/state and GET /api/speech say where
a recording would go, POST /api/speech/prepare prepares the local model apart from any recording, POST /api/speech
answers the words heard and keeps nothing, and what it refuses is named for the page to say. The recognizers themselves
are tests/parts/speech/test_recognizers.py."""
from __future__ import annotations

import struct

import httpx
import pytest
from harness import speech as whisper
from harness.model import fail, hang
from harness.wait import until

from mibo.model import speech
from mibo.store import settingsfile


def wav(seconds: float = 0.5, rate: int = 16000) -> bytes:
    data = bytes(round(seconds * rate) * 2)
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, 1, rate, rate * 2, 2, 16,
                       b"data", len(data)) + data


@pytest.fixture(autouse=True)
def nothing_installed(monkeypatch):
    monkeypatch.setattr(speech, "installed", lambda: False)


def _sent(app, audio: bytes):
    return app.request("POST", "/api/speech", content=audio)


def test_the_state_says_where_a_recording_would_go(app):
    assert app.get("/api/state").json()["speech"] == {"recognizer": "", "seconds": speech.MAX_SECONDS, "ready": True,
                                                      "preparing": None, "failed": False}
    settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    assert app.get("/api/state").json()["speech"]["recognizer"] == speech.PROVIDER
    settingsfile.write(app.home, {"SPEECH_RECOGNIZER": "off"})
    assert app.get("/api/state").json()["speech"]["recognizer"] == ""


def test_the_words_heard_are_answered_and_nothing_is_kept(app, model):
    settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    before = {path for path in app.home.rglob("*") if path.is_file()}
    model.hears("Water the plants.")
    answer = _sent(app, wav())
    assert answer.status_code == 200 and answer.json() == {"text": "Water the plants."}
    assert [asked["audio"] for asked in model.asked("transcription")] == [wav()]
    assert [path.name for path in {p for p in app.home.rglob("*") if p.is_file()} - before
            if path.suffix in (".wav", ".webm")] == []
    assert app.get("/api/chat/history").json()["messages"] == []


@pytest.mark.parametrize("audio,error", [
    (wav(rate=8000), "speech_invalid"),
    (wav(speech.MAX_SECONDS + 1), "speech_too_long"),
])
def test_what_is_not_a_recording_it_takes_is_refused_by_name(app, model, audio, error):
    settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    answer = _sent(app, audio)
    assert answer.status_code == 400 and answer.json() == {"error": error}
    assert model.asked("transcription") == []


def test_with_no_recognizer_a_recording_is_refused_and_sent_nowhere(app, model):
    answer = _sent(app, wav())
    assert answer.status_code == 400 and answer.json() == {"error": "speech_unavailable"}
    assert model.asked("transcription") == []


def test_a_provider_that_fails_is_told_as_a_failed_transcription(app, model):
    settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    model.hears(fail(500))
    answer = _sent(app, wav())
    assert answer.status_code == 400 and answer.json() == {"error": "speech_failed"}


def test_the_local_model_is_prepared_by_its_own_request_and_a_recording_waits_for_it(app, model, monkeypatch):
    monkeypatch.setattr(speech, "installed", lambda: True)
    stand_in = whisper.installed(monkeypatch)
    stand_in.gate.clear()
    settingsfile.write(app.home, {"SPEECH_RECOGNIZER": "local"})
    assert app.get("/api/speech").json()["ready"] is False
    answer = _sent(app, wav())
    assert answer.status_code == 400 and answer.json() == {"error": "speech_unprepared"} and stand_in.fetched == []
    assert app.post("/api/speech/prepare").json()["preparing"]["step"] == "download"
    assert app.get("/api/state").json()["speech"]["preparing"]["step"] == "download"
    stand_in.gate.set()
    until(lambda: app.get("/api/speech").json()["preparing"] is None)
    assert app.get("/api/speech").json()["ready"] is True and len(stand_in.fetched) == 1
    assert _sent(app, wav()).json() == {"text": "Low tide at six."}
    assert model.asked("transcription") == []


def test_a_page_that_gives_up_cancels_the_providers_transcription(app, model):
    settingsfile.write(app.home, {"TRANSCRIPTION_MODEL": "whisper-x"})
    model.hears(hang(), "Water the plants.")
    with pytest.raises(httpx.ReadTimeout):
        app.request("POST", "/api/speech", content=wav(), timeout=1)
    # The provider's request closes with the page's, and the next recording goes at once.
    until(lambda: model.asked("transcription")[0].get("ended"))
    assert _sent(app, wav()).json() == {"text": "Water the plants."}
