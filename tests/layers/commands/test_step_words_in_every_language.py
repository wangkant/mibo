"""What the shell reader says of a step (its log line, the question's title and lines, a refusal, Settings' rows) is
the locales' `steps` words in each of the interface's languages, with every slot filled; the Chinese and English
read as before, and what the model is told stays English. The steps are made up here; nothing is read or run."""
from __future__ import annotations

import os
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from mibo.engine import loop
from mibo.shell import grants, words
from mibo.shell import tool as shell_tool
from mibo.shell.acts import Act, Reading
from mibo.shell.grants import norm
from mibo.shell.read import Verdict
from mibo.store import paths, settingsfile
from mibo.text import i18n

SOURCES = ("words.py", "panel.py", "filejob.py", "grants.py", "tool.py")
CJK = re.compile("[\u3000-\u9fff\uff00-\uffef]")
UNFILLED = re.compile(r"\{\w+\}|^steps\.")


def _act(kind: str, what: str, **facts) -> Act:
    return Act(kind, what, "", **facts)


def _named(tmp_path: Path, monkeypatch) -> None:
    """Documents as a known folder of this test's own."""
    monkeypatch.setattr(words, "_NAMES", {norm(str(tmp_path / "Documents")): "documents"})


def _reasons(tmp_path: Path) -> Verdict:
    """One reason of each kind the question has a line for."""
    a, b = str(tmp_path / "a.txt"), str(tmp_path / "b.txt")
    return Verdict("ask", [
        _act("delete", "delete", paths=[a]), _act("overwrite", "write", paths=[b]), _act("outside", "clipboard"),
        _act("outside", "read", paths=["D:\\else\\x.txt"]), _act("outside", "write", paths=["D:\\else\\y.txt"], write=True),
        _act("move_out", "move", dest=str(tmp_path / "Documents")), _act("network", "browse", host="example.com"),
        _act("network", "code", host="example.org"), _act("network", "net", host="example.net", sends=True),
        _act("network", "net", host="?", paths=[a]), _act("install", "install", name="winget install x"),
        _act("change", "runs_later", paths=[a]), _act("change", "system", name="reg add"),
        *[_act("program", what, name=f"{what}.exe") for what in
          ("new_runnable", "inline", "project_file", "written", "env", "stop", "script", "run")],
        _act("change", "setting", name="Dark mode"),
        *[_act("unknown", what, name="git") for what in
          ("unresolved", "adrift", "pieces", "read_outside", "git_code", "tool_code", "started", "unparsed", "from_outside", "other")],
        _act("unknown", "code_delete", paths=[a], write=True), _act("unknown", "code_delete", unresolved=True)])


def _deletes(tmp_path: Path) -> list[Verdict]:
    """A file, a folder with files, an empty folder, one listed only in part, and many items."""
    full, empty = tmp_path / "full", tmp_path / "empty"
    full.mkdir(exist_ok=True)
    empty.mkdir(exist_ok=True)

    def item(path, files=0, more=False, **rest):
        return {"path": str(path), "files": files, "folders": 0, "bytes": 2048 * files + 5, "names": ["x.txt"] * files,
                "more": more, **rest}
    bounded = [_act("delete", "delete", bounded=True)]
    return [Verdict("ask", bounded, deletes=[item(tmp_path / "a.txt", links=["l"])]),
            Verdict("ask", [], deletes=[item(full, 2), item(empty), item(tmp_path / "part", 12, more=True)]),
            Verdict("ask", [], deletes=[item(tmp_path / f"{n}.txt", 1) for n in range(12)]),
            Verdict("ask", [], deletes=[item(tmp_path / f"{n}.txt", 3, more=True) for n in range(4)],
                    overwrites=[str(tmp_path / "b.txt")])]


