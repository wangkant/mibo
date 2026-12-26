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

from mibo import consoles
from mibo.app import pagefiles, welcome
from mibo.home import CHECKOUT
from mibo.store import settingsfile
from mibo.text import i18n, langs


def test_a_forget_marks_the_words_on_the_page_and_keeps_the_rest(workspace, key_accepted, monkeypatch):
    settingsfile.write(workspace.home, {"LLM_API_KEY": "key", "LLM_BASE_URL": "http://127.0.0.1:9/v1", "LLM_MODEL": "m",
                                        "PERSONA_NAME": "Mira", "AGENT_LANG": "en"})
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


def _locale(client) -> list:
    answer = client.get("/locale.js")
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    assert answer.headers["content-type"] == "text/javascript; charset=utf-8"
    head, tail = b"paI18n.load(...", b");\n"
    assert answer.content.startswith(head) and answer.content.endswith(tail)
    return json.loads(answer.content[len(head):-len(tail)])


def test_locale_script_hands_the_language_its_catalogs_and_the_one_language_table(workspace, client, key_accepted):
    settingsfile.write(workspace.home, {"UI_LANG": "ja"})
    first = client.get("/locale.js").content
    assert client.get("/locale.js").content == first
    assert _locale(client) == ["ja", i18n.catalog("ja"), i18n.catalog("en"), [list(row) for row in langs.NAMES.items()]]
    assert [code for code, _ in langs.NAMES.items()][:2] == ["zh", "en"] and set(langs.NAMES) == set(langs.CODES)


def test_an_edited_catalog_shows_on_the_next_load(workspace, client, key_accepted, tmp_path, monkeypatch):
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


def test_every_file_the_folders_hold_is_served_and_nothing_else(client, key_accepted):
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


def test_every_file_a_page_links_is_served(client, key_accepted):
    for page in ("app.html", "pet.html", "pill.html"):
        linked = re.findall(r'(?:src|href)="(/[^"]+)"', (welcome.ASSETS / page).read_text(encoding="utf-8"))
        assert linked, page
        for path in linked:
            assert client.get(path).status_code == 200, (page, path)


@pytest.mark.parametrize("at, name", [("/", "app.html"), ("/compact", "app.html"), ("/pet", "pet.html"), ("/pill", "pill.html")])
def test_a_page_comes_with_its_files_joined_and_asks_for_a_few(client, at, name):
    whole, page = (welcome.ASSETS / name).read_text(encoding="utf-8"), client.get(at).text
    # The pill draws no 3D model.
    assert (welcome.IMPORT_MAP in page) is (at != "/pill") and "<!--" not in page
    asked = re.findall(r'(?:src|href)="(/[^"]+)"', page)
    # The styles, the words between the script that takes them and the rest.
    assert [path.rpartition(".")[2] for path in asked] == ["css", "js", "js", "js"] and asked[2] == "/locale.js"
    joined = {}
    for path in (asked[0], asked[1], asked[3]):
        answer = client.get(path)
        assert answer.status_code == 200 and "immutable" in answer.headers["cache-control"]
        joined.setdefault(path.rpartition(".")[2], []).append(answer.text)
    for kind, held in joined.items():
        parts = re.findall(rf'="/assets/([^"]+\.{kind})"', whole)
        # Every one of them, in the page's order.
        assert re.findall(rf"(?m)^/\* ([\w./-]+\.{kind}) \*/$", "\n".join(held)) == parts and len(parts) > 3
        assert all((welcome.ASSETS / part).read_text(encoding="utf-8") in "".join(held) for part in parts)
        # A script is strict by its own first line: the first of a file says it for all of it.
        assert kind == "css" or all((welcome.ASSETS / part).read_text(encoding="utf-8").startswith('"use strict";')
                                    for part in parts if part != "markdown-it.umd.min.js")


def test_a_change_to_one_of_its_files_gives_the_page_another_joined_file(tmp_path, monkeypatch):
    (tmp_path / "app.html").write_text('<head>\n    <script src="/assets/a.js" defer></script>\n'
                                       '    <!-- And another. -->\n    <script src="/assets/b.js" defer></script>\n  </head>', encoding="utf-8")
    monkeypatch.setattr(pagefiles, "ASSETS", tmp_path)
    monkeypatch.setattr(pagefiles, "_pages", {})
    monkeypatch.setattr(pagefiles, "_joined", {})
    (tmp_path / "a.js").write_text("one()", encoding="utf-8")
    (tmp_path / "b.js").write_text("(two)()", encoding="utf-8")
    first = pagefiles.page("app.html")
    assert pagefiles.page("app.html") is first and first.count(b"<script") == 1
    # One that ends without its semicolon does not run on into the next.
    assert list(pagefiles._joined.values()) == [b"/* a.js */\none()\n;\n/* b.js */\n(two)()\n;\n"]
    (tmp_path / "b.js").write_text("(three)()", encoding="utf-8")
    assert pagefiles.page("app.html") != first and len(pagefiles._joined) == 2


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
