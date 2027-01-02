"""Speech to text for the message box's microphone. The page records a canonical 16 kHz mono PCM16 WAV, as dsh's
voice input does; it goes to the one recognizer chosen before it is read and never to another (dsh's
speech-to-text resolve()): faster-whisper on this computer when it is installed, else the connected provider's
OpenAI-compatible /audio/transcriptions with the model data/speech.json names for its host or TRANSCRIPTION_MODEL.
SPEECH_RECOGNIZER asks for one of the two, or none. The local model is downloaded and loaded only when the person
asks for it (`Recognizer.prepare`), apart from any recording, as dsh's SenseVoice provider prepares; a transcription
the person cancels is cancelled with them (dsh's providers take an AbortSignal)."""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import logging
import struct
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from mibo.home import PACKAGE_DIR
from mibo.model import chatgpt, transport
from mibo.model.endpoints import chat_completions_url
from mibo.store import settingsfile

PATH = PACKAGE_DIR / "data" / "speech.json"
DATA = json.loads(PATH.read_text(encoding="utf-8"))
MAX_SECONDS: int = DATA["limits"]["seconds"]
MAX_BYTES: int = DATA["limits"]["bytes"]
LOCAL, PROVIDER = "local", "provider"
# The WAV header dsh's validateWave accepts: RIFF, fmt of 16 bytes, PCM, one channel, 16 kHz, 32000 bytes a second,
# blocks of 2, 16 bits, then data.
_HEADER = struct.Struct("<4sI4s4sIHHIIHH4sI")
_FORMAT = (b"WAVE", b"fmt ", 16, 1, 1, 16000, 32000, 2, 16, b"data")
# [own choice] How long the provider has to answer a two-minute recording.
TIMEOUT_S = 60.0
logger = logging.getLogger("agent")


def seconds(audio: bytes) -> float:
    """The recording's length; a ValueError for one that is not the canonical WAV or is longer than MAX_SECONDS."""
    if len(audio) < 46:
        raise ValueError("speech_invalid")
    riff, size, *form, length = _HEADER.unpack_from(audio)
    if riff != b"RIFF" or tuple(form) != _FORMAT or size != len(audio) - 8 or length != len(audio) - 44 or length % 2:
        raise ValueError("speech_invalid")
    if length / 32000 > MAX_SECONDS:
        raise ValueError("speech_too_long")
    return length / 32000


def installed() -> bool:
    return importlib.util.find_spec(DATA["local"]["package"]) is not None


def provider_model(values: dict) -> str:
    """The transcription model of the connected provider, "" where it has none known. The ChatGPT plan has none."""
    base = values.get("LLM_BASE_URL", "").strip()
    if not settingsfile.connected(values) or chatgpt.serves(base):
        return ""
    if named := values.get("TRANSCRIPTION_MODEL", "").strip():
        return named
    host = (urlsplit(chat_completions_url(base)).hostname or "").lower()
    return next((row["model"] for row in DATA["rows"] for suffix in row["hosts"]
                 if host == suffix or host.endswith("." + suffix)), "")


def recognizer(values: dict, prepared: bool = False) -> str:
    """LOCAL, PROVIDER or "" (none) for the home's settings `values`: the one asked for, else as dsh's auto chooses,
    the first that records without preparation (the local model once `prepared`, then the provider), else the local
    model to be prepared."""
    asked = values.get("SPEECH_RECOGNIZER", "").strip()
    local = asked in ("", LOCAL) and installed()
    if local and (prepared or asked == LOCAL):
        return LOCAL
    if asked in ("", PROVIDER) and provider_model(values):
        return PROVIDER
    return LOCAL if local else ""


class Recognizer:
    """The app's one. The local model is prepared into `folder()` by one task the app owns, whichever page asked and
    whether or not it is still open, and reads one recording at a time (dsh's SenseVoice provider serializes its calls);
    one cancelled lets the next begin at once and stops after the piece it is reading."""

    def __init__(self, folder: Callable[[], Path]) -> None:
        self._folder = folder
        self._model = None
        self._downloaded = False
        self._load = threading.Lock()
        self._turn = asyncio.Lock()
        # Holds the step and the failure together: a press that sees the last one failed always starts the next.
        self._guard = threading.Lock()
        # The preparation's step under way ("download", "load") and since when (time.monotonic()); whether it failed.
        self._step: tuple[str, float] | None = None
        self._failed = False

    def ready(self) -> bool:
        """Whether the local model records without preparation: its files are in the folder."""
        if not self._downloaded and installed():
            local = DATA["local"]
            try:
                importlib.import_module(local["package"]).download_model(
                    local["model"], cache_dir=str(self._folder()), local_files_only=True)
                self._downloaded = True
            except FileNotFoundError:
                pass
        return self._downloaded

    def which(self, values: dict) -> str:
        return recognizer(values, self.ready())

    def state(self, values: dict) -> dict:
        """What the page says of it (voice.js): where a recording goes, whether it can go now, the preparation under way
        with its step and the seconds it has run, and whether the last one failed."""
        which = self.which(values)
        with self._guard:
            step, failed = self._step, self._failed
        return {"recognizer": which, "seconds": MAX_SECONDS, "ready": which != LOCAL or self._downloaded,
                "preparing": step and {"step": step[0], "elapsed": int(time.monotonic() - step[1])},
                "failed": failed}

    def prepare(self) -> None:
        """Starts the local model's download and load, or joins the one under way."""
        with self._guard:
            if self._step is not None:
                return
            self._failed = False
            # Under way as this returns, so the page that asked sees it.
            self._step = ("download", time.monotonic())
            threading.Thread(target=self._prepare, name="speech-prepare", daemon=True).start()

    def _prepare(self) -> None:
        local, failed = DATA["local"], False
        try:
            importlib.import_module(local["package"]).download_model(local["model"], cache_dir=str(self._folder()))
            self._downloaded = True
            self._step = ("load", time.monotonic())
            self._loaded()
        except Exception:
            # A download the network or the disk refused, or a model that did not load: the page says it failed.
            logger.exception("[Speech] the local model could not be prepared")
            failed = True
        finally:
            with self._guard:
                self._step, self._failed = None, failed

    def _loaded(self):
        local = DATA["local"]
        with self._load:
            if self._model is None:
                self._model = importlib.import_module(local["package"]).WhisperModel(
                    local["model"], device=local["device"], compute_type=local["compute"],
                    download_root=str(self._folder()), local_files_only=True)
            return self._model

    async def transcribe(self, values: dict, audio: bytes) -> str:
        seconds(audio)
        which = self.which(values)
        if not which:
            raise ValueError("speech_unavailable")
        if which == LOCAL:
            if not self._downloaded:
                raise ValueError("speech_unprepared")
            stop = threading.Event()
            async with self._turn:
                try:
                    return await asyncio.to_thread(self._local, audio, stop)
                finally:
                    stop.set()
        client = transport.client(chat_completions_url(values["LLM_BASE_URL"]), values["LLM_API_KEY"])
        answer = await client.audio.transcriptions.create(
            model=provider_model(values), file=("speech.wav", audio, "audio/wav"), timeout=TIMEOUT_S)
        return answer.text.strip()

    def _local(self, audio: bytes, stop: threading.Event) -> str:
        # faster-whisper reads a piece as its segments are asked for: none is asked for once the person cancelled.
        segments, _ = self._loaded().transcribe(io.BytesIO(audio), vad_filter=True)
        words = []
        for segment in segments:
            if stop.is_set():
                return ""
            words.append(segment.text)
        return "".join(words).strip()
