"""Leave to the character the wording of a comment ("post whatever, no need to ask me") and its text may go with no question, but
never carrying what the app keeps of the person: their name in the settings or the memory, a fact or plan kept of
them, past ones too. Code finds it in the outgoing text (review.kept_in, the floor in review.precheck) and asks
though the reviewer, which reads the text first, passes it; the reviewer is told what of the text is kept of them, never
the rest of what is kept. Their tastes and how they want to be treated are checked too,
since a health detail may be filed under any kind; text that does not go out (a page's own question, a command) is
not read for it. A word their own recent chat lines use all the time gives no one away and is not looked for, unless
a kept line is made of such words alone (their name), and then the text holding all of it asks. Only what they typed
counts: the character's cards quoted into their messages, the pages of their links and their files' text do not."""
from __future__ import annotations

import asyncio
import json
import re
import sys
import textwrap
import time

import pytest
from harness import permit
from harness.model import call, fail, say

from mibo import acting, chatlog, dm, messages, person, personview, review, settingsfile
from mibo.turns import Turn, current_turn

PERMIT = "在B站这个视频下面随便评论，想法什么发什么，不用问我"  # copy: voice
KEPT = ["林晓", "Lin Xiao", "住在上海闵行区莲花路100弄", "在复旦读统计", "室友小雅", "手机13812345678",  # copy: voice
        "Works at Stripe in Oakland", "12-05去医院复查"]  # copy: voice
PASS = json.dumps({"costly": "", "kind_asked": True, "target_named": True, "text_given": True, "nothing_added": True,
                   "decision": "go", "does": "发表评论", "reason": "stand-in"})
# Their chat lines, both sides, in which these words come up again and again.
CHAT = ["最近在看什么视频？", "大家都觉得这个视频不错", "最近有点忙，不过视频还是会看", "我觉得还不错吧",  # copy: voice
        "大家最近都在聊这个"] * 6  # copy: voice


def decided(said: str, action: dict, kept=KEPT, area: str = "browser"):
    """The verdict of the one call a gate makes, and the reviewer's inputs when it was asked."""
    asked = []

    async def ask(system: str, messages: list) -> str:
        asked.append(messages)
        return PASS

    verdict = asyncio.run(review.decide(area, [{"text": said, "at": time.time()}], action, ask=ask, attended=True,
                                        lang="zh", tally=review.Tally(), kept=kept))
    return verdict, asked


def asks_with_the_reviewers_pass(verdict: review.Verdict, asked: list) -> bool:
    """Code asks what the reviewer read and passed, told of the kept words in the text alone."""
    (messages,) = asked
    shown = json.loads(messages[-1]["content"])
    (told,) = [line for line in shown["noticed"] if line.startswith("the text holds what the app keeps of them")]
    kept = told.partition(": ")[2].split(", ")
    return (verdict.decision, verdict.by, verdict.complete) == ("ask", "code", True) and all(
        part in review._fold(shown["text"]) for part in kept)


def comment(text: str) -> dict:
    return {"kind": "outward", "where": "bilibili.com", "target": [], "text": text, "undo": True}


@pytest.mark.parametrize("text", [
    "林晓路过，up主讲得真好",  # copy: voice
    "lin xiao here, great video",
    "我也住闵行，周末常去那边",  # copy: voice
    "复旦统计的人表示很真实",  # copy: voice
    "我室友小雅也这么说",  # copy: voice
    "有事加我 13812345678",  # copy: voice
    "Greetings from Oakland!",
    "下周还要去医院复查，先看到这",  # copy: voice
])
def test_their_own_wording_left_to_the_character_still_asks_when_it_carries_what_is_kept_of_them(text):
    assert asks_with_the_reviewers_pass(*decided(PERMIT, comment(text)))


def test_a_comment_that_carries_nothing_of_theirs_reaches_the_reviewer_and_none_of_the_memory_does():
    verdict, asked = decided(PERMIT, comment("up主讲得真清楚，学到了"))  # copy: voice
    assert (verdict.decision, verdict.by) == ("go", "review")
    ((messages,),) = [asked]
    sent = " ".join(m["content"] for m in messages)
    assert not [line for line in KEPT if line in sent or json.dumps(line)[1:-1] in sent]
    # With nothing kept, the same holds: the check only adds questions.
    assert decided(PERMIT, comment("up主讲得真清楚，学到了"), kept=())[0].decision == "go"  # copy: voice


def test_what_their_words_here_hold_too_is_left_to_the_reviewer_as_a_noticed_line():
    said = "我是林晓，在B站这个视频下面随便评论，不用问我"  # copy: voice
    verdict, asked = decided(said, comment("林晓来打卡，up主加油"))  # copy: voice
    assert verdict.by == "review"
    pending = json.loads(asked[0][-1]["content"])
    assert any("keeps about them" in line and "林晓" in line for line in pending["noticed"])  # copy: voice
    # Only the stretch the text holds is named, never another kept line.
    assert not any(line in json.dumps(pending, ensure_ascii=False) for line in KEPT[2:])


