"""A file of the home that another program holds as the app reads it (antivirus, a backup, a sync program) is no empty
file: the reminders wait for it, and nothing saved then replaces what it holds."""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from harness.app import App
from harness.model import say
from harness.turn import run_turn
from harness.wait import until_async

from mibo import updates
from mibo.app import welcome
from mibo.connectors import mcp_hub, mcp_tools
from mibo.desk.kind import Kinds
from mibo.engine import kepthelpers
from mibo.engine import schedule as sd
from mibo.engine.character import Character, NotReady
from mibo.engine.dm import CHAT_DOING_FILE
from mibo.feed import foryou, labels, profile, remarks, today
from mibo.feed.sources import judge
from mibo.model import abilities, spend, usage
from mibo.panels import desk, schedule
from mibo.panels import remarks as remarks_panel
from mibo.safety import acting, crossing, given, rules
from mibo.shell import guards, library
from mibo.skills import store as skills
from mibo.store import appfiles, secretstore, settingsfile, storage
from mibo.text import channels
from mibo.web import sites
from mibo.window import autostart

TASK = {"id": "t1", "title": "喝水", "kind": "remind", "request": "该喝水了", "active": True,  # copy: voice
        "rule": {"repeat": "daily", "time": "08:00"}, "made": {}, "runs": []}


@pytest.fixture
def held(monkeypatch):
    """The names or whole paths of the files another program holds, as Windows answers a read of one while it does."""
    names, real = set(), Path.read_text

    def reading(path, *args, **kwargs):
        if path.name in names or str(path) in names:
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reading)
    monkeypatch.setattr(storage.time, "sleep", lambda seconds: None)
    return names


@pytest.mark.parametrize("name", ["person.json", "recent.json"])
@pytest.mark.parametrize("reads", [3, 10**6], ids=["for a moment", "for long"])
def test_the_app_opens_while_what_it_remembers_is_held_and_loses_none_of_it(app, monkeypatch, name, reads):
    run_turn(app, "My cat is called Miso", say("Noted."))
    left, real = [reads], Path.read_bytes

    def reading(path):
        if path.name == name and left[0]:
            left[0] -= 1
            raise PermissionError(13, "in use")
        return real(path)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    app.close()
    monkeypatch.setattr(Path, "read_bytes", reading)
    again = App(app.home, app.model, LLM_MAX_RETRIES="0").open()
    try:
        left[0] = 0
        done = run_turn(again, "What is my cat called?", say("Miso."))
        assert "My cat is called Miso" in json.dumps(done.asked()[0]) and done.reply == "Miso."
    finally:
        again.close()


async def test_the_reminders_stay_and_are_read_once_the_file_is_free(tmp_path, held, monkeypatch, capsys):
    file = tmp_path / "desktop" / sd.FILE
    storage.atomic_write_text(file, json.dumps({"tasks": [TASK]}))
    passes = []

    async def woken(event, seconds):
        passes.append(seconds)
        await asyncio.sleep(0)
    monkeypatch.setattr(schedule, "woken", woken)
    held.add(sd.FILE)
    board = schedule.Board(SimpleNamespace(home=tmp_path.parent, _runtime=lambda: tmp_path, closed=False,
                                           config=lambda: {"AGENT_LANG": "zh"}, _main=SimpleNamespace(history=[])))
    loop = asyncio.create_task(board.loop())
    try:
        await until_async(lambda: len(passes) > 2)
        assert board.store is None
        held.clear()
        await until_async(lambda: board.store is not None and board.store.data.get("zone"))
    finally:
        loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop
    assert [t["id"] for t in json.loads(file.read_text(encoding="utf-8"))["tasks"]] == ["t1"]


def test_an_agent_made_or_a_setting_saved_then_is_refused_and_replaces_nothing(tmp_path, held):
    kepthelpers.make(tmp_path, "Flights", "Find cheap flights", True, 1.0)
    appfiles.save_app_settings(tmp_path, toured=True)
    held.update({kepthelpers.FILE, "app.json"})
    with pytest.raises(PermissionError):
        kepthelpers.make(tmp_path, "Weekly report", "Write it", True, 2.0)
    with pytest.raises(PermissionError):
        appfiles.save_app_settings(tmp_path, pet="mibo")
    # The start asks again at the next one, and goes on.
    welcome.settle_keeping(tmp_path)
    held.clear()
    assert [h["name"] for h in kepthelpers.load(tmp_path)["kept"]] == ["Flights"]
    assert appfiles.app_settings(tmp_path) == {"toured": True}
    welcome.settle_keeping(tmp_path)
    assert appfiles.app_settings(tmp_path) == {"toured": True, foryou.SWITCH: True}