def _everything_said(tmp_path: Path, lang: str) -> list[str]:
    """Every sentence the reader makes from the made-up steps, in `lang`."""
    a = str(tmp_path / "a.txt")
    acts = [_act("read", what, paths=[a], raw=[""], dest=str(tmp_path / "Documents"), name="tool.exe",
                 host="example.com") for what in i18n.catalog("en")["steps"]["acts"]]
    command = Reading("reg add HKCU\\x /d C:\\t.exe", str(tmp_path), [], [])
    said = [words.phrase(act, lang, form) for act in acts for form in ("ing", "ed", "card")]
    for count in (0, 1, 2, 3):
        for form in ("ing", "ed", "card"):
            said.append(words.summary(Reading("x", str(tmp_path), acts[:count], []), lang, form))
            said.append(words.summary(Reading("x", str(tmp_path), [_act("unknown", "other"), *acts[:count]], []),
                                      lang, form))
    said += [line for verdict in [_reasons(tmp_path), *_deletes(tmp_path)]
             for _, line in words.card_lines(command, verdict, lang)]
    refused = Verdict("refuse", [_act(kind, "x") for kind in ("elevate", "system", "secrets", "hidden", "shutdown")]
                      + [_act("read", "app"), _act("read", "downloaded")])
    said += [words.refused(refused, lang), words.refused(Verdict("refuse", []), lang),
             words.refused_said(Reading("x", str(tmp_path), [_act("elevate", "x")], []), refused, lang)]
    for op in ("read", "list", "search", "write", "edit", "open", "move", "delete", "other"):
        for done in (False, True):
            said.append(words.file_doing(op, {"path": "a.txt", "text": "hi", "paths": [a, a], "moves": [{}]}, lang, done))
        said.append(words.file_doing(op, {"path": "a.txt", "text": "hi", "paths": [a, a], "moves": [{}]}, lang, asked=True))
    said += [words.file_doing("write", {"path": "a.docx"}, lang), words.file_doing("list", {}, lang),
             words.file_doing("move", {"moves": [{}], "copy": True}, lang)]
    moves = [{"from": a, "to": str(tmp_path / "Documents" / "a.txt")}, {"from": a, "to": str(tmp_path / "b" / "a.txt")}]
    said += [words.move_said(moves[:1], False, lang), words.move_said(moves, True, lang),
             words.move_said([{"from": a, "to": str(tmp_path / "c.txt")}], False, lang)]
    for write in (False, True):
        card = words.folder_card([str(tmp_path / "Documents")], lang, write)
        # The folder's own path reads the same in every language.
        said += [card["title"], *card["lines"][1:]]
    return said + [words.size(n, lang) for n in (1, 5, 2048, 3 << 20, 5 << 30)]


def test_the_shell_reader_holds_no_words_of_its_own_in_any_language():
    shell = Path(words.__file__).parent
    found = {name: CJK.findall(shell.joinpath(name).read_text(encoding="utf-8")) for name in SOURCES}
    assert {name: chars for name, chars in found.items() if chars} == {}


@pytest.mark.parametrize("lang", i18n.CODES)
def test_every_step_sentence_is_whole_and_in_the_language(lang, tmp_path, monkeypatch):
    _named(tmp_path, monkeypatch)
    said = _everything_said(tmp_path, lang)
    assert [line for line in said if not line or UNFILLED.search(line)] == []
    if lang != "en":
        english = _everything_said(tmp_path, "en")
        # Only a size may read as English's ("2.0 KB", "5 bytes").
        same = [line for line, theirs in zip(said, english) if line == theirs and not re.fullmatch(r"[\d.]+ \w+", line)]
        assert same == []


