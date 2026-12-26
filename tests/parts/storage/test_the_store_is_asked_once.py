"""The credential store is asked for each value once in the app's life (store/secretstore.py): macOS may ask the person
at every read."""
from __future__ import annotations

import threading

import keyring
import pytest
from keyring.errors import KeyringLocked

from mibo.store import secretstore, settingsfile

LONG = "k" * (2 * secretstore.PART + 5)


@pytest.fixture
def asked(monkeypatch):
    """The names the store was asked for, over the stand-in store of the suite."""
    names, read = [], keyring.get_password
    monkeypatch.setattr(keyring, "get_password", lambda service, name: names.append(name) or read(service, name))
    return names


def test_each_value_is_read_once_however_often_the_settings_are(asked, tmp_path):
    settingsfile.write(tmp_path, {"LLM_API_KEY": LONG, "LLM_MODEL": "m"})
    # As the next start finds it.
    secretstore.forget()
    asked.clear()
    for _ in range(3):
        assert settingsfile.values(tmp_path)["LLM_API_KEY"] == LONG
    assert sorted(asked) == sorted([*settingsfile.KEYS, "LLM_API_KEY#1", "LLM_API_KEY#2"])


def test_a_value_kept_or_removed_is_the_one_read_next(asked, tmp_path):
    secretstore.put(tmp_path, "LLM_API_KEY", "first")
    secretstore.put(tmp_path, "LLM_API_KEY", LONG)
    assert secretstore.get(tmp_path, "LLM_API_KEY") == LONG
    secretstore.delete(tmp_path, "LLM_API_KEY")
    assert secretstore.get(tmp_path, "LLM_API_KEY") == ""
    # Another home's value is its own.
    secretstore.put(tmp_path / "other", "LLM_API_KEY", "theirs")
    assert secretstore.get(tmp_path, "LLM_API_KEY") == ""


def test_a_long_value_cut_short_as_it_was_written_reads_as_gone_and_is_written_again(monkeypatch, tmp_path):
    keep, kept = keyring.set_password, []

    def closed(service, name, value):
        if len(kept) == 2:
            raise OSError("the app was closed here")
        kept.append(name)
        keep(service, name, value)
    monkeypatch.setattr(keyring, "set_password", closed)
    with pytest.raises(OSError):
        secretstore.put(tmp_path, "LLM_API_KEY", LONG)
    monkeypatch.setattr(keyring, "set_password", keep)
    assert secretstore.get(tmp_path, "LLM_API_KEY") == ""
    secretstore.put(tmp_path, "LLM_API_KEY", LONG)
    assert secretstore.get(tmp_path, "LLM_API_KEY") == LONG


def test_the_file_stays_until_the_store_gives_its_own_value_back(monkeypatch, tmp_path):
    old = tmp_path / settingsfile.OLD
    old.write_text("LLM_API_KEY=sk-first\n", encoding="utf-8")
    keep = keyring.set_password
    monkeypatch.setattr(keyring, "set_password", lambda service, name, value: keep(service, name, value[:3]))
    settingsfile.values(tmp_path)
    assert old.read_text(encoding="utf-8") == "LLM_API_KEY=sk-first\n"


def test_two_threads_that_need_it_at_once_ask_once(monkeypatch, tmp_path):
    asking, answered, names = threading.Event(), threading.Event(), []

    def slow(service, name):
        names.append(name)
        asking.set()
        assert answered.wait(10)
        return "key"
    monkeypatch.setattr(keyring, "get_password", slow)
    got = []
    threads = [threading.Thread(target=lambda: got.append(secretstore.get(tmp_path, "LLM_API_KEY"))) for _ in range(2)]
    threads[0].start()
    assert asking.wait(10)
    threads[1].start()
    answered.set()
    for thread in threads:
        thread.join(10)
    assert got == ["key", "key"] and names == ["LLM_API_KEY"]


def test_a_refusal_is_raised_and_not_kept(monkeypatch, tmp_path):
    def locked(service, name):
        raise KeyringLocked("the person chose Deny")
    monkeypatch.setattr(keyring, "get_password", locked)
    with pytest.raises(KeyringLocked):
        secretstore.get(tmp_path, "LLM_API_KEY")
    monkeypatch.setattr(keyring, "get_password", lambda service, name: "key")
    assert secretstore.get(tmp_path, "LLM_API_KEY") == "key"
