"""faster-whisper as a stand-in for the message box's local recognizer (model/speech.py): nothing is downloaded or read.
`download_model` finds the model in the folder once `on_disk`, else fetches it (waiting for `gate`, refusing while
`refuse`); `WhisperModel` records how each was made and reads a recording as `segments(audio)` yields its pieces."""
from __future__ import annotations

import importlib.machinery
import sys
import threading
import types

from mibo.model import speech


class Whisper:
    def __init__(self) -> None:
        self.on_disk = False
        self.gate = threading.Event()
        self.gate.set()
        self.refuse = False
        self.fetched: list[tuple[str, str]] = []
        self.made: list[tuple[str, dict]] = []
        self.segments = lambda audio: iter([types.SimpleNamespace(text=" Low tide"), types.SimpleNamespace(text=" at six.")])

    def module(self) -> types.ModuleType:
        stand_in = self

        class WhisperModel:
            def __init__(self, name, **how):
                stand_in.made.append((name, how))

            def transcribe(self, audio, **how):
                return stand_in.segments(audio.read()), None

        def download_model(name, cache_dir, local_files_only=False):
            if local_files_only:
                if not stand_in.on_disk:
                    raise FileNotFoundError(name)
                return cache_dir
            stand_in.fetched.append((name, cache_dir))
            stand_in.gate.wait(30)
            if stand_in.refuse:
                raise OSError("the network refused")
            stand_in.on_disk = True
            return cache_dir

        fake = types.ModuleType(speech.DATA["local"]["package"])
        fake.__spec__ = importlib.machinery.ModuleSpec(fake.__name__, None)
        fake.WhisperModel, fake.download_model = WhisperModel, download_model
        return fake


def installed(monkeypatch) -> Whisper:
    """The stand-in, installed for this test."""
    stand_in = Whisper()
    fake = stand_in.module()
    monkeypatch.setitem(sys.modules, fake.__name__, fake)
    return stand_in
