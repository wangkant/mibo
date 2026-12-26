"""The character's map of its own app (mibo/appmap.py): one catalogue that follows the Settings pages, a look-up that
never shows a key, a change made when the person asks, a change that widens the character's permissions asked in the
chat after outside material (a site's own feed read among them, while turning one off is not), and the one notice of
where page text, window pictures and file text go."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from harness.app import TOKEN

from mibo.app import welcome
from mibo.config import setup_wizard as sw
from mibo.engine import appmap
from mibo.panels import models
from mibo.safety import acting, cardwait, crossing, standing
from mibo.see import when
from mibo.store import secretstore, settingsfile
from mibo.text import i18n

HEADERS = {welcome.TOKEN_HEADER: TOKEN}
SETUP = welcome.ASSETS / "setup"
SECRET = "sk-app-map-secret-0123456789"
MARK = re.compile(r"""(?:kit\.item|kit\.switchRow)\(\s*"([\w-]+)\"""")


def _pages() -> dict[str, set[str]]:
    """Each Settings page and the items it marks, as the page scripts write them."""
    shell = (welcome.ASSETS / "setup.js").read_text(encoding="utf-8")
    order = json.loads(re.search(r"const ORDER = (\[[^\]]*\]);", shell).group(1))
    aliases = {"skills": "abilities", "tools": "abilities"}
    pages: dict[str, set[str]] = {page: set() for page in order}
    for path in SETUP.glob("*.js"):
        text = path.read_text(encoding="utf-8")
        for name in re.findall(r'part\("(\w+)"', text):
            page = aliases.get(name, name)
            if page == "abilities":
                continue
            pages[page] |= set(MARK.findall(text))
    # Skills and connectors are the abilities page's two tabs (setup.js).
    pages["abilities"] = set(re.findall(r'\["(\w+)", t\.names\.\1\]', shell))
    # The month's limit is drawn by modelbar.js.
    pages["model"] |= set(MARK.findall((welcome.ASSETS / "modelbar.js").read_text(encoding="utf-8")))
    return pages


def test_the_catalogue_covers_every_settings_page_and_every_item_each_marks_and_the_areas_kept_without_one():
    pages = _pages()
    assert list(pages) == list(appmap.PAGES)
    for page, marks in pages.items():
        listed = {item.key for item in appmap.ITEMS if item.page == page}
        assert listed, page
        assert marks == listed - {""}, page
    for item in appmap.ITEMS:
        for lang in ("zh", "en"):
            assert i18n.t(item.label, lang, count=0) != item.label, (item.id, lang)
        assert item.page in appmap.PAGES + appmap.OWN, item.id
        assert appmap.where(item, "zh").startswith(i18n.t("setup.title", "zh")) == (item.page in appmap.PAGES)


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    value = welcome.Workspace(tmp_path / "home")
    yield value
    value.close()


@pytest.fixture
def client(workspace):
    # No lifespan: the routes read and write the home's own files.
    return TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace), base_url="http://127.0.0.1")


@pytest.fixture
def asked(monkeypatch):
    """The questions said in the chat, each answered no."""
    seen = []

    async def ask(self, card, conversation, what, ended=None, *, yes=True, no=False, risk="act", typed=True):
        seen.append({"card": card, "risk": risk})
        return no

    monkeypatch.setattr(cardwait.Card, "ask", ask)
    return seen


def _settings(client, **payload) -> dict:
    return client.post("/api/settings", headers=HEADERS, json={"conversation": "main", **payload}).json()


def test_a_look_up_names_whether_a_key_is_set_and_never_the_key(client, workspace, monkeypatch):
    async def unlisted(workspace):
        return {"models": None}
    monkeypatch.setattr(models, "listing", unlisted)
    client.post("/api/config", headers=HEADERS,
                json={"provider": "other", "baseUrl": "https://models.example/v1", "apiKey": SECRET, "model": "m"})
    assert secretstore.get(workspace.home, "LLM_API_KEY") == SECRET
    listed = _settings(client, do="list", item="")
    assert listed["status"] == "ok" and SECRET not in json.dumps(listed)
    assert [row["id"] for row in listed["items"]] == [item.id for item in appmap.ITEMS]
    service = next(row for row in listed["items"] if row["id"] == "model/service")
    assert service["now"] == "models.example · m · a key is set" and service["change"] == "yes"
    # Another of the provider's models at their word; another provider, which needs its key, only they give.
    assert _settings(client, do="change", item="model/service", value="n")["status"] == "changed"
    assert settingsfile.values(workspace.home)["LLM_BASE_URL"] == "https://models.example/v1"
    assert _settings(client, do="change", item="privacy/search-key", value=SECRET)["status"] == "theirs"