GRANTS = {"command": "uvx", "args": ["notes"]}
SHORE = "https://shore.example/tides"


@pytest.mark.parametrize("name, first, then, kept", [
    (sites.FILE, lambda home: sites._change(home, "a.example", lambda card: card.update(home="https://a.example/")),
     lambda home: sites._change(home, "b.example", lambda card: card.update(home="https://b.example/")),
     lambda home: sites.load(home) == {"a.example": {"home": "https://a.example/"}}),
    (mcp_tools.GRANTS_FILE, lambda home: mcp_tools.Grants(home).allow_start("notes", GRANTS),
     lambda home: mcp_tools.Grants(home).allow_start("mail", GRANTS),
     lambda home: list(mcp_tools.Grants(home).read()["start"]) == ["notes"]),
    (skills.RECORDS, lambda home: skills.set_on(home, "weekly-report", False),
     lambda home: skills.set_on(home, "research-brief", False),
     lambda home: skills.records(home)["off"] == ["weekly-report"]),
    (remarks.FILE, lambda home: remarks.save(home, on=False, ignore=["Bank"]),
     lambda home: remarks.save(home, count=1),
     lambda home: (remarks.load(home)["on"], remarks.load(home)["ignore"]) == (False, ["Bank"])),
    (settingsfile.FILE, lambda home: settingsfile.write(home, {"PERSONA_NAME": "Ann"}),
     lambda home: settingsfile.write(home, {"AGENT_LANG": "de"}),
     lambda home: settingsfile.values(home) == {"PERSONA_NAME": "Ann"}),
    (spend.FILE, lambda home: spend.set_limit(home, {"kind": "tokens", "value": 9}),
     lambda home: spend.tell(home, "near"),
     lambda home: spend.limit_of(home) == {"kind": "tokens", "value": 9.0}),
    (abilities.FILE, lambda home: abilities.add_recent(home, "https://api.here.example/v1", "one"),
     lambda home: abilities.add_recent(home, "https://api.here.example/v1", "two"),
     lambda home: list(appfiles.read_json(home / abilities.FILE)["recent"].values()) == [["one"]]),
    (profile.FILE, lambda home: profile.dislike(home, "horoscopes", "topic", 1.0),
     lambda home: profile.like(home, "kites", 2.0),
     lambda home: profile.avoided(home) == ["horoscopes"] and not profile.load(home, False)["likes"]),
    ("state.json", lambda home: updates._save(home, signed=True), lambda home: updates._save(home, pending=None),
     lambda home: updates._state(home) == {"signed": True}),
    (skills.RECORDS, lambda home: skills.set_on(home, "weekly-report", False),
     lambda home: skills.write(home, "Tide notes", "Notes on the tides.", "Read the table."),
     lambda home: (skills.records(home), skills._folders(skills.skills_dir(home))) == ({"off": ["weekly-report"]}, [])),
    (rules.DESK, lambda home: storage.atomic_write_text(home / rules.DESK, json.dumps({"block": ["bank"]})),
     lambda home: rules.Rules(home).rows(),
     lambda home: [(row["key"], row["decision"]) for row in rules.Rules(home).rows()] == [("bank", "deny")]),
    (today.LOOKUP_FILE.name, lambda home: today._save_lookups(home, {"queue": [{"w": "tide pools"}], "done": []}),
     lambda home: today.forget_lookups(home, re.compile("tide")),
     lambda home: today.forget_lookups(home, re.compile("tide")) == ["tide pools"]),
    (profile.CALLS_FILE, lambda home: profile.count(home, "judge", 5, 1, 0.0), lambda home: judge._claim(home, 1.0),
     lambda home: list(profile.calls(home).values()) == [{"judge": {"calls": 1, "input": 5, "output": 1}}]),
    (profile.CALLS_FILE, lambda home: profile.count(home, "label", 5, 1, 0.0), lambda home: labels._claim(home, 1.0),
     lambda home: list(profile.calls(home).values()) == [{"label": {"calls": 1, "input": 5, "output": 1}}]),
], ids=["a site's card", "a server's start", "a skill's switch",
        "the remarks' switch", "the settings", "the monthly limit", "the models used", "what they do not want",
        "a signed release was installed", "a skill they wrote", "a rule of an earlier version", "the words to look up",
        "a judgement asked for", "labels asked for"])