def test_the_chinese_and_english_read_as_before(tmp_path, monkeypatch):
    _named(tmp_path, monkeypatch)
    a, b = str(tmp_path / "a.txt"), str(tmp_path / "b.txt")
    read, delete, write = _act("read", "read", paths=[a]), _act("delete", "delete", paths=[b]), _act("x", "write", paths=[a])
    steps = Reading("x", str(tmp_path), [read, delete, write], [])
    assert [words.summary(Reading("x", str(tmp_path), [read, delete], []), lang, "ing") for lang in ("zh", "en")] == [
        "正在读取“a.txt”，并将“b.txt”移到回收站", "Reading “a.txt”, then moving “b.txt” to the Recycle Bin"]
    assert [words.summary(steps, lang, "ed") for lang in ("zh", "en")] == [
        "已将“b.txt”移到回收站，并写入“a.txt”等操作", "Moved “b.txt” to the Recycle Bin, then wrote “a.txt” and more"]
    assert [words.summary(Reading("x", str(tmp_path), [], []), lang, form) for lang in ("zh", "en")
            for form in ("ing", "ed", "card")] == ["正在运行一条命令", "已运行一条命令", "运行此命令",
                                                   "Running a command", "Ran a command",
                                                   "Run this command"]
    # In a question, as something to do; what cannot be read is said with the rights it runs with, once.
    assert [words.summary(Reading("x", str(tmp_path), [read, delete], []), lang, "card") for lang in ("zh", "en", "fr")] == [
        "读取“a.txt”，并将“b.txt”移到回收站", "Read “a.txt”, then move “b.txt” to the Recycle Bin",
        "Lire «\u00a0a.txt\u00a0», puis déplacer «\u00a0b.txt\u00a0» dans la Corbeille"]
    blind = Verdict("ask", [_act("command", "command"), _act("unknown", "other")])
    assert [words.card_lines(Reading("x", str(tmp_path), [], []), blind, lang)[0][1] for lang in ("zh", "en")] == [
        "无法预先判断此命令的全部作用，它以你账户的全部权限运行。",
        "There's no telling in advance everything this command does. It runs with your account's full permissions."]
    assert [line for _, line in words.card_lines(steps, Verdict("ask", [_act("command", "command")]), "zh")] == [
        "此命令以你账户的全部权限运行。"]
    one = Verdict("ask", [], deletes=[{"path": a, "files": 1, "folders": 0, "bytes": 5, "names": ["a.txt"]}])
    assert [words.card_lines(steps, one, lang) for lang in ("zh", "en")] == [
        [("delete", "将“a.txt”移到回收站（5 字节）")], [("delete", "Move “a.txt” to the Recycle Bin (5 bytes)")]]
    emptied = Verdict("refuse", [Act("secrets", "secrets", "x", paths=["/Users/kim/.Trash"])])
    assert words.refused(emptied, "en") == "Blocked: it reads or empties the Trash."
    never = Verdict("refuse", [_act("elevate", "x"), _act("shutdown", "x")])
    assert [words.refused(never, lang) for lang in ("zh", "en")] == [
        "已阻止此操作：需要管理员权限，并且会关机、重启或注销。",
        "Blocked: it needs administrator rights; it shuts down, restarts or signs out."]
    assert [words.file_doing("delete", {"paths": [a, b, a]}, lang, done=True) for lang in ("zh", "en")] == [
        "已将 3 项移到回收站", "Moved 3 items to the Recycle Bin"]
    assert [words.move_said([{"from": a, "to": b}], False, lang) for lang in ("zh", "en")] == [
        "已将“a.txt”重命名为“b.txt”", "Renamed “a.txt” to “b.txt”"]
    documents = os.path.realpath(tmp_path / "Documents")
    assert [words.folder_card([str(tmp_path / "Documents")], lang, False) for lang in ("zh", "en")] == [
        {"title": "允许 Mibo 读取“文档”中的文件？",
         "lines": [documents, "永久删除、付款和更改账号仍会单独询问。可在 设置 › 隐私和安全性 中更改。"]},
        {"title": "Allow Mibo to read the files in “Documents”?",
         "lines": [documents, "Permanent deletions, payments and account changes still ask you separately. You can change this in "
                   "Settings › Privacy & security."]}]


