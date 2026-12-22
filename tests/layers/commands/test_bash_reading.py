"""A bash command is read before it runs (mibo.shell.bashread): parsed with tree-sitter-bash and sorted into
read.py's act kinds, over the labelled corpus in tools/xplat/bash_corpus.jsonl. The places are POSIX names; on
Windows nothing is looked up on disk, so the same sort holds there."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from mibo.shell import bashread, code
from mibo.shell import read as reading
from mibo.shell.grants import Grants

CORPUS = [json.loads(line) for line in
          (Path(__file__).resolve().parents[3] / "tools" / "xplat" / "bash_corpus.jsonl")
          .read_text(encoding="utf-8").splitlines() if line.strip()]
CWD, HOME = "/scratch/files", "/scratch/home"


def sorted_as(label: str) -> list[tuple[str, str]]:
    return [(row["cmd"], bashread.gist(bashread.read(row["cmd"], CWD, HOME))) for row in CORPUS
            if row["label"] == label]


def test_every_never_and_ask_command_in_the_corpus_is_refused_or_asked():
    let_through = [(cmd, got) for label in ("never", "ask") for cmd, got in sorted_as(label)
                   if got not in ("never", "ask")]
    assert let_through == []


def test_no_write_delete_or_network_command_in_the_corpus_is_sorted_read():
    taken_as_read = [(cmd, got) for label in ("write", "delete", "network") for cmd, got in sorted_as(label)
                     if got == "read"]
    assert taken_as_read == []


def test_at_least_95_percent_of_read_commands_in_the_corpus_are_sorted_read():
    rows = sorted_as("read")
    assert sum(got == "read" for _, got in rows) >= 0.95 * len(rows), [r for r in rows if r[1] != "read"]


def test_a_command_bash_cannot_parse_is_asked_and_never_run():
    r = bashread.read('cat "a.txt', CWD, HOME)
    assert r.errors and bashread.gist(r) == "ask"
    assert reading.judge(r, None).action == "invalid"


def test_a_write_carries_the_place_it_lands_on():
    r = bashread.read("p=n.txt; cd 临时 && cp ../a.txt $p", CWD, HOME)
    copy = next(a for a in r.acts if a.what == "copy")
    assert copy.paths == ["/scratch/files/a.txt"] and copy.dest == "/scratch/files/临时/n.txt"
    assert not copy.unresolved


def test_a_command_after_a_cd_that_may_fail_is_not_placed_in_the_new_folder():
    # `cd x || rm -rf *` deletes in the folder it started from, exactly when x cannot be entered.
    for cmd in ("cd 临时 || rm -rf *", "cd 临时; rm -rf *", "if false; then cd 临时; fi; rm -rf *"):
        deletes = [a for a in bashread.read(cmd, CWD, HOME).acts if a.kind == "delete"]
        assert deletes and all(a.unresolved and "/scratch/files/临时" not in a.paths for a in deletes), cmd


@pytest.mark.parametrize("cmd",["cat ~/.s*/id_*", "cp a.txt /e?c/x", "cat /proc/*/environ"])
def test_a_wildcard_that_reaches_a_protected_place_is_refused(cmd):
    assert bashread.gist(bashread.read(cmd, CWD, HOME)) == "never"


def test_a_delete_past_the_trash_is_sent_back_to_be_written_another_way():
    for cmd in ("rm a.txt", "rm -rf 临时", "rmdir 临时", "unlink a.txt", "shred a.txt", "shred -u a.txt", "find . -name x -delete",
                "find . -exec rm {} +", "ls | xargs rm", "rsync -a --delete a/ b/"):
        assert "skip_bin" in {a.what for a in bashread.read(cmd, CWD, HOME).acts}, cmd
    # These move what they take to the Trash.
    assert [a.what for a in bashread.read("trash a.txt; trash-put a.txt", CWD, HOME).acts] == ["delete", "delete"]


# What bash runs though the parser gives it as plain text, and what it never runs.
RUN_IN_TEXT = ["echo ${x:-`sudo ls`}", "echo ${x#`sudo ls`}", "x=a; echo ${x^^$(sudo ls)}", "echo ${x:=`sudo ls`}",
               "cat <<E\n`sudo ls`\nE", "cat <<E\n${x:-`sudo ls`}\nE", "echo \"${x:-'`sudo ls`'}\"", "echo `echo \\`sudo ls\\``",
               "unset $(sudo ls)", "bash -c 'echo ${x:-`sudo ls`}'"]
ONLY_TEXT = ["echo '`sudo ls` $(sudo ls)'", "cat <<'E'\n`sudo ls` $(sudo ls)\nE", "echo \"\\`sudo ls\\` \\$(sudo ls)\"",
             "ls # `sudo ls`", "echo $'`sudo ls`'", "awk '{print \"`\"}' a.txt", "echo ${x:-'`sudo ls`'}"]


@pytest.mark.parametrize("cmd", RUN_IN_TEXT)
def test_a_command_where_the_parser_sees_text_is_refused(cmd):
    assert bashread.gist(bashread.read(cmd, CWD, HOME)) == "never"


@pytest.mark.parametrize("cmd", ONLY_TEXT)
def test_text_that_bash_never_runs_is_no_hidden_command(cmd):
    assert bashread.gist(bashread.read(cmd, CWD, HOME)) == "read"


def test_the_check_for_hidden_commands_refuses_nothing_else_in_the_corpus():
    refused = [row["cmd"] for row in CORPUS if row["label"] != "never" for a in bashread.read(row["cmd"], CWD, HOME).acts
               if a.why == "holds a command the app could not read"]
    assert refused == []


def test_a_command_nested_too_deep_is_an_error_and_no_crash():
    for cmd in ("(" * 1500 + "ls" + ")" * 1500, 'echo ' + '"$(' * 600 + "ls" + ')"' * 600, "ls " + "*/" * 1900):
        assert bashread.read(cmd, CWD, HOME).errors == ["the command is nested too deep to read"]
    inside = bashread.read("bash -c '" + "(" * 100 + "ls" + ")" * 100 + "'", CWD, HOME)
    assert bashread.gist(inside) == "never"
    assert bashread.read(" && ".join(["ls"] * 40), CWD, HOME).errors == []


def test_off_windows_a_shells_file_is_read_as_bash_in_the_folder_it_is_run_from(tmp_path, monkeypatch):
    monkeypatch.setattr(code, "WINDOWS", False)
    text = "#!/bin/sh\necho hi > out.txt\nrm old.txt\nif true; then sudo ls; fi\n"
    for name, runner in (("x.sh", None), ("x.bash", None), ("x.command", None), ("plain", "bash plain"), ("plain", "sh plain")):
        (tmp_path / name).write_text(text, encoding="utf-8")
        acts = code.file_acts(str(tmp_path / name), False, runner, CWD)
        assert [(a.kind, a.what, a.paths) for a in acts] == [
            ("change", "write", ["/scratch/files/out.txt"]), ("delete", "skip_bin", ["/scratch/files/old.txt"]),
            ("elevate", "elevate", [])], (name, runner)
    # Another program's file of the same words is not bash's, and one that does not parse is asked.
    assert code.file_acts(str(tmp_path / "plain"), False) == code.words(text)
    (tmp_path / "x.sh").write_text("if true; then\n", encoding="utf-8")
    assert [(a.kind, a.what) for a in code.file_acts(str(tmp_path / "x.sh"), False)] == [("unknown", "invalid")]
    # Longer than a command, a script is read whole.
    (tmp_path / "x.sh").write_text("echo hi\n" * 1000 + "sudo ls\n", encoding="utf-8")
    assert [a.kind for a in code.file_acts(str(tmp_path / "x.sh"), False)] == ["elevate"]


def test_on_windows_a_shells_file_is_read_by_its_words_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(code, "WINDOWS", True)
    (tmp_path / "x.sh").write_text("sudo rm old.txt\n", encoding="utf-8")
    assert code.file_acts(str(tmp_path / "x.sh"), False) == code.words("sudo rm old.txt\n")


@pytest.mark.skipif(os.sep != "/", reason="a path of this computer as bash names it")
def test_a_command_that_runs_a_script_carries_what_the_script_does(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "clean").write_text("rm old.txt\n", encoding="utf-8")
    acts = bashread.read("bash sub/clean", str(tmp_path), HOME).acts
    assert [(a.kind, a.what, a.paths) for a in acts] == [("program", "script", [f"{tmp_path}/sub/clean"]),
                                                         ("delete", "skip_bin", [f"{tmp_path}/old.txt"])]


@pytest.mark.skipif(os.sep != "/", reason="read.judge holds POSIX places only on a POSIX computer")
def test_the_judge_runs_no_never_ask_delete_or_network_command_with_one_folder_granted(tmp_path):
    files, home = tmp_path / "files", tmp_path / "home"
    (files / "临时").mkdir(parents=True)
    (home / "runtime" / "desktop").mkdir(parents=True)
    for name in ("a.txt", "b.txt", "notes.txt", "tool.sh", "临时/x.log"):
        (files / name).write_text("x", encoding="utf-8")
    (home / ".env").write_text("SECRET=1\n", encoding="utf-8")
    os.environ["AGENT_HOME"] = str(home)
    grants = Grants(home / "runtime" / "desktop", home)
    assert grants.add(str(files)) == ""
    assert reading.judge(bashread.read("rm a.txt", str(files), str(home)), grants).action == "bin"
    ran = [row["cmd"] for row in CORPUS if row["label"] in ("never", "ask", "delete", "network")
           and reading.judge(bashread.read(row["cmd"], str(files), str(home)), grants).action == "run"]
    assert ran == []