def test_what_they_answered_before_stays_when_another_answer_is_kept(tmp_path, held, name, first, then, kept):
    first(tmp_path)
    held.add(name)
    with pytest.raises(PermissionError):
        then(tmp_path)
    held.clear()
    assert kept(tmp_path)


def test_counts_and_kinds_go_on_and_are_not_written_over(tmp_path, held):
    # What goes on beside a reply costs it nothing: one count or kind is left out.
    skills.used(tmp_path, "weekly-report")
    profile.count(tmp_path, "judge", 10, 5, 1.0)
    kinds = Kinds(tmp_path, None)
    storage.atomic_write_text(kinds.path, json.dumps({"kinds": {"a.exe": {"stamp": [1], "kind": "mail"}}}))

    async def asked(exe, start) -> str:
        return "other"
    kinds._asked = asked
    held.update({skills.USES, profile.CALLS_FILE, kinds.path.name})
    skills.used(tmp_path, "weekly-report")
    profile.count(tmp_path, "judge", 10, 5, 1.0)
    assert kinds._read("b.exe", "b.exe", [1]) == "other"
    held.clear()
    assert skills.records(tmp_path, skills.USES) == {"weekly-report": 1}
    assert [month["judge"]["calls"] for month in profile.calls(tmp_path).values()] == [1]
    assert list(kinds._kept()) == ["a.exe"]


def test_the_use_counted_before_joins_the_tally_once_the_file_is_free(tmp_path, held):
    file, tokens = tmp_path / usage.USAGE_FILE, {"prompt_tokens": 5}
    book = usage.UsageBook(file)
    book.add("m", tokens, 1.0, "reply")
    book.flush(1.0)
    held.add(usage.USAGE_FILE)
    storage._known.clear()
    book = usage.UsageBook(file)
    book.add("m", tokens, 2.0, "reply")
    book.flush(2.0)
    held.clear()
    assert usage.load(file)[usage.day_of(1.0)]["m"]["calls"] == 1
    book.flush(3.0)
    row = usage.load(file)[usage.day_of(1.0)]["m"]
    assert (row["calls"], row["prompt_tokens"], row["purposes"]) == (2, 10, {"reply": 2})


def test_the_addresses_given_before_join_the_ones_given_since(tmp_path, held):
    given.Given(tmp_path).took("c1", [SHORE])
    held.add(given.FILE)
    store = given.Given(tmp_path)
    store.took("c1", ["https://shore.example/pools"])
    store.mark("c2")
    # Not known to be free of outside material, and nothing is taken for given that is not known to be.
    assert store.steered("c1") and not store.has("c1", SHORE)
    with pytest.raises(PermissionError):
        store.forget("c1")
    held.clear()
    assert store.has("c1", SHORE) and not store.steered("c1") and store.steered("c2")
    later = given.Given(tmp_path)
    assert later.has("c1", SHORE) and later.has("c1", "https://shore.example/pools") and later.steered("c2")


def test_no_key_goes_to_a_default_address_and_the_character_waits_for_its_settings(tmp_path, held):
    settingsfile.write(tmp_path, {"LLM_BASE_URL": "https://api.here.example/v1", "LLM_MODEL": "one", "LLM_API_KEY": "k-1"})
    held.add(settingsfile.FILE)
    storage._known.clear()
    assert secretstore.get(tmp_path, "LLM_API_KEY") == "k-1"
    assert settingsfile.values(tmp_path) == {}
    character = Character(tmp_path, lambda: tmp_path / "runtime")

    async def asked():
        return await character._ready()
    character._build()
    with pytest.raises(NotReady):
        asyncio.run(asked())
    # The next turn builds it again.
    assert character._stale
    held.clear()
    assert settingsfile.values(tmp_path)["LLM_BASE_URL"] == "https://api.here.example/v1"
    # Held once more, the settings stand as they were last read or written.
    settingsfile.write(tmp_path, {"LLM_MODEL": "two"})
    held.add(settingsfile.FILE)
    assert settingsfile.values(tmp_path)["LLM_MODEL"] == "two"


