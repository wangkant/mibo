"""Speech to text for the message box's microphone (model/speech.py): a recording is the canonical 16 kHz mono PCM16 WAV
within the limit data/speech.json states; it goes to the recognizer asked for, else the first that records without
preparation (this computer's own once its model is downloaded, then the connected provider with the transcription model
its host is known for), else this computer's own to be prepared, and to no other; with none it is refused and sent
nowhere. The local model is downloaded and loaded only when asked for, once, and a reading cancelled lets the next begin
at once. faster-whisper is a stand-in (harness/speech.py). The page's side is
tests/interface/scripts/test_chat_dictation.py."""
from __future__ import annotations

import asyncio
import struct
import threading
import time
import types

import pytest
from harness import speech as whisper
from harness.model import fail
from harness.wait import until, until_async

from mibo.model import chatgpt, speech


def wav(seconds: float = 0.5, rate: int = 16000, channels: int = 1) -> bytes:
    data = bytes(round(seconds * rate) * 2 * channels)
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(data), b"WAVE", b"fmt ", 16, 1, channels, rate,
                       rate * 2 * channels, 2 * channels, 16, b"data", len(data)) + data


def at(base: str, **more) -> dict:
    """The home's settings with a chat model connected at `base`."""
    return {"LLM_API_KEY": "key", "LLM_MODEL": "m", "LLM_BASE_URL": base, **more}


def test_a_recording_is_the_canonical_wav_within_the_limit():
    assert speech.seconds(wav(1.5)) == 1.5
    for broken in (wav(rate=44100), wav(channels=2), wav()[:-1], wav()[:40], b"", b"RIFF" + bytes(60)):
        with pytest.raises(ValueError, match=r"^speech_invalid$"):
            speech.seconds(broken)
    with pytest.raises(ValueError, match=r"^speech_too_long$"):
        speech.seconds(wav(speech.MAX_SECONDS + 0.5))
    assert len(wav(speech.MAX_SECONDS)) <= speech.MAX_BYTES


@pytest.mark.parametrize("row", speech.DATA["rows"], ids=lambda row: row["name"])
def test_a_provider_host_the_data_names_is_given_its_transcription_model(row):
    for host in row["hosts"]:
        for base in (f"https://{host}/v1", f"https://api.{host}/v1"):
            assert speech.provider_model(at(base)) == row["model"]
        # Only the host itself and its subdomains.
        assert speech.provider_model(at(f"https://{host}.example/v1")) == ""
        assert speech.provider_model(at(f"https://not{host}/v1")) == ""


def test_any_other_provider_has_one_only_when_the_settings_name_it():
    assert speech.provider_model(at("http://127.0.0.1:8000/v1")) == ""
    assert speech.provider_model(at("http://127.0.0.1:8000/v1", TRANSCRIPTION_MODEL=" whisper-x ")) == "whisper-x"
    # A key with no address or model connects nothing, and the ChatGPT plan has no transcription endpoint.
    assert speech.provider_model({"LLM_BASE_URL": "https://api.openai.com/v1", "LLM_MODEL": "m"}) == ""
    assert speech.provider_model(at(chatgpt.URL, TRANSCRIPTION_MODEL="whisper-x")) == ""


@pytest.mark.parametrize("installed,prepared,asked,provider,chosen", [
    (True, True, "", True, speech.LOCAL),
    # The one that records without preparation first, as dsh's auto chooses; the local model only to be prepared.
    (True, False, "", True, speech.PROVIDER),
    (True, False, "", False, speech.LOCAL),
    (False, False, "", True, speech.PROVIDER),
    (False, False, "", False, ""),
    (True, True, "provider", True, speech.PROVIDER),
    (True, False, "local", True, speech.LOCAL),
    # What is asked for and missing is not stood in for by the other.
    (False, False, "local", True, ""),
    (True, True, "provider", False, ""),
    (True, True, "off", True, ""),
])
def test_the_recognizer_is_the_one_asked_for_and_never_another(monkeypatch, installed, prepared, asked, provider, chosen):
    monkeypatch.setattr(speech, "installed", lambda: installed)
    values = at("https://api.openai.com/v1" if provider else "http://127.0.0.1:8000/v1", SPEECH_RECOGNIZER=asked)
    assert speech.recognizer(values, prepared) == chosen


def test_with_none_a_recording_is_refused_and_sent_nowhere(model, monkeypatch, tmp_path):
    monkeypatch.setattr(speech, "installed", lambda: False)
    heard = speech.Recognizer(lambda: tmp_path)
    with pytest.raises(ValueError, match=r"^speech_unavailable$"):
        asyncio.run(heard.transcribe(at(model.url), wav()))
    with pytest.raises(ValueError, match=r"^speech_invalid$"):
        asyncio.run(heard.transcribe(at(model.url, TRANSCRIPTION_MODEL="whisper-x"), wav(rate=8000)))
    assert model.requests == []


def test_the_provider_hears_the_recording_with_its_own_key_and_model(model, monkeypatch, tmp_path):
    monkeypatch.setattr(speech, "installed", lambda: False)
    heard = speech.Recognizer(lambda: tmp_path)
    recording = wav(0.25)
    model.hears(" Low tide at six. ", fail(503))
    values = at(model.url, TRANSCRIPTION_MODEL="whisper-x")
    assert asyncio.run(heard.transcribe(values, recording)) == "Low tide at six."
    (asked,) = model.requests
    assert (asked["model"], asked["audio"], asked["key"]) == ("whisper-x", recording, "key")
    # A refusal is the provider's to tell; nothing else is tried.
    with pytest.raises(Exception, match="503"):
        asyncio.run(heard.transcribe(values, recording))
    assert len(model.requests) == 2


