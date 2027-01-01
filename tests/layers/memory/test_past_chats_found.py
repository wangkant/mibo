"""What was said in earlier chats is found whatever word names it and wherever in a line it stands: a word of two letters,
a lone character, a run of hiragana; the end of a long answer, shown round the words searched for, the best line in
full; a reply by what it did and the files it made, while its own line is in the record. A search whose words nothing
holds says so and never lists all that is kept. What came with a message (a file, a
page) is no word of theirs: the record keeps a little of it, framed, and the fold reads none of it as theirs, nor of a
line an earlier version cut inside such a frame."""
from __future__ import annotations

import asyncio
import time
from datetime import datetime
from pathlib import Path

import pytest
from harness.character import character

from mibo.engine import dm, pagechat
from mibo.engine.agent import Agent
from mibo.recall import chatlog, pastchats
from mibo.store import db
from mibo.text import ranking

CHAT, HERE = "c1", dm.chat_key("c2")[1]


def _agent(folder: Path, lang: str, *lines: tuple[bool, str]) -> Agent:
    """A character whose one listed chat holds `lines` (whether the character said it, its words), and one kept fact."""
    agent = character(folder, lang)
    agent.person_store.put_fact("life", "", "Works in a bakery", time.time())
    with db.at(folder).write() as conn:
        conn.execute("INSERT INTO page_chats VALUES ('main', ?, '', '', 0)", (CHAT,))
    user, conv = dm.chat_key(CHAT)
    now = time.time()
    agent.chat_log.take(conv, [{"seq": n, "t": now - 9000 + n, "text": text, "user_id": "" if mine else user, "name": "",
                                "self": mine} for n, (mine, text) in enumerate(lines, 1)])
    return agent


def _search(agent: Agent, query: str, **more) -> str:
    return pastchats.search(pastchats.scope(agent, HERE), query, **more)[0]


@pytest.mark.parametrize("lang, query, line", [
    ("en", "AI", "My talk on AI is on Friday"), ("en", "Bo", "Bo is my dog"), ("en", "5G", "Our office got 5G today"),
    ("ja", "猫", "猫を飼っています"), ("ja", "さくら", "さくらは元気です"), ("ko", "책", "새 책 샀어요")])
def test_a_small_word_finds_its_line_and_no_other(tmp_path, lang, query, line):
    agent = _agent(tmp_path, lang, (False, line), (True, "I said it again, about nobody"), (False, "Good night"))
    found = _search(agent, query)
    assert line in found and "best match first" in found and "Works in a bakery" not in found


def test_a_reply_is_found_by_what_it_did_while_its_line_is_in_the_record(tmp_path):
    agent = _agent(tmp_path, "en", (False, "Make me the budget"), (True, "Here it is."), (False, "Thanks"))
    conv = dm.chat_key(CHAT)[1]
    said = agent.chat_log.read(conv)[1]["t"]
    # The page's copy of that reply, with the steps it took.
    chat = pagechat.PageChat(db.at(tmp_path), "main", (CHAT, "", "", 0))
    chat.append([{"role": "assistant", "text": "Here it is.", "at": datetime.fromtimestamp(said).astimezone().isoformat(),
                  "trace": [{"tool": "shell", "what": "Wrote the sheet", "cmd": "write_file", "out": "Made the sheet.",
                             "status": "done", "code": "0", "file": "D:/work/quokka-budget.xlsx"}]}])
    chat.save()
    found = _search(agent, "quokka")
    assert 'you did (shell): "Wrote the sheet · D:/work/quokka-budget.xlsx" / you said: "Here it is."' in found
    # Forgotten from the record, the reply's steps are found no more.
    agent.chat_log.forget(conv, lambda row: row.get("self"))
    assert "quokka" not in _search(agent, "quokka")


def test_a_small_word_most_lines_hold_is_no_term_beside_a_longer_one():
    texts = [f"it is day {n}" for n in range(40)] + ["it is the violin"]
    assert ranking.search_terms("It IS violin", "en", texts)[0] == {"violin"}
    assert ranking.search_terms("AI violin", "en", [*texts, "an AI"])[0] == {"violin", " ai "}


def test_the_common_small_words_of_a_search_or_a_message_bring_nothing(tmp_path):
    agent = _agent(tmp_path, "en", (False, "is it raining?"), (True, "It is at last dry"), (False, "ok"))
    for text in ("Goes to the gym at 7", "Has a dog named Rex", "My boss is Ana"):
        agent.person_store.put_fact("other", text, text, time.time())
    found = _search(agent, "dog at home")
    assert "Has a dog named Rex" in found and "gym" not in found and "dry" not in found
    message = _search(agent, "Is my dog ok?", asked=False)
    assert "Has a dog named Rex" in message and "Ana" not in message and "raining" not in message
    for text in ("ok", "Is it on?"):
        assert _search(agent, text, asked=False) == ""


