"""What a scheduled task says goes to the person's phone too (mibo/system/phone.py), by each messaging service as its
documentation asks, whole or as its title alone. A task made in the chat while a phone is set goes there unless they
say no, one made before is added in the chat or by its menu, and the reply's row and the question that makes one say so.
A message the service does not take is tried again where a later try may do, then said in the chat once. A question that
waits while nobody is at the computer is announced, with nothing to answer it by."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from types import SimpleNamespace

import httpx
import pytest
from harness.folders import Profile
from harness.model import call, reading, say
from harness.phones import ADDRESSES, ANNA, GROUP, TOKEN, TOPIC
from harness.wait import until, until_async

from mibo.safety import cardwait
from mibo.safety.acting import Modes
from mibo.store import secretstore
from mibo.system import activity, phone
from mibo.text import i18n
from mibo.text.channels import PRIVATE_CHAT

FARES = {"title": "Fares", "kind": "task", "request": "Look up the fares", "rule": {"repeat": "daily", "time": "08:00"}}
PILL = {"title": "Pill", "kind": "remind", "request": "Take the pill", "rule": {"repeat": "daily", "time": "08:00"}}
FOUND = "**To Lisbon**: 2,199, on [the airline's page](https://fares.example/lis?d=1)."


def _words(key: str, **slots) -> str:
    return i18n.t(key, "en", **slots)


def set_up(app, phones, service: str = "ntfy") -> dict:
    """The phone set as Settings sets it; its test message is taken off the stand-in."""
    answer = app.post("/api/phone", {"service": service, "address": ADDRESSES[service]})
    assert answer.status_code == 200, answer.text
    phones.taken.clear()
    return answer.json()


def _task(app, title: str) -> dict:
    return next(t for t in app.get("/api/schedule").json()["tasks"] if t["title"] == title)


def _run(app, fields: dict, *rounds) -> dict:
    """The task `fields` made and run now, its run over."""
    app.post("/api/schedule", {"action": "create", "fields": fields})
    task = _task(app, fields["title"])
    app.model.script(*rounds)
    app.post("/api/schedule", {"action": "run", "id": task["id"]})
    return until(lambda: _task(app, fields["title"])["runs"], 30, 0.05, "the run")[0]


@pytest.mark.parametrize(("service", "host", "body"), [
    ("ntfy", "ntfy.sh", lambda text: {"topic": TOPIC, "title": "Fares", "message": text}),
    ("telegram", "api.telegram.org", lambda text: {"chat_id": "4711", "text": f"Fares\n{text}",
                                                   "link_preview_options": {"is_disabled": True}}),
    ("wecom", "qyapi.weixin.qq.com", lambda text: {"msgtype": "text", "text": {"content": f"Fares\n{text}"}}),
    ("feishu", "open.feishu.cn", lambda text: {"msg_type": "text", "content": {"text": f"Fares\n{text}"}})])
def test_a_result_goes_to_the_phone_as_each_service_takes_it(app, phones, service, host, body):
    set_up(app, phones, service)
    _run(app, {**FARES, "phone": True}, say(FOUND))
    ((to, _title, _text, sent),) = until(lambda: phones.taken, 10, 0.05, "the message")
    assert (to, sent) == (host, body("To Lisbon: 2,199, on the airline's page."))


def test_a_reminder_goes_to_the_phone_at_its_time_and_a_task_that_does_not_is_told_here_alone(app, phones):
    set_up(app, phones)
    _run(app, PILL)
    _run(app, {**PILL, "title": "Water", "request": "Drink some water", "phone": True})
    assert [one[1:3] for one in until(lambda: phones.taken, 10, 0.05, "the message")] == [("Water", "Drink some water")]


def test_a_long_result_is_cut_to_what_the_service_takes(app, phones):
    set_up(app, phones, "wecom")
    _run(app, {**FARES, "phone": True}, say("票价 " * 2000))
    ((_host, _title, text, _body),) = until(lambda: phones.taken, 10, 0.05, "the message")
    assert len(text.encode()) <= 2048 and text.startswith("Fares\n票价") and text.endswith("…")


def test_a_result_is_cut_by_what_is_sent_and_not_by_the_addresses_taken_out_of_it(app, phones):
    set_up(app, phones)
    _run(app, {**FARES, "phone": True}, say(f"https://fares.example/{'x' * 60} " * 200 + "That is all."))
    ((_host, _title, text, _body),) = until(lambda: phones.taken, 10, 0.05, "the message")
    assert text.endswith("That is all.") and text.count("fares") == 200


@pytest.mark.parametrize(("said", "sent"), [
    ("(see https://www.fares.example/lis?d=1).", "(see fares|.example)."),
    ("Fares: fares.com/lis, trains.co.uk/a; both open", "Fares: fares|.com, trains|.co|.uk; both open"),
    ("由https://票价.cn/lis?d=1提供", "由票价|.cn提供"),
    # What is no address stays as it was written.
    ("node.js/npm, 1.iPhone/iPad", "node|.js/npm, 1|.iPhone/iPad"),
    ("e.g. 3.14 on 2026.12.24 with v1.2.3... done?", "e.g. 3.14 on 2026.12.24 with v1.2.3... done?")])
def test_an_address_becomes_its_sites_name_and_the_words_around_it_stay(said, sent):
    assert phone.plain(said).replace("\u200a", "|") == sent


def test_with_the_title_alone_nothing_of_the_result_is_sent(app, phones):
    set_up(app, phones)
    assert app.post("/api/phone", {"titles": True}).json()["titles"] is True
    _run(app, {**FARES, "phone": True}, say(FOUND))
    ((_host, title, text, body),) = until(lambda: phones.taken, 10, 0.05, "the message")
    assert (title, text) == ("Fares", _words("lines.phoneTitleOnly")) and "Lisbon" not in json.dumps(body)


# ---- a task's own choice

def _made(turn, message: str, **more):
    return turn(message, [call("schedule_create", **FARES, when="every day at 8", **more)], say("Done."))


def _row(done) -> dict:
    return next(entry["schedule"][0] for entry in done.entries if entry.get("schedule"))


def test_a_task_made_while_a_phone_is_set_goes_there_unless_they_say_no(app, phones, turn):
    done = _made(turn, "Look up the fares every day at 8")
    # No phone yet: the row and the character say nothing of one.
    assert not _row(done)["phone"] and "phone" not in done.result_of(done.calls()[0]["id"])
    assert not _task(app, "Fares")["phone"]
    set_up(app, phones)
    done = turn("And the trains at 9", [call("schedule_create", **{**FARES, "title": "Trains"}, when="at 9")], say("Done."))
    assert _row(done)["phone"] and "goes to their phone" in done.result_of(done.calls()[0]["id"])
    assert _task(app, "Trains")["phone"]
    done = turn("And the buses at 9, only here on the computer",
                [call("schedule_create", **{**FARES, "title": "Buses"}, when="at 9", phone=False)], say("Done."))
    assert not _row(done)["phone"] and not _task(app, "Buses")["phone"]


def test_a_task_asked_for_on_the_phone_before_one_is_set_says_where_it_is_set_and_goes_there_from_then_on(app, phones, turn):
    done = _made(turn, "Look up the fares every day at 8, on my phone too", phone=True)
    said = done.result_of(done.calls()[0]["id"])
    assert "No phone is set up" in said and _words("setup_device.phoneTitle") in said and not _row(done)["phone"]
    set_up(app, phones)
    app.model.script(say("2,199."))
    app.post("/api/schedule", {"action": "run", "id": _task(app, "Fares")["id"]})
    assert until(lambda: phones.taken, 10, 0.05, "the message")[0][1:3] == ("Fares", "2,199.")


def test_a_task_is_added_and_taken_off_in_the_chat_and_by_its_menu(app, phones, turn):
    app.post("/api/schedule", {"action": "create", "fields": FARES})
    set_up(app, phones)
    ident = _task(app, "Fares")["id"]
    done = turn("Send the fares to my phone as well", [call("schedule_edit", id=ident, action="update", phone=True)],
                say("Done."))
    assert "goes to their phone" in done.result_of(done.calls()[0]["id"]) and _task(app, "Fares")["phone"]
    # The choice is the task's alone: when it runs is as it was.
    assert _task(app, "Fares")["rule"] == FARES["rule"] and _task(app, "Fares")["active"]
    done = turn("What tasks do I have?", [call("schedule_list")], say("One."))
    assert "also to their phone" in done.result_of(done.calls()[0]["id"])
    (task,) = app.post("/api/schedule", {"action": "phone", "id": ident, "on": False}).json()["tasks"]
    assert task["phone"] is False


def test_the_question_that_makes_a_task_says_that_it_goes_to_the_phone(app, phones, turn):
    set_up(app, phones)
    often = {**FARES, "rule": {"repeat": "every", "minutes": 30}}
    done = turn("Look up the fares every half hour", [call("schedule_create", **often, when="every half hour")],
                say("Done."), cards="yes")
    assert f" · {_words('schedulechat.phone')}\n" in done.questions[0]["text"]


# ---- set in Settings

def test_an_address_is_kept_once_its_test_message_was_taken_and_is_never_told_again(app, phones):
    answer = app.post("/api/phone", {"service": "ntfy", "address": f" {TOPIC} "})
    assert answer.json() == {"service": "ntfy", "to": "", "titles": False}
    assert [one[1:3] for one in phones.taken] == [("Mibo", _words("lines.phoneTest"))]
    assert app.get("/api/phone").json() == answer.json()
    assert app.post("/api/phone", {"test": True}).status_code == 200 and len(phones.taken) == 2
    # Only the credential store has it.
    assert TOPIC in secretstore.get(app.home, phone.KEY)
    assert app.post("/api/phone", {"service": ""}).json()["service"] == "" and secretstore.get(app.home, phone.KEY) == ""


def test_a_telegram_bot_writes_to_the_one_person_who_wrote_to_it_and_says_who_that_is(app, phones):
    phones.wrote = [ANNA, {"message": {**ANNA["message"], "text": "hello"}}, GROUP]
    assert set_up(app, phones, "telegram")["to"] == "Anna @anna_b"
    phones.wrote = [GROUP]
    refused = app.post("/api/phone", {"service": "telegram", "address": TOKEN})
    assert (refused.status_code, refused.json()["error"]) == (400, "phone_no_chat")
    # What was set before stays.
    assert app.get("/api/phone").json()["to"] == "Anna @anna_b"


def _wrote(ident: int, name: str, text: str) -> dict:
    return {"message": {"chat": {"id": ident, "type": "private", "first_name": "Anna", "username": name}, "text": text}}


def test_of_several_who_wrote_to_the_bot_it_writes_to_the_one_who_sends_the_code_shown_in_settings(app, phones):
    # Anyone who knows its name may write to a bot, under any name, after its owner did.
    phones.wrote = [ANNA, _wrote(666, "anna_b_", "/start")]
    refused = app.post("/api/phone", {"service": "telegram", "address": TOKEN})
    assert (refused.status_code, refused.json()["error"]) == (400, "phone_many")
    assert app.get("/api/phone").json()["service"] == "" and phones.taken == []
    code = refused.json()["slots"]["said"]
    assert len(code) == 6 and code.isdigit() and code in _words("setup_device.errors.phone_many", said=code)
    # Another number is not it, and the code is the same at the next try.
    phones.wrote += [_wrote(666, "anna_b_", f"{(int(code) + 1) % 1_000_000:06d}")]
    assert app.post("/api/phone", {"service": "telegram", "address": TOKEN}).json()["slots"]["said"] == code
    phones.wrote += [_wrote(4711, "anna_b", f"{code} "), _wrote(666, "anna_b_", "hello")]
    assert app.post("/api/phone", {"service": "telegram", "address": TOKEN}).json()["to"] == "Anna @anna_b"
    assert phones.taken[-1][3]["chat_id"] == "4711"


@pytest.mark.parametrize(("service", "address", "error", "said"), [
    ("ntfy", "two words", "phone_invalid", ""),
    ("ntfy", "http://ntfy.example/topic", "phone_invalid", ""),
    ("ntfy", "https://[::1/topic", "phone_invalid", ""),
    ("telegram", "not a token", "phone_invalid", ""),
    ("telegram", "110201543:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "phone_refused", "Unauthorized"),
    ("wecom", "https://qyapi.weixin.qq.com.evil.example/cgi-bin/webhook/send?key=a", "phone_invalid", ""),
    ("feishu", "https://open.feishu.cn/open-apis/bot/v2/hook/a/../../b", "phone_invalid", ""),
    ("sms", "+1 555 0100", "phone_invalid", "")])
def test_an_address_that_is_not_the_services_or_is_turned_down_is_not_kept(app, phones, service, address, error, said):
    refused = app.post("/api/phone", {"service": service, "address": address})
    assert (refused.status_code, refused.json()["error"]) == (400, error)
    assert refused.json().get("slots", {}).get("said", "") == said
    assert app.get("/api/phone").json()["service"] == "" and phones.taken == []


# ---- a message that is not taken

def _notices(app) -> list[str]:
    return [m["text"] for m in app.get("/api/chat/history").json()["messages"] if (m.get("task") or {}).get("notice")]


def test_a_busy_service_is_tried_again_and_a_message_it_never_takes_is_said_in_the_chat_once(app, phones):
    set_up(app, phones, "feishu")
    busy = (200, {"code": 11232, "msg": "frequency limited"})
    phones.answers = [busy, (503, {})]
    _run(app, {**PILL, "phone": True})
    assert until(lambda: phones.taken, 10, 0.05, "the message at the third try")[0][2] == "Pill\nTake the pill"
    assert _notices(app) == []
    gone = (200, {"code": 19001, "msg": "param invalid: incoming webhook access token invalid"})
    for title in ("Water", "Walk"):
        phones.answers = [gone]
        _run(app, {**PILL, "title": title, "phone": True})
        # Turned down for good, it is not asked again.
        until(lambda: not phones.answers and app.workspace.schedule.unsent, 10, 0.05, "the message turned down")
    (line,) = until(lambda: _notices(app), 10, 0.05, "the line in the chat")
    assert line == _words("panels.schedule.lines.unsent", title="Water", why=_words(
        "setup_device.errors.phone_refused", said=gone[1]["msg"]))
    # One that goes again ends it, so the next that does not is said.
    _run(app, {**PILL, "title": "Bread", "phone": True})
    until(lambda: len(phones.taken) == 2 and not app.workspace.schedule.unsent, 10, 0.05, "the message that went")
    phones.answers = [gone]
    _run(app, {**PILL, "title": "Milk", "phone": True})
    until(lambda: len(_notices(app)) == 2, 10, 0.05, "the second line")
    # So is the first that a phone set since does not get.
    set_up(app, phones, "feishu")
    phones.answers = [gone]
    _run(app, {**PILL, "title": "Tea", "phone": True})
    until(lambda: len(_notices(app)) == 3, 10, 0.05, "the third line")


async def test_a_message_whose_answer_never_came_is_not_sent_twice(tmp_path, phones, monkeypatch):
    phone.keep(tmp_path, {"service": "ntfy", "address": TOPIC})
    monkeypatch.setattr(phone, "TIMEOUT_S", 0.5)
    began, real = [], phones._message

    def slow(path: str, body: dict):
        began.append(body["title"])
        time.sleep(1.2)
        return real(path, body)
    monkeypatch.setattr(phones, "_message", slow)
    with pytest.raises(phone.Unsent, match="phone_unreached"):
        await phone.tell(tmp_path, "Pill", "Take the pill", "en")
    assert began == ["Pill"]


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError])
async def test_a_message_that_never_left_is_tried_again(tmp_path, phones, monkeypatch, error):
    phone.keep(tmp_path, {"service": "ntfy", "address": TOPIC})
    failures, real = [error("no way there")], httpx.AsyncClient.post

    async def post(client, url, **more):
        if failures:
            raise failures.pop()
        return await real(client, url, **more)
    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    await phone.tell(tmp_path, "Pill", "Take the pill", "en")
    assert [one[1:3] for one in phones.taken] == [("Pill", "Take the pill")]


# ---- a question that waits

@pytest.fixture
def desktop_run(app, phones, tmp_path, monkeypatch):
    """A scheduled run whose step is a question (tests/layers/chat/test_scheduled_run_questions.py), the phone set and
    the wait before it is told of it cut short."""
    set_up(app, phones)
    monkeypatch.setattr(phone, "AWAY_S", 0.4)

    def start() -> dict:
        person = Profile(tmp_path / "profile", monkeypatch)
        Modes(app.workspace.desktop).set("off")
        app.post("/api/schedule", {"action": "create", "fields": FARES})
        app.model.script(call("list_files", path=str(person.root / "Desktop")), say("Done."))
        app.post("/api/schedule", {"action": "run", "id": _task(app, "Fares")["id"]})
        (question,) = until(lambda: [m for m in app.get("/api/chat/history").json()["messages"] if m.get("ask")], 30, 0.02,
                            "the question")
        return question

    def finish(question: dict) -> None:
        app.model.script(reading(True), purpose="answer")
        app.post("/api/confirm", {"id": question["ask"]["id"], "text": "OK"}, own_page=True)
        until(lambda: _task(app, "Fares")["runs"], 30, 0.05, "the run")
    return start, finish


def test_a_question_nobody_is_there_for_is_announced_once_with_nothing_to_answer_it_by(app, phones, desktop_run, monkeypatch):
    monkeypatch.setattr(activity, "idle", lambda: 3600.0)
    start, finish = desktop_run
    question = start()
    ((_host, title, text, body),) = until(lambda: phones.taken, 10, 0.05, "the announcement")
    assert title == _words("lines.phoneAsks") and text and "http" not in text
    # A topic, a title and words: no button, no address to open, nothing that comes back.
    assert set(body) == {"topic", "title", "message"} and question["ask"]["id"] not in json.dumps(body)
    finish(question)
    # The task itself was not sent to the phone, and the question only once.
    assert len(phones.taken) == 1


@pytest.mark.skipif(sys.platform.startswith("linux"), reason="Linux tells no idle time, so a question left long enough is announced")
def test_a_question_is_not_announced_while_someone_is_at_the_computer(app, phones, desktop_run, monkeypatch):
    idle, asked = [0.0], []
    monkeypatch.setattr(activity, "idle", lambda: asked.append(idle[0]) or idle[0])
    start, finish = desktop_run
    question = start()
    until(lambda: len(asked) > 3, 10, 0.05, "the looks at who is there")
    assert phones.taken == []
    idle[0] = 3600.0
    until(lambda: phones.taken, 10, 0.05, "the announcement once they left")
    finish(question)


def _home(folder) -> SimpleNamespace:
    """The app's home at `folder`, no chat of which hides anything."""
    return SimpleNamespace(home=folder, room_of=lambda conversation: None)


