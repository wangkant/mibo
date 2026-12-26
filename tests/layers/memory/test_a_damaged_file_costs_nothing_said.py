"""A person.json that no longer loads never leaves the person without the character: its daily copy takes its place, the
damaged one is kept aside, and what was said since that copy is read again, for how far the folds have read is kept in
the file itself. With no copy that loads the start stops and says so. A forget takes what was kept aside too."""
from __future__ import annotations

import time
from pathlib import Path

import pytest
from harness.character import character

from mibo.engine import dm
from mibo.recall import memstore, person

CHAT = "c1"


def _said(agent, seq: int, text: str) -> str:
    user, conv = dm.chat_key(CHAT)
    agent.chat_log.take(conv, [{"seq": seq, "t": time.time() - 600 + seq, "text": text, "user_id": user, "name": ""}])
    return conv


def _damaged(folder: Path) -> Path:
    """A home whose memory was read up to its first line when the day's copy was made, and damaged after the second."""
    agent = character(folder, "en")
    conv = _said(agent, 1, "I live in Porto")
    store = agent.person_store
    store.put_fact("life", "home", "Lives in Porto", time.time())
    store.data["fold"]["upto"] = {conv: 1}
    agent._save_person()
    path = folder / person.FILE
    path.with_name(f"{person.FILE}.bak").write_bytes(path.read_bytes())
    _said(agent, 2, "I play the violin")
    store.data["fold"]["upto"] = {conv: 2}
    agent._save_person()
    path.write_bytes(path.read_bytes()[:200])
    return path


def test_the_daily_copy_takes_its_place_and_what_was_said_since_is_read_again(tmp_path):
    path = _damaged(tmp_path)
    cut = path.read_bytes()
    agent = character(tmp_path, "en")
    assert [f["text"] for f in agent.person_store.facts()] == ["Lives in Porto"]
    assert agent.chat_log.unread(agent._person_cursors(agent.person_store))["theirs"] == 1
    (aside,) = memstore.damaged(path)
    assert aside.read_bytes() == cut
    # Its words cannot be told apart, so a forget takes it whole.
    agent._forget_kept(dm.chat_key(CHAT)[1], "Porto")
    assert memstore.damaged(path) == [] and agent.person_store.facts() == []


def test_with_no_copy_that_loads_the_start_stops_and_the_file_stays(tmp_path):
    path = _damaged(tmp_path)
    path.with_name(f"{person.FILE}.bak").write_text("{", encoding="utf-8")
    cut = path.read_bytes()
    with pytest.raises(memstore.MemoryFileDamaged, match="no earlier copy of it can be read"):
        character(tmp_path, "en")
    assert path.read_bytes() == cut and memstore.damaged(path) == []
