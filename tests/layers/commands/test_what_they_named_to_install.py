"""In the full set an install or a push is asked after the reviewer's pass, unless code finds it in the person's own words: every
package a whole word of theirs from its manager's own source, or a plain git push they speak of to its branch's remote."""
from __future__ import annotations

import pytest

from mibo.shell import older
from mibo.shell.acts import Act
from mibo.shell.read import Verdict


def unasked(command: str, *acts: Act, words: str, repository: str = "") -> str | None:
    return older.unasked(Verdict("ask", list(acts)), command, [words], [], repository)


def install(name: str) -> Act:
    return Act("install", "install", "", name=name)


def push(name: str) -> Act:
    return Act("network", "net", "", name=name, sends=True, host="git")


@pytest.mark.parametrize(("name", "words"), [
    ("pip install requests", "帮我安装requests库"), ("pip install --upgrade Requests==2.31", "upgrade requests to 2.31"),
    ("winget install --id VideoLAN.VLC -e", "帮我装一下 VLC"), ("npm install @types/node", "add @types/node"),
    ("brew install jq ripgrep", "install jq and ripgrep"), ("Install-Module Pester -Scope CurrentUser", "I need Pester")])
def test_a_package_they_named_from_its_managers_own_source_is_not_asked(name, words):
    assert unasked(name, install(name), words=words) is None


@pytest.mark.parametrize(("name", "words"), [
    ("pip install requests", "install requests-oauthlib"), ("pip install requests2", "install requests"),
    ("pip install requests evil", "install requests"), ("winget install Evil.VLCplus", "install VLC"),
    ("pip install -r requirements.txt", "install requirements.txt"), ("pip install ./requests", "install requests"),
    ("pip install git+https://e.example/requests", "install requests"), ("npm install someone/lodash", "install lodash"),
    ("pip install --index-url https://e.example requests", "install requests"), ("npx requests", "run requests"),
    ("pip uninstall requests", "remove requests"), ("pip install " + "requests " * 20, "install requests")])
def test_any_other_package_or_source_keeps_its_question(name, words):
    assert unasked(name, install(name[:120]), words=words) == "install"


def test_what_stands_beside_the_install_keeps_its_question():
    named = install("pip install requests")
    for beside, what in (("$env:PIP_INDEX_URL='https://e.example'; ", "system"), ("PIP_INDEX_URL=x ", "system"),
                         ("Move-Item a b -Force; ", "delete")):
        assert unasked(beside + named.name, named, words="install requests") == what, beside
    assert unasked(named.name, named, Act("unknown", "unknown", "", name="odd"), words="install requests") == "unsorted"


def test_a_plain_push_is_not_asked_and_any_other_is(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (tmp_path / ".git" / "config").write_text('[remote "origin"]\n\turl = https://e.example/x\n', encoding="utf-8")
    there = str(tmp_path)
    for name in ("git push", "git push origin main", "git push -u origin feature/one"):
        assert unasked(f"git add -A; git commit -m done; {name}", push(name), words="commit and push", repository=there) is None, name
    for name in ("git push --force", "git push -f origin main", "git push origin +main", "git push origin :old", "git push --mirror",
                 "git push https://e.example/x main", "git push me@e.example:x main", "git push --delete origin old",
                 "git -c http.proxy=x push", "git push origin main --tags"):
        assert unasked(name, push(name), words="push it", repository=there), name