def test_the_local_model_loads_once_into_its_folder_and_reads_one_recording_at_a_time(monkeypatch, tmp_path):
    stand_in = whisper.installed(monkeypatch)
    stand_in.on_disk = True
    reading = []

    def segments(audio):
        reading.append(audio)
        time.sleep(0.05)
        reading.append(None)
        yield from (types.SimpleNamespace(text=" Low tide"), types.SimpleNamespace(text=" at six."))

    stand_in.segments = segments
    heard = speech.Recognizer(lambda: tmp_path / "speech")
    assert heard.which(at("https://api.openai.com/v1")) == speech.LOCAL
    first, second = wav(0.25), wav(0.5)

    async def both():
        return await asyncio.gather(heard.transcribe({}, first), heard.transcribe({}, second))

    assert asyncio.run(both()) == ["Low tide at six."] * 2
    local = speech.DATA["local"]
    # Only from the folder: a recording never downloads.
    assert stand_in.made == [(local["model"], {"device": local["device"], "compute_type": local["compute"],
                                               "download_root": str(tmp_path / "speech"), "local_files_only": True})]
    assert stand_in.fetched == []
    # Each read whole before the next began.
    assert sorted(reading[0::2], key=len) == [first, second] and reading[1::2] == [None, None]


def test_the_local_model_is_prepared_apart_from_a_recording_once_whoever_asks(monkeypatch, tmp_path):
    stand_in = whisper.installed(monkeypatch)
    stand_in.gate.clear()
    heard = speech.Recognizer(lambda: tmp_path / "speech")
    assert heard.state({}) == {"recognizer": speech.LOCAL, "seconds": speech.MAX_SECONDS, "ready": False,
                               "preparing": None, "failed": False}
    # A recording does not fetch it.
    with pytest.raises(ValueError, match=r"^speech_unprepared$"):
        asyncio.run(heard.transcribe({}, wav()))
    assert stand_in.fetched == [] and stand_in.made == []
    heard.prepare()
    until(lambda: stand_in.fetched)
    heard.prepare()
    preparing = heard.state({})["preparing"]
    assert preparing["step"] == "download" and preparing["elapsed"] >= 0 and not heard.state({})["ready"]
    stand_in.gate.set()
    until(lambda: heard.state({})["preparing"] is None)
    local = speech.DATA["local"]
    assert heard.state({})["ready"] and stand_in.fetched == [(local["model"], str(tmp_path / "speech"))]
    # Loaded as it was prepared: the first recording is read at once.
    assert len(stand_in.made) == 1
    assert asyncio.run(heard.transcribe({}, wav())) == "Low tide at six." and len(stand_in.made) == 1


def test_a_preparation_that_failed_is_said_and_the_next_press_tries_again(monkeypatch, tmp_path):
    stand_in = whisper.installed(monkeypatch)
    stand_in.refuse = True
    heard = speech.Recognizer(lambda: tmp_path / "speech")
    heard.prepare()
    until(lambda: heard.state({})["failed"] and heard.state({})["preparing"] is None)
    assert not heard.state({})["ready"] and stand_in.made == []
    stand_in.refuse = False
    heard.prepare()
    until(lambda: heard.state({})["ready"] and heard.state({})["preparing"] is None)
    assert not heard.state({})["failed"] and len(stand_in.fetched) == 2


def test_a_press_as_soon_as_the_failure_is_said_tries_again_while_that_thread_still_ends(monkeypatch, tmp_path):
    stand_in = whisper.installed(monkeypatch)
    stand_in.refuse = True

    class Lingering(threading.Thread):
        # A loaded runner: the thread that said it failed has not ended yet.
        def run(self):
            super().run()
            time.sleep(1)
    monkeypatch.setattr(speech.threading, "Thread", Lingering)
    heard = speech.Recognizer(lambda: tmp_path / "speech")
    heard.prepare()
    until(lambda: heard.state({})["failed"])
    stand_in.refuse = False
    heard.prepare()
    assert heard.state({})["preparing"] and not heard.state({})["failed"]
    until(lambda: heard.state({})["ready"] and heard.state({})["preparing"] is None)
    assert len(stand_in.fetched) == 2


def test_a_cancelled_reading_stops_after_its_piece_and_the_next_begins_at_once(monkeypatch, tmp_path):
    stand_in = whisper.installed(monkeypatch)
    stand_in.on_disk = True
    first, second = wav(0.25), wav(0.5)
    slow = threading.Event()
    pieces = []

    def segments(audio):
        if audio != first:
            yield types.SimpleNamespace(text="Noon.")
            return
        for n, text in enumerate(("Low tide", " at six.", " Then noon.")):
            if n == 1:
                slow.wait(30)
            pieces.append(text)
            yield types.SimpleNamespace(text=text)

    stand_in.segments = segments
    heard = speech.Recognizer(lambda: tmp_path / "speech")

    async def cancelled():
        reading = asyncio.ensure_future(heard.transcribe({}, first))
        await until_async(lambda: pieces == ["Low tide"])
        reading.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reading
        # Read while the one cancelled is still on its piece.
        assert await asyncio.wait_for(heard.transcribe({}, second), 10) == "Noon."
        slow.set()

    # asyncio.run waits for the reading's thread to end.
    asyncio.run(cancelled())
    assert pieces == ["Low tide", " at six."]