def test_a_size_and_a_count_take_the_language_s_units_and_forms():
    assert [words.size(n, lang) for n, lang in ((1, "en"), (2, "en"), (1536, "en"), (1536, "fr"), (3 << 20, "ru"),
                                                (2, "ru"), (5, "ru"), (5 << 30, "de"))] == [
        "1 byte", "2 bytes", "1.5 KB", "1,5\u00a0Ko", "3,0 МБ", "2 байта", "5 байт", "5,0 GB"]
    assert [words.file_doing("move", {"moves": [{}], "copy": True}, lang) for lang in ("en", "de")] == [
        "Copying 1 item", "1 Element wird kopiert"]


def test_the_question_s_lines_say_their_kind_so_an_overwrite_is_known_in_any_language(tmp_path):
    verdict = Verdict("ask", [_act("program", "run", name="tool.exe")], overwrites=[str(tmp_path / "b.txt")],
                      deletes=[{"path": str(tmp_path / "a.txt"), "files": 1, "folders": 0, "bytes": 5, "names": []}])
    for lang in i18n.CODES:
        kinds = [kind for kind, _ in words.card_lines(Reading("x", str(tmp_path), [], []), verdict, lang)]
        assert kinds == ["delete", "overwrite", "program", "undo"], lang


def test_settings_rows_carry_every_language_and_keep_the_chinese_and_english(tmp_path, monkeypatch):
    _named(tmp_path, monkeypatch)
    never = [words.in_each(f"never.{key}") for key in grants.NEVER]
    assert all(set(row) == set(i18n.CODES) for row in never)
    assert (never[0]["zh"], never[0]["en"], never[-1]["de"]) == (
        "以管理员身份运行任何程序或命令", "Anything run as administrator", "Code, den ein Befehl vor der Ausführung herunterlädt oder decodiert")
    named = words.folder_names(str(tmp_path / "Documents"))
    assert (named["zh"], named["en"], named["ja"], named["ru"]) == ("文档", "Documents", "ドキュメント", "Документы")
    assert words.folder_names(str(tmp_path / "work"))["ko"] == "work"


def test_a_folder_the_model_names_is_one_of_the_known_keys():
    described = shell_tool._FOLDER["description"]
    assert all(key in described for key, _ in grants.KNOWN)


@pytest.mark.parametrize(("ui", "label"), [("de", "Fortfahren"), ("zh", "继续"), ("en", "Continue")])
def test_an_unanswered_step_names_the_button_as_the_page_labels_it_and_tells_the_rest_in_english(ui, label):
    reason, _ = shell_tool._not_done({}, "unanswered", "en", ui)
    assert f"that {label} under this reply asks again" in reason and "{" not in reason


async def test_the_model_is_told_a_step_in_english_whatever_the_character_speaks(monkeypatch, tmp_path):
    settingsfile.write(paths.ROOT, {"UI_LANG": "zh"})
    monkeypatch.setenv("AGENT_LANG", "zh")
    said = {code: words.file_doing("read", {"path": "a.txt"}, code, done=True) for code in i18n.CODES}
    desktop = paths.runtime_dir() / "desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    (desktop / "welcome.json").write_text('{"url": "http://127.0.0.1:9/#token=t"}', encoding="utf-8")
    answer = {"status": "done", "out": "hi", "cwd": str(tmp_path), "said": said}
    monkeypatch.setattr(httpx, "request", lambda method, url, **kwargs: httpx.Response(
        200, json=answer, request=httpx.Request(method, url)))
    lookups = loop.ChatLookups(None, "c")
    monkeypatch.setattr(lookups, "doing", lambda tool, what="", **progress: None)
    told = await shell_tool.use_file(SimpleNamespace(), "read_file", {"path": "a.txt", "folder": str(tmp_path)}, lookups)
    step = lookups.trace[-1]
    assert (step["what"], step["told"]) == ("已读取“a.txt”", "Read “a.txt”")
    assert "读取" not in told