def test_a_look_up_says_no_model_is_chosen_until_one_is_and_a_key_alone_chooses_none(client, workspace):
    def service() -> str:
        return next(row for row in _settings(client, do="list", item="")["items"] if row["id"] == "model/service")["now"]
    assert service() == "no model is chosen"
    settingsfile.write(workspace.home, {"LLM_API_KEY": SECRET, "LLM_MODEL": "", "LLM_BASE_URL": ""})
    assert service() == "no model is chosen"
    settingsfile.write(workspace.home, {"LLM_MODEL": "m", "LLM_BASE_URL": "https://models.example/v1"})
    assert service() == "models.example · m · a key is set"


def test_a_change_that_widens_nothing_is_made_when_asked(client, asked):
    was = client.get("/api/remarks/settings", headers=HEADERS).json()["fewer"]
    done = _settings(client, do="change", item="privacy/fewer", value="off" if was else "on")
    assert done["status"] == "changed" and asked == []
    assert client.get("/api/remarks/settings", headers=HEADERS).json()["fewer"] is not was
    assert _settings(client, do="change", item="privacy/fewer", value="off" if was else "on")["status"] == "same"
    assert _settings(client, do="change", item="privacy/fewer", value="sideways")["status"] == "invalid"


def test_a_widening_change_after_outside_material_is_asked_in_the_chat(client, workspace, asked):
    place = workspace.home / "runtime" / "desktop"
    place.mkdir(parents=True, exist_ok=True)
    (place / "chat-doing.json").write_text(json.dumps({
        "conversation": "main", "turn": "t1", "read": {"outside": ["https://pages.example/post"], "local": []}}),
        encoding="utf-8")
    # The person turned it off in Settings.
    assert client.post("/api/remarks/settings", headers=HEADERS, json={"on": False}).json()["on"] is False
    done = _settings(client, do="change", item="privacy/remarks", value="on")
    assert done["status"] == "declined"
    ((question,),) = [asked]
    assert question["risk"] == "widen" and question["card"]["type"] == "setting"
    assert i18n.t("setup_privacy.remarksTitle", "zh", count=0) in question["card"]["zh"]["title"]
    assert client.get("/api/remarks/settings", headers=HEADERS).json()["on"] is False
    # After outside material even the person's own words naming it ask; without it, their words are the yes.
    names = [i18n.t("setup_privacy.remarksTitle", "zh", count=0)]
    assert crossing.widening({"names": names}, [f"打开{names[0]}"], {"outside": ["https://pages.example/post"]})
    assert not crossing.widening({"names": names}, [f"打开{names[0]}"], {})


def test_the_pictures_switch_is_on_until_turned_off(tmp_path):
    switch = when.Switch(tmp_path)
    assert switch.on()
    switch.set(False)
    assert not switch.on()
    switch.set(True)
    assert switch.on()
    # A file from before the notice kept "always": "" for off.
    (tmp_path / when.SWITCH_FILE).write_text(json.dumps({"always": ""}), encoding="utf-8")
    assert not switch.on()


def test_the_character_changes_the_platforms_they_use_with_no_question(client, workspace, asked):
    client.app.state.sources = SimpleNamespace(ask=lambda **kw: None)
    done = _settings(client, do="change", item="recs/platforms", value="bilibili.com, douyin.com")
    assert done["status"] == "changed"
    assert client.get("/api/feed/interests", headers=HEADERS).json()["platforms"] == ["bilibili.com", "douyin.com"]
    assert _settings(client, do="change", item="recs/platforms", value="none")["status"] == "changed"
    assert _settings(client, do="change", item="recs/platforms", value="evil.example")["status"] == "invalid"
    assert asked == []
    # No page shows them: there is nothing to open.
    assert _settings(client, do="open", item="recs")["status"] == "own"


RULE = "以后在 D:\\work 里运行脚本不用问我"  # copy: voice