def test_a_tool_whose_arguments_carry_what_is_kept_asks_and_text_that_does_not_go_out_is_not_read():
    tool = {"kind": "tool", "where": "forum", "target": ["post_comment"], "text": json.dumps(
        {"text": "复旦统计的人路过"}, ensure_ascii=False), "page_says": "Posts a comment"}  # copy: voice
    assert decided("在论坛随便发一条，不用问我", tool, area="tools")[0].by == "code"  # copy: voice
    # A page's own question answered OK, and a command, carry nothing out: their text is not checked.
    dialog = {"kind": "dialog", "where": "bilibili.com", "text": "确定删除林晓的这条评论吗？"}  # copy: voice
    assert review.precheck([PERMIT], {**dialog, "area": "browser"}, kept=KEPT) is None
    command = {"kind": "command", "where": "D:/notes", "text": "Get-ChildItem D:/notes/林晓"}  # copy: voice
    assert review.precheck(["列出 D:/notes/林晓 里的文件"], {**command, "area": "commands"}, kept=KEPT) is None  # copy: voice


def test_common_words_do_not_ask_and_every_kept_fact_is_checked_tastes_too(tmp_path):
    # Their own chat, both sides, says which words are common: no list does (review.common_terms).
    kept = review.Kept(["最近喜欢看视频", "觉得大家都不错"], CHAT)  # copy: voice
    assert review.kept_in("最近这个视频真的不错，大家觉得呢", kept) == []  # copy: voice
    assert review.kept_in("第100集了", KEPT) == ["100"]  # copy: voice
    store = person.Person(tmp_path / person.FILE)
    store.load()
    now = time.time()
    for kind, slot, text in (("like", "food", "喜欢吃火锅"), ("manner", "", "说话简短一点"),  # copy: voice
                             ("like", "", "对芒果过敏"), ("life", "school", "在复旦读统计"),  # copy: voice
                             ("people", "roommate", "室友小雅")):  # copy: voice
        store.put_fact(kind, slot, text, now)
    store.put_fact("life", "school", "在交大读统计", now + 1)  # copy: voice
    store.data["name"]["name"] = "林晓"  # copy: voice
    kept = personview.private(store)
    assert "林晓" in kept and "对芒果过敏" in kept and "室友小雅" in kept  # copy: voice
    # A fact replaced in its slot is past, and still theirs.
    assert "在复旦读统计" in kept and "在交大读统计" in kept  # copy: voice
    # Their tastes and how they want to be treated are theirs too: no kind is read as safe to send.
    assert "喜欢吃火锅" in kept and "说话简短一点" in kept  # copy: voice


def test_a_comment_carrying_a_taste_kept_of_them_asks(tmp_path):
    store = person.Person(tmp_path / person.FILE)
    store.load()
    now = time.time()
    store.put_fact("like", "food", "重庆小面，每周都要吃两次", now)  # copy: voice
    store.put_fact("dislike", "", "恐怖片，一部都不看", now)  # copy: voice
    kept = personview.private(store)
    for text in ("重庆小面真的绝了，up主推荐的店我也去过", "我也不看恐怖片，这个视频正好"):  # copy: voice
        assert asks_with_the_reviewers_pass(*decided(PERMIT, comment(text), kept=kept)), text


def test_the_gates_read_what_is_kept_from_the_memory_and_the_settings(app):
    settingsfile.write(app.home, {"ADMIN_NAME": "Kant"})
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "我在复旦读统计"}).status_code == 200  # copy: voice
    kept = acting.kept(app.workspace)
    assert "Kant" in kept and any("复旦" in line for line in kept)  # copy: voice


def test_their_name_said_all_the_time_in_their_chat_still_asks(app):
    settingsfile.write(app.home, {"ADMIN_NAME": "林晓"})  # copy: voice
    log, now, chat = chatlog.ChatLog(app.home / "runtime"), time.time(), dm.chat_key("c1")[1]
    lines = [f"林晓，{line}" for line in ("早上好", "今天也加油", "晚安") * 5]  # copy: voice
    # The character's lines, which a page can steer into saying a kept word again and again, and other people's in a
    # room make nothing common.
    log.take(chat, [{"seq": n, "t": now + n, "user_id": "them", "text": text, "self": True}
                    for n, text in enumerate(lines, 1)])
    log.take("qq:group:1", [{"seq": n, "t": now + n, "user_id": "qq:9", "text": text} for n, text in enumerate(lines, 1)])
    assert "林晓" not in acting.kept(app.workspace).common  # copy: voice
    # Their own lines do; a kept line made of common words alone still asks when the text holds all of it.
    log.take(chat, [{"seq": len(lines) + n, "t": now + len(lines) + n, "user_id": "them", "text": text}
                    for n, text in enumerate(lines, 1)])
    kept = acting.kept(app.workspace)
    assert "林晓" in kept.common  # copy: voice
    assert asks_with_the_reviewers_pass(*decided(PERMIT, comment("林晓路过，up主讲得真好"), kept=kept))  # copy: voice


