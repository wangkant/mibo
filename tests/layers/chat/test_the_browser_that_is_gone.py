"""The first start without the browser that versions before 0.6.0 had (app/pastbrowser.py): one line in the chat, once, with
the tabs that were open as links, and nothing said where there was none. What the browser kept stays byte for byte until the
person has it deleted. What they said no to is held by tests/floors/asked/test_general_site_switches.py."""
from __future__ import annotations

import json

import pytest

from mibo.app import pastbrowser, welcome
from mibo.safety.rules import Rules
from mibo.store.library import Item, Library
from mibo.text import i18n

TABS = [{"url": "https://shore.example/tides", "title": "Tides"}, {"url": "https://town.example/", "title": ""}]


@pytest.fixture
def left(workspace):
    """What the browser left, `left(tabs, last)`; its folder."""
    def leave(tabs: list, last: dict | None = None):
        folder = workspace.desktop / pastbrowser.FOLDER
        (folder / "webview" / "Default").mkdir(parents=True)
        (folder / "webview" / "Default" / "Login Data").write_bytes(b"a saved password")
        (folder / "kept.json").write_text(json.dumps({"tabs": tabs, "last": last, "permits": {}}), encoding="utf-8")
        for name in pastbrowser.FILES:
            (workspace.desktop / name).write_text("{}", encoding="utf-8")
        return folder
    return leave


def said(workspace) -> list[dict]:
    return [m for m in workspace._main.history if m["role"] == "assistant"]


def kept(workspace) -> dict:
    """Every file the browser left, with its bytes."""
    desktop = workspace.desktop
    return {path.relative_to(desktop): path.read_bytes() for path in desktop.rglob("*")
            if path.is_file() and (pastbrowser.FOLDER in path.relative_to(desktop).parts or path.name in pastbrowser.FILES)}


@pytest.mark.parametrize("tabs, last, given", [
    (TABS, None, TABS),
    ([], TABS[0], TABS[:1]),
    ([{"url": "about:blank", "title": ""}, {"url": "file:///c:/secret.txt", "title": "x"}, "broken"], None, None),
    ([], None, None)], ids=["tabs", "the one page of the first versions", "nothing a browser opens", "none"])
async def test_it_is_said_once_with_the_open_tabs_and_nothing_it_kept_is_touched(workspace, left, tabs, last, given):
    left(tabs, last)
    page = Library(workspace.runtime()).add(Item(url="https://shore.example/read", title="Read there", via=pastbrowser.READ_THERE))
    before = kept(workspace)
    for _ in range(2):
        await pastbrowser.settle(workspace)
    (line,) = said(workspace)
    assert line["text"] == i18n.t("chat.pastTabs" if given else "chat.pastBrowser", i18n.lang(workspace.config()))
    assert line.get("tabs") == given and line["pastBrowser"] is True
    assert kept(workspace) == before and before and Library(workspace.runtime()).get(page.id)
    # Kept with the chat, so the links are there after the next start, which says nothing again.
    again = welcome.Workspace(workspace.home)
    await pastbrowser.settle(again)
    assert said(again) == [json.loads(json.dumps(line))]


async def test_a_home_that_had_no_browser_is_told_nothing(workspace):
    await pastbrowser.settle(workspace)
    assert said(workspace) == [] and not pastbrowser.left(workspace.desktop, workspace.runtime())


async def test_a_row_they_took_away_since_does_not_come_back_at_the_next_start(workspace, left):
    left(TABS)
    (workspace.desktop / pastbrowser.SITES).write_text('{"bank.example": {"task": false}}', encoding="utf-8")
    await pastbrowser.settle(workspace)
    (row,) = Rules(workspace.desktop).rows("site")
    Rules(workspace.desktop).drop(lambda one: one["id"] == row["id"])
    await pastbrowser.settle(workspace)
    assert Rules(workspace.desktop).rows() == []


def test_the_press_deletes_it_and_what_another_program_holds_can_be_pressed_again(app, monkeypatch):
    workspace = app.workspace
    folder = workspace.desktop / pastbrowser.FOLDER
    folder.mkdir(parents=True)
    (folder / "Login Data").write_bytes(b"a saved password")
    for name in pastbrowser.FILES:
        (workspace.desktop / name).write_text("{}", encoding="utf-8")
    assert app.get("/api/pastbrowser").json() == {"left": True}
    with monkeypatch.context() as patch:
        patch.setattr(pastbrowser.shutil, "rmtree", lambda path, **how: None)
        assert app.post("/api/pastbrowser/delete", {}).json() == {"left": True}
    assert folder.exists()
    assert app.post("/api/pastbrowser/delete", {}).json() == app.get("/api/pastbrowser").json() == {"left": False}
    assert not folder.exists() and kept(workspace) == {}


def test_the_first_start_says_it(workspace, left):
    from fastapi.testclient import TestClient
    from harness.app import TOKEN
    from harness.wait import until
    folder = left(TABS)
    with TestClient(welcome.create_app(workspace.home, TOKEN, workspace=workspace), base_url="http://127.0.0.1"):
        until(lambda: said(workspace), 30, 0.05, "the line in the chat")
    assert [m.get("tabs") for m in said(workspace)] == [TABS] and folder.exists()


def test_the_words_are_there_in_every_language():
    for code in i18n.CODES:
        for key in ("chat.pastTabs", "chat.pastBrowser"):
            assert i18n.t(key, code) != key and (code == "en" or i18n.t(key, code) != i18n.t(key, "en")), (code, key)