def test_words_nothing_holds_find_nothing_and_list_nothing_kept(tmp_path):
    agent = _agent(tmp_path, "en", (False, "Good night"))
    for query in ("xylophone", "Zz", "?!"):
        assert _search(agent, query).startswith("(nothing in your past chats with them matches that")
    # With no words at all, everything kept.
    assert "Works in a bakery" in _search(agent, "")


def test_what_stands_at_the_end_of_a_long_answer_is_found_and_shown(tmp_path):
    answer = "Here is the weekend plan. " + "Walk along the river for a while. " * 200 + "Dinner: saffron risotto for two."
    agent = _agent(tmp_path, "en", (False, "Plan my weekend"), (True, answer), (False, "And the weekend after?"))
    assert len(answer) > 6000 and agent.chat_log.read(dm.chat_key(CHAT)[1])[1]["text"] == answer
    found = _search(agent, "saffron risotto")
    assert "Dinner: saffron risotto for two." in found and "they said: \"Plan my weekend\"" in found
    assert len(found) < pastchats.BEST_CHARS + 600


def test_a_message_brings_lines_as_what_may_not_bear_on_it(tmp_path):
    agent = _agent(tmp_path, "en", (False, "We ate at Kikunoi in Kyoto"))
    found = _search(agent, "Is Kyoto cold in January?", asked=False)
    assert "Kikunoi" in found and "Most messages need none of them" in found and "Answer from them" not in found


def test_an_excerpt_holds_the_most_of_the_words_and_marks_its_ends():
    text = "tea " * 100 + "green tea from Uji " + "milk " * 100
    cut = ranking.excerpt(text, {"tea", "uji"}, 60)
    assert "green tea from Uji" in cut and len(cut) <= 60 and cut[0] == cut[-1] == "…"
    assert ranking.excerpt("short", {"tea"}, 60) == "short"


async def _judged(agent: Agent) -> str:
    """What one fold sends its model of the lines."""
    sent = []

    async def ask(asked):
        sent.append(asked[0]["content"])
        return "{}", {"facts": [{"op": "add", "kind": "life", "slot": "job", "text": "Works at Globex as a nurse",
                                 "quote": "works at Globex as a nurse", "from": ["L1"]}]}
    agent._ask_fold = ask
    agent._maybe_fold_person(time.time() + 3600)
    while agent._bg_tasks:
        await asyncio.gather(*list(agent._bg_tasks))
    return sent[0]


async def test_a_file_that_came_with_a_message_is_no_word_of_theirs(tmp_path):
    agent = _agent(tmp_path, "en")
    text = await agent._read_message([
        {"type": "text", "text": "Is this fair?"},
        {"type": "file", "name": "offer.pdf", "text": "Ana works at Globex as a nurse. " + "A clause. " * 600}])
    conv = dm.chat_key(CHAT)[1]
    agent.chat_log.take(conv, [{"seq": 1, "t": time.time() - 900, "text": text, "user_id": dm.chat_key(CHAT)[0], "name": ""}])
    (row,) = agent.chat_log.read(conv)
    # Found by the file's name, and by what they typed with it.
    assert len(row["text"]) < 400 and "offer.pdf" in _search(agent, "offer") and "Is this fair?" in _search(agent, "fair")
    assert "Globex" not in await _judged(agent)
    assert [f["text"] for f in agent.person_store.facts()] == ["Works in a bakery"]


async def test_a_line_an_earlier_version_cut_inside_a_file_is_read_without_it(tmp_path):
    agent = _agent(tmp_path, "en", (False, "Is this fair?"))
    with db.at(tmp_path).write() as conn:
        conn.execute("UPDATE chatlog SET text = ?", ("Is this fair?\x02[file: offer.pdf, its text]\nAna works at Globex "
                                                     "as a nurse",))
    assert "Globex" not in await _judged(agent)
    assert [f["text"] for f in agent.person_store.facts()] == ["Works in a bakery"]


def test_cut_lines_get_the_rest_of_their_words_from_the_page_once(tmp_path):
    _agent(tmp_path, "en", (False, "Plan my weekend"))
    conv = dm.chat_key(CHAT)[1]
    answer = "Walk along the river. " * 150 + "Dinner: saffron risotto."
    with db.at(tmp_path).write() as conn:
        conn.execute("DELETE FROM meta WHERE key = 'chatlog_whole'")
        conn.execute("INSERT INTO chatlog VALUES (?, 2, ?, NULL, '', '', ?, 1, 0, NULL)", (conv, time.time() - 60, answer[:2000]))
        conn.execute("INSERT INTO page_messages(chat, seq, body) VALUES ('main', 2, json_object('role', 'assistant', "
                     "'text', ?))", (answer,))
    log = chatlog.ChatLog(tmp_path)
    assert log.lengthen() == 1 and log.read(conv)[1]["text"] == answer
    assert log.lengthen() == 0
