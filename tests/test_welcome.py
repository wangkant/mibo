"""The page chat's record, which the reply loop's rebuild rewrites, and the page's own files and words as the server
hands them over; first-run setup is in tests/interface/ and the server's boundary is a floor in
tests/floors/boundary/."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mibo import consoles
from mibo.app import pagefiles, welcome
from mibo.config import setup_wizard as sw
from mibo.home import CHECKOUT
from mibo.store import settingsfile
from mibo.text import i18n, langs


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    value = welcome.Workspace(tmp_path)
    monkeypatch.setattr(sw, "probe_key", lambda *a, **kw: sw.Probe("http://127.0.0.1", 200, ""))
    yield value
    value.close()


def test_a_forget_marks_the_words_on_the_page_and_keeps_the_rest(workspace, monkeypatch):
    settingsfile.write(workspace.home, {"LLM_API_KEY": "key", "PERSONA_NAME": "Mira", "AGENT_LANG": "en"})
    answers = {"my sister lives in Denver. The weather is fine": ["nice city"],
               "Mira, what do you remember": ["Here's what I remember:", "About you: your sister lives in Denver"],
               "Mira, forget Denver": ["forgotten: your sister lives in Denver"],
               "Mira, forget Paris": ["nothing matching to forget"]}
    scrub = {"words": ["Denver"], "texts": [], "lines": [], "mark": "en"}

    async def reply(conversation, parts, *, choices=(), run=None):
        said = parts[-1]["text"]
        return [{"type": "text", "text": t, **({"scrub": scrub} if said == "Mira, forget Denver" else {})}
                for t in answers[said]]

    monkeypatch.setattr(workspace.character, "reply", reply)
    import asyncio
    assert "command" not in asyncio.run(workspace.chat("my sister lives in Denver. The weather is fine"))["messages"][-1]
    asyncio.run(workspace.chat("Mira, what do you remember"))
    # Nothing was forgotten: nothing changes on the page.
    kept = asyncio.run(workspace.chat("Mira, forget Paris"))
    assert "forgotLines" not in kept
    gone = asyncio.run(workspace.chat("Mira, forget Denver"))
    texts = [m["text"] for m in workspace.history()["messages"]]
    # Only the sentences holding the words become the mark; the command and its answer stay.
    assert texts == ["(deleted from memory) The weather is fine", "nice city", "Mira, what do you remember",
                     "Here's what I remember:", "(deleted from memory)", "Mira, forget Paris",
                     "nothing matching to forget", "Mira, forget Denver", "forgotten: your sister lives in Denver"]
    assert gone["forgotLines"] == 2 and gone["messages"] == workspace.history()["messages"]
    kept = "".join(body for (body,) in workspace.db.read("SELECT body FROM page_messages"))
    assert "Denver" not in kept.replace("forget Denver", "").replace("your sister lives in Denver", "")


@pytest.fixture
def client(workspace):
    return TestClient(welcome.create_app(workspace.home, "test-token", workspace=workspace),
                      base_url="http://127.0.0.1")


def _locale(client) -> list:
    answer = client.get("/locale.js")
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.headers["content-type"] == "text/javascript; charset=utf-8"
    head, tail = b"paI18n.load(...", b");\n"
    assert answer.content.startswith(head) and answer.content.endswith(tail)
    return json.loads(answer.content[len(head):-len(tail)])


def test_locale_script_hands_the_language_its_catalogs_and_the_one_language_table(workspace, client):
    settingsfile.write(workspace.home, {"UI_LANG": "ja"})
    first = client.get("/locale.js").content
    assert client.get("/locale.js").content == first
    assert _locale(client) == ["ja", i18n.catalog("ja"), i18n.catalog("en"), [list(row) for row in langs.NAMES.items()]]
    assert [code for code, _ in langs.NAMES.items()][:2] == ["zh", "en"] and set(langs.NAMES) == set(langs.CODES)


def test_an_edited_catalog_shows_on_the_next_load(workspace, client, tmp_path, monkeypatch):
    folder = tmp_path / "locales"
    shutil.copytree(i18n.LOCALES, folder)
    monkeypatch.setattr(i18n, "LOCALES", folder)
    settingsfile.write(workspace.home, {"UI_LANG": "fr"})
    assert _locale(client)[1] == i18n.catalog("fr")
    edited = folder / "fr.json"
    edited.write_text(json.dumps({"names": {"default": "Edited"}}), encoding="utf-8")
    stamp = edited.stat().st_mtime_ns + 1_000_000_000
    os.utime(edited, ns=(stamp, stamp))
    assert _locale(client)[1] == {"names": {"default": "Edited"}}


def test_importing_langs_opens_no_catalog():
    probe = ("import sys\nopened = []\n"
             "sys.addaudithook(lambda event, args: opened.append(args[0]) if event == 'open' and 'locales' in "
             "str(args[0]) else None)\nimport mibo.text.langs\nprint(len(opened))\n")
    root = CHECKOUT
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=root, check=True,
                          env={**os.environ, "PYTHONPATH": str(root)}, creationflags=consoles.NO_WINDOW)
    assert done.stdout.strip() == "0"
    assert dict(langs.DEFAULT_NAMES) == {code: i18n.t("names.default", code) for code in langs.CODES}
    with pytest.raises(KeyError):
        langs.DEFAULT_NAMES["xx"]


def test_every_file_the_folders_hold_is_served_and_nothing_else(client):
    def names(folder: Path, pattern: str) -> set[str]:
        return {path.relative_to(folder).as_posix() for path in folder.glob(pattern) if path.is_file()}

    assets = welcome.ASSETS
    assert pagefiles.page_assets() == names(assets, "*.js") | names(assets, "*.css")
    assert pagefiles.setup_parts() == names(assets / "setup", "*.js") | names(assets / "setup", "*.css")
    assert pagefiles.vendored() == names(assets / "vendor", "**/*.js")
    for name in pagefiles.page_assets():
        assert client.get(f"/assets/{name}").status_code == 200, name
    for name in pagefiles.setup_parts():
        assert client.get(f"/assets/setup/{name}").status_code == 200, name
    for path in pagefiles.vendored():
        assert client.get(f"/assets/vendor/{path}").status_code == 200, path
    for refused in ("/assets/app.html", "/assets/pet.html", "/assets/markdown-it.LICENSE.txt", "/assets/APP.JS",
                    "/assets/setup/about.css", "/assets/setup/ABOUT.js", "/assets/vendor/three/LICENSE",
                    "/assets/vendor/highlight/LICENSE", "/assets/..%5Cwelcome.py", "/assets/vendor/..%5C..%5Cwelcome.py"):
        assert client.get(refused).status_code == 404, refused


def test_every_file_a_page_links_is_served(client):
    for page in ("app.html", "pet.html"):
        linked = re.findall(r'(?:src|href)="(/[^"]+)"', (welcome.ASSETS / page).read_text(encoding="utf-8"))
        assert linked, page
        for path in linked:
            assert client.get(path).status_code == 200, (page, path)


def test_a_link_in_a_served_folder_serves_nothing_from_outside_it(tmp_path, monkeypatch):
    inside, outside = tmp_path / "assets", tmp_path / "elsewhere"
    (inside / "vendor").mkdir(parents=True)
    outside.mkdir()
    (inside / "own.js").write_text("1", encoding="utf-8")
    (outside / "secret.js").write_text("2", encoding="utf-8")
    try:
        (inside / "linked.js").symlink_to(outside / "secret.js")
        (inside / "vendor" / "far").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this account may not make links")
    monkeypatch.setattr(pagefiles, "ASSETS", inside)
    pagefiles.served.cache_clear()
    try:
        assert pagefiles.page_assets() == {"own.js"} and pagefiles.vendored() == frozenset()
    finally:
        pagefiles.served.cache_clear()