async def test_a_question_answered_in_time_is_not_announced(tmp_path, phones, monkeypatch):
    phone.keep(tmp_path, {"service": "ntfy", "address": TOPIC})
    monkeypatch.setattr(phone, "AWAY_S", 0.2)
    monkeypatch.setattr(activity, "idle", lambda: 3600.0)
    async with phone.told_when_away(_home(tmp_path), "Post it?", "en", "main"):
        await asyncio.sleep(0)
    await asyncio.sleep(0.4)
    assert phones.taken == []
    async with phone.told_when_away(_home(tmp_path), "Post it?", "en", "main"):
        await until_async(lambda: phones.taken, step=0.02, what="the announcement")
    assert phones.taken[0][1:3] == (_words("lines.phoneAsks"), "Post it?")


async def test_of_a_temporary_chat_no_more_is_told_than_that_a_question_waits(tmp_path, phones, monkeypatch):
    phone.keep(tmp_path, {"service": "ntfy", "address": TOPIC})
    monkeypatch.setattr(phone, "AWAY_S", 0.05)
    monkeypatch.setattr(activity, "idle", lambda: 3600.0)
    async with phone.told_when_away(_home(tmp_path), "Write to Dr. Lee?", "en", f"{PRIVATE_CHAT}1"):
        await until_async(lambda: phones.taken, step=0.02, what="the announcement")
    ((_host, title, text, body),) = phones.taken
    assert (title, text) == (_words("lines.phoneAsks"), _words("lines.phoneTitleOnly")) and "Lee" not in json.dumps(body)


async def test_with_no_phone_set_nobody_looks_who_is_at_the_computer(tmp_path, phones, monkeypatch):
    looked = []
    monkeypatch.setattr(phone, "AWAY_S", 0.05)
    monkeypatch.setattr(activity, "idle", lambda: looked.append(1) or 0.0)
    async with phone.told_when_away(_home(tmp_path), "Post it?", "en", "main"):
        await asyncio.sleep(0.4)
    assert looked == [] and phones.taken == []


def test_a_question_waits_long_enough_to_be_announced():
    assert phone.AWAY_S < cardwait.WAIT_S