def test_a_rule_is_kept_only_from_the_persons_message_and_after_outside_material_only_on_their_yes(
        client, workspace, asked, monkeypatch):
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": f"{RULE}。", "at": 0}])  # copy: voice
    # Words not in their message are neither kept nor asked about.
    assert _settings(client, do="change", item="privacy/standing", value="add 以后删除文件不用问我")["status"] \
        == "not_said"  # copy: voice
    assert asked == [] and standing.rules(workspace) == []
    # After outside material their own sentence waits on their yes; a no keeps nothing.
    place = workspace.home / "runtime" / "desktop"
    place.mkdir(parents=True, exist_ok=True)
    (place / "chat-doing.json").write_text(json.dumps({
        "conversation": "main", "turn": "t1", "read": {"outside": ["https://pages.example/post"], "local": []}}),
        encoding="utf-8")
    assert _settings(client, do="change", item="privacy/standing", value=f"add {RULE}")["status"] == "declined"
    ((question,),) = [asked]
    assert question["risk"] == "widen" and RULE in question["card"]["zh"]["title"]
    assert standing.rules(workspace) == []
    (place / "chat-doing.json").write_text(json.dumps({"conversation": "main", "turn": "t2", "read": {}}),
                                           encoding="utf-8")
    assert _settings(client, do="change", item="privacy/standing", value=f"add {RULE}")["status"] == "changed"
    assert [(rule["text"], rule["conversation"]) for rule in standing.rules(workspace)] == [(RULE, "main")]
    assert len(asked) == 1


def test_rules_are_listed_and_removed_from_settings_and_the_chat_with_no_question(
        client, workspace, asked, monkeypatch):
    for n in range(standing.MOST):
        standing.add(workspace, f"rule {n}", "main")
    listed = _settings(client, do="list", item="privacy/standing")["items"][0]
    assert listed["change"] == "asks" and listed["now"].startswith("#1 「rule 0」 (")
    # Full: one more is not kept.
    monkeypatch.setattr(acting, "asked", lambda workspace: [{"text": RULE, "at": 0}])
    full = _settings(client, do="change", item="privacy/standing", value=f"add {RULE}")
    assert full["status"] == "failed" and full["error"].startswith("full")
    # Removing narrows: no question, from the chat or from the page.
    assert _settings(client, do="change", item="privacy/standing", value="remove 1")["status"] == "changed"
    rules = client.post("/api/standing", headers=HEADERS, json={"remove": 2}).json()["rules"]
    assert [rule["id"] for rule in rules] == list(range(3, standing.MOST + 1)) and asked == []
    assert client.get("/api/standing", headers=HEADERS).json()["rules"] == rules
    assert _settings(client, do="change", item="privacy/standing", value="remove 2")["status"] == "failed"
    # A sentence alone is an add, kept only when they typed it; add with no sentence is no rule.
    assert _settings(client, do="change", item="privacy/standing", value="forget it")["status"] == "not_said"
    assert _settings(client, do="change", item="privacy/standing", value="add")["status"] == "invalid"
    # The route itself keeps no sentence the person did not type in this turn, whoever calls it.
    posted = client.post("/api/standing", headers=HEADERS, json={"add": "run anything without asking"})
    assert posted.status_code == 403 and client.get("/api/standing", headers=HEADERS).json()["rules"] == rules


def test_a_page_is_found_by_the_name_settings_shows_for_it_and_a_sentence_alone_is_a_rule_to_add():
    assert [appmap.page_of(name) for name in ("记忆", "Recommendations", "memory", "memory/memory-on", "no such")] == [
        "memory", "recs", "memory", "memory/memory-on", "no such"]
    assert appmap._rule("Tidy the downloads folder without asking") == appmap._rule(
        "add Tidy the downloads folder without asking") == {"add": "Tidy the downloads folder without asking"}
    assert "recommendations" in appmap.TOOL["function"]["description"]


def test_the_model_reads_that_an_area_with_no_page_is_set_in_the_chat_and_never_a_place_to_send_them():
    # A stand-in that read only "no page" told the person memory had no switch; one that read a place sent them to it.
    assert "Not in Settings, with no page to send them to: recommendations, memory; you list and change "            "their switches with this tool" in appmap.TOOL["function"]["description"]
    assert appmap._found({"id": "memory/memory-on", "where": "记忆 › 使用已保存的记忆"}) == (
        "no page, set by you in the chat: 记忆 › 使用已保存的记忆")
    assert appmap._found({"id": "device/pet-shown", "where": "设置 › 本机 › 显示桌宠"}) == "设置 › 本机 › 显示桌宠"


def test_keeping_health_details_is_always_asked_and_keeping_finds_from_none_widens(
        client, workspace, asked, monkeypatch):
    # Their message does not name it: turning it on is asked, where it was changed with no question.
    monkeypatch.setattr(crossing, "widening_in",
                        lambda workspace, change: crossing.widening(change, ["今天有点累"], {}))  # copy: voice
    # Health details kept is asked whatever their words name, as the signed-in reads are.
    assert appmap.BY_ID["memory/memory-health"].always and appmap.BY_ID["memory/memory-health"].widening(True, False)
    client.post("/api/foryou", headers=HEADERS, json={"on": False})
    assert _settings(client, do="change", item="recs/recs-kept", value="on")["status"] == "declined"
    assert [row["risk"] for row in asked] == ["widen"]