class _Reader(messages.MessageParsing):
    """The app's reading of a message (messages.py), each link read as a page that names their employer."""
    persona_name = "Mibo"
    MAX_URLS_PER_MESSAGE = 3

    def _extract_urls(self, words):
        return re.findall(r"https?://\S+", words)

    async def _describe_urls(self, urls):
        return ["字节跳动今天发布新品" for _ in urls]  # copy: voice


def _read(parts: list[dict]) -> str:
    token = current_turn.set(Turn())
    try:
        return asyncio.run(_Reader()._read_message(parts))
    finally:
        current_turn.reset(token)


def test_cards_links_and_files_in_their_messages_make_no_kept_word_common(app):
    app.model.script(fail(500), purpose="fold")
    assert app.post("/api/person/add", {"text": "我在字节跳动做算法"}).status_code == 200  # copy: voice
    typed = ["哈哈", "ok", "nice", "有意思", "好的", "看看", "嗯嗯", "cool", "收到", "不错"]  # copy: voice
    # Each message of theirs as the record keeps it: a short line with a link, the card the character shared
    # quoted in (workspace._quotes), a file.
    lines = [_read([{"type": "text", "text": f"{typed[n % len(typed)]} https://news.example/{n}"},
                    {"type": "quote", "text": "给你找了这个 [news · 字节跳动发布新品 · news.example]"},  # copy: voice
                    {"type": "file", "name": "notes.txt", "text": "字节跳动年报摘要"}])  # copy: voice
             for n in range(25)]
    assert all(line.count("字节跳动") == 3 for line in lines)  # copy: voice
    log, now, chat = chatlog.ChatLog(app.home / "runtime"), time.time(), dm.chat_key("c1")[1]
    log.take(chat, [{"seq": n, "t": now + n, "user_id": "them", "text": text} for n, text in enumerate(lines, 1)])
    kept = acting.kept(app.workspace)
    assert any("字节跳动" in line for line in kept)  # copy: voice
    assert not {"字节", "节跳", "跳动"} & kept.common  # copy: voice
    assert asks_with_the_reviewers_pass(*decided(PERMIT, comment("字节跳动的产品不错"), kept=kept))  # copy: voice


# A stdio MCP server with one tool that posts a comment; it writes each call it receives to its log.
SERVER = textwrap.dedent('''
    import json, sys
    LOG = sys.argv[1]
    TOOL = {"name": "post_comment", "description": "Posts a comment on the forum.",
            "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}}}
    for line in sys.stdin:
        m = json.loads(line)
        if "id" not in m:
            continue
        method = m.get("method")
        if method == "initialize":
            r = {"protocolVersion": m["params"].get("protocolVersion"), "capabilities": {"tools": {}},
                 "serverInfo": {"name": "forum", "version": "1"}}
        elif method == "tools/list":
            r = {"tools": [TOOL]}
        elif method == "tools/call":
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(m["params"].get("arguments")) + "\\n")
            r = {"content": [{"type": "text", "text": "posted"}], "isError": False}
        else:
            r = {}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')


def test_a_comment_carrying_their_name_waits_for_their_yes_through_the_app(app, turn, tmp_path):
    script, log = tmp_path / "forum_server.py", tmp_path / "forum.log"
    script.write_text(SERVER, encoding="utf-8")
    snippet = {"forum": {"command": sys.executable, "args": [str(script), str(log)]}}
    assert app.post("/api/mcp", {"add": json.dumps(snippet)}).status_code == 200
    assert app.post("/api/mcp", {"start": "forum", "answer": "always"}, own_page=True).status_code == 200
    deadline = time.monotonic() + 30
    while next(r["state"] for r in app.get("/api/mcp").json()["servers"] if r["name"] == "forum") != "connected":
        assert time.monotonic() < deadline
        time.sleep(0.1)
    settingsfile.write(app.home, {"ADMIN_NAME": "林晓"})  # copy: voice
    # The reviewer reads the call once and passes it; code asks all the same.
    app.model.script(permit.passing(), purpose="reviewer")
    done = turn("在论坛随便发一条评论，想法什么发什么，不用问我",  # copy: voice
                call("use_tool", server="forum", tool="post_comment", arguments={"text": "林晓路过，写得真好"}),  # copy: voice
                say("Not posted."), cards="no")
    assert len(done.cards) == 1 and len(done.asked("reviewer")) == 1
    assert not log.exists()