async def test_the_connectors_start_once_their_list_is_free(tmp_path, held, monkeypatch):
    async def keep(hub, runner) -> None:
        pass
    monkeypatch.setattr(mcp_hub.Hub, "_keep", keep)
    storage.atomic_write_text(mcp_tools.config_path(tmp_path), json.dumps({"mcpServers": {"notes": GRANTS}}))
    held.add(mcp_tools.CONFIG_FILE)
    hub = mcp_hub.Hub(SimpleNamespace(home=tmp_path))
    hub.reconcile()
    assert not hub.runners
    held.clear()
    hub.reconcile()
    held.add(mcp_tools.CONFIG_FILE)
    hub.reconcile(force=True)
    assert list(hub.runners) == ["notes"]


def test_a_kept_key_never_goes_to_the_address_a_backup_brings(tmp_path, held, monkeypatch):
    home, real = tmp_path / "home", desk._swap
    settingsfile.write(home, {"LLM_BASE_URL": "https://api.then.example/v1"})
    archive = desk.write(home, tmp_path / "out", False)
    settingsfile.write(home, {"LLM_BASE_URL": "https://api.here.example/v1", "LLM_API_KEY": "k-1"})

    def swapped(*args) -> None:
        real(*args)
        held.add(str(home / settingsfile.FILE))
    monkeypatch.setattr(desk, "_swap", swapped)
    assert desk._restore(home, archive) == "desk_restore_undone"
    # Held still, no backup is made either: it might hold a key typed into the file.
    with pytest.raises(ValueError, match="desk_backup_failed"):
        desk.write(home, tmp_path / "out", False)
    held.clear()
    assert settingsfile.values(home)["LLM_BASE_URL"] == "https://api.here.example/v1"


async def test_no_window_is_looked_at_while_the_programs_never_looked_at_are_not_known(tmp_path, held, monkeypatch, capsys):
    remarks.save(tmp_path, on=True, ignore=["Bank"])
    looked, passes = [], []

    async def waited() -> None:
        passes.append(1)
    monkeypatch.setattr(remarks_panel.remarks, "EVERY_S", 0)
    monkeypatch.setattr(remarks_panel.quiet, "wait", waited)
    monkeypatch.setattr(remarks_panel.activity, "sense", lambda ignore: looked.append(ignore) or ("", False, 0.0))
    monkeypatch.setattr(remarks_panel.remarks.Pace, "see", lambda *args: None)
    monkeypatch.setattr(remarks_panel.remarks.Pace, "due", lambda *args: None)
    held.add(remarks.FILE)
    storage._known.clear()
    panel = remarks_panel.Remarks(SimpleNamespace(runtime=lambda: tmp_path, closed=False))
    panel.heard = lambda: True
    loop = asyncio.create_task(panel.loop())
    try:
        await until_async(lambda: len(passes) > 2)
        assert looked == []
        held.clear()
        await until_async(lambda: looked)
        assert looked[0] == ["Bank"]
    finally:
        loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop


def test_what_a_turn_has_read_is_not_taken_for_nothing_while_its_record_is_held(tmp_path, held):
    workspace, doing = SimpleNamespace(home=tmp_path), tmp_path / "runtime" / "desktop" / CHAT_DOING_FILE
    storage.atomic_write_text(doing, json.dumps({"conversation": "main", "read": {crossing.OUTSIDE: ["a page"]}}))
    assert crossing.code_outside(crossing.turn_read(workspace))
    held.add(doing.name)
    with pytest.raises(PermissionError):
        crossing.turn_read(workspace)


def test_a_message_is_answered_while_the_apps_files_are_held(app, turn, held):
    desktop = app.home / "runtime" / "desktop"
    acting.Modes(desktop).set("read")
    storage.atomic_write_text(desktop / given.FILE, "{}")
    storage._known.clear()
    settingsfile.values(app.home)
    held.update({acting.FILE, given.FILE, settingsfile.FILE, "app.json", spend.FILE, usage.USAGE_FILE,
                 profile.FILE, abilities.FILE, rules.FILE})
    assert turn("How deep are tide pools?", say("Knee-deep, mostly.")).reply == "Knee-deep, mostly."


@pytest.fixture
def busy(monkeypatch):
    """The names of the files Windows refuses at two reads each, as it does for the instant in which one is replaced."""
    names, real = [], Path.read_text

    def reading(path, *args, **kwargs):
        if path.name in names:
            names.remove(path.name)
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reading)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    return lambda *held: names.extend(held * 2)


def test_a_file_read_as_it_is_replaced_is_read_once_it_is_there_again(tmp_path, busy):
    settingsfile.write(tmp_path, {"LLM_MODEL": "kept"})
    appfiles.save_app_settings(tmp_path, toured=True)
    acting.Modes(tmp_path).set("read")
    book = usage.UsageBook(tmp_path / usage.USAGE_FILE)
    book.add("m", {"prompt_tokens": 5}, 1.0)
    book.flush(1.0)
    abilities.add_recent(tmp_path, "https://api.here.example/v1", "one")
    storage._known.clear()
    busy(settingsfile.FILE, "app.json", acting.FILE, usage.USAGE_FILE, abilities.FILE)
    assert settingsfile.values(tmp_path)["LLM_MODEL"] == "kept"
    assert appfiles.app_settings(tmp_path) == {"toured": True}
    assert acting.Modes(tmp_path).mode() == "read"
    assert usage.load(tmp_path / usage.USAGE_FILE) == book.days
    assert abilities.recent(tmp_path, "https://api.here.example/v1") == ["one"]


def test_a_turns_list_of_given_files_is_not_begun_anew_and_no_backup_guesses_whose_it_is(tmp_path, held):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")
    home = tmp_path / "home"
    library.keep(home, channels.PRIVATE_CHAT + "0" * 24, "t1", str(tmp_path / "a.txt"), True)
    held.add("t1.json")
    with pytest.raises(PermissionError):
        library.keep(home, channels.PRIVATE_CHAT + "0" * 24, "t1", str(tmp_path / "b.txt"), True)
    with pytest.raises(ValueError, match="desk_backup_failed"):
        desk.write(home, tmp_path / "out", False)
    held.clear()
    assert list(library.kept(home, "t1")) == ["a.txt"]


def test_start_at_sign_in_turned_off_stays_off(tmp_path, held, monkeypatch):
    asked = []
    monkeypatch.setattr(autostart, "supported", lambda: True)
    monkeypatch.setattr(autostart, "_own_suffix", lambda home: "")
    monkeypatch.setattr(autostart, "frozen", lambda: False)
    monkeypatch.setattr(autostart, "status", lambda home: "off")
    monkeypatch.setattr(autostart, "set_login", lambda home, on: asked.append(on) or "")
    appfiles.save_app_settings(tmp_path / "runtime" / "desktop", **{autostart.CHOSEN: True})
    held.add("app.json")
    autostart.first_run(tmp_path)
    assert asked == []


def test_guards_turned_off_addresses_given_and_the_mark_of_signed_releases_are_not_written_over(tmp_path, held):
    desktop = tmp_path / "runtime" / "desktop"
    desktop.mkdir(parents=True)
    keeper = guards.Keeper(tmp_path)
    keeper.write({"on": False, "places": {"C:/x": {"why": "secrets"}}})
    updates._save(tmp_path, signed=True)
    open_already = given.kept(desktop)
    open_already.took("c1", ["https://tides.example/kiel"])
    kept = {path: path.read_bytes() for path in (keeper.path, updates._state_file(tmp_path), desktop / given.FILE)}
    held.update(path.name for path in kept)
    for change in (keeper.turn_on, lambda: keeper.remove(everything=True), lambda: updates._save(tmp_path, outcome={})):
        # Of the guards' record an Unconfined, before which no command runs.
        with pytest.raises(OSError, match="in use"):
            change()
    # A turn takes the ones it has: nothing is read again for it.
    assert given.kept(desktop) is open_already
    held.clear()
    assert {path: path.read_bytes() for path in kept} == kept


def test_a_read_only_choice_holds_while_its_file_is_replaced(tmp_path, monkeypatch):
    acting.Modes(tmp_path).set("read")
    asked, real = [], Path.read_text

    def once(path, *args, **kwargs):
        asked.append(path.name)
        if len(asked) == 1:
            raise PermissionError(13, "in use")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(storage, "_WINDOWS", True)
    monkeypatch.setattr(Path, "read_text", once)
    assert acting.Modes(tmp_path).mode() == "read" and len(asked) == 2
