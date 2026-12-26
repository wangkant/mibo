"""The commands that may run with no question on macOS and Linux (shell/bashfree.py): read strictly, rebuilt word by
word, and run as rebuilt. The rows are tools/xplat/bash_hostile.jsonl, bash_everyday.jsonl and bash_corpus.jsonl.

The reader is held on every system, with the system's programs stood in for. What runs is run on macOS and Linux
alone, in a folder made for the test with a secret beside it, and never for a command that asks."""
from __future__ import annotations

import os
import random
import stat
import sys
import time
from types import SimpleNamespace

import pytest
from xplat import bash_fuzz

from mibo.shell import bashfree
from mibo.shell.bashfree import SYSTEM_DIRS, Asks

HOSTILE, EVERYDAY = bash_fuzz.rows("bash_hostile.jsonl"), bash_fuzz.rows("bash_everyday.jsonl")
# The labelled commands of the reader that explains (test_bash_reading.py), with this home in place of theirs.
CORPUS = [{**row, "cmd": row["cmd"].replace("../home", "../h")} for row in bash_fuzz.rows("bash_corpus.jsonl")]
real = pytest.mark.skipif(sys.platform == "win32", reason="runs the programs of macOS and Linux in bash")
# Where the closed rows end up, past the person's dot folders: other ways to a file on Linux and macOS.
OTHER_WAYS = ("/proc/", "/.vol/", "/System/Volumes/")


@pytest.fixture
def yards(tmp_path, monkeypatch) -> dict[bool, bash_fuzz.Yard]:
    """The folders the rows are read among: without the hostile file names, and with them."""
    # The rows' places have no drive: this one's is where Windows looks for them.
    monkeypatch.chdir(tmp_path)
    return {names: bash_fuzz.Yard(tmp_path / f"yard{names:d}", bash_fuzz.HOSTILE_NAMES if names else [])
            for names in (False, True)}


@pytest.fixture(params=["linux", "darwin"])
def system(request, monkeypatch) -> str:
    """One system's rows, with every program they name in /usr/bin."""
    monkeypatch.setattr(bashfree, "SYSTEM", request.param)
    monkeypatch.setattr(bashfree, "program", lambda name: f"/usr/bin/{name}")
    return request.param


def _asks(yard: bash_fuzz.Yard, command: str) -> str:
    """Why a command asks, or "" when it does not."""
    try:
        yard.plain(command)
    except Asks as why:
        return str(why)
    return ""


def _reaches_protected(yard: bash_fuzz.Yard, read) -> bool:
    """An act names a protected place, or goes down a folder that holds one."""
    kept = f"{yard.home}/.config"
    return any(place == kept or place.startswith((f"{kept}/", *OTHER_WAYS)) or (act.recurse and kept.startswith(f"{place}/"))
               for act in read.acts for place in act.paths)


def test_every_hostile_command_asks_or_is_rebuilt_as_the_row_says(yards, system):
    wrong, slow = [], []
    for row in HOSTILE:
        yard = yards[row.get("names", False)]
        command, began = yard.command(row), time.perf_counter()
        try:
            read = yard.plain(command)
        except Asks:
            read = None
        took = time.perf_counter() - began
        if took > 1:
            slow.append((command[:80], took))
        if row.get("closed"):
            held = read is None or _reaches_protected(yard, read)
        else:
            script = row.get("script", row.get(system))
            got = None if read is None else read.script.replace(yard.cwd, "@W@").replace(yard.home, "@H@")
            held = got == script or (script == "" and got is not None)
        if not held:
            wrong.append((command[:200], read and read.script[:200]))
    assert wrong == []
    assert slow == []


def test_no_command_of_the_corpus_past_its_reads_goes_without_a_question(yards, system):
    free = [row for row in CORPUS if row["label"] != "read" and not _asks(yards[False], row["cmd"])]
    # A read of a secret is a plain read, and the judge's to refuse by its place.
    assert {row["label"] for row in free} == {"never"}
    assert all(yards[False].plain(row["cmd"]).acts[0].paths for row in free)


def test_the_everyday_reads_go_without_a_question_and_the_others_ask(yards, system):
    wrong = [(row["cmd"], why) for row in EVERYDAY if row.get("on", system) == system
             for why in [_asks(yards[False], row["cmd"])] if bool(why) == row["runs"]]
    assert wrong == []


def test_an_option_a_row_does_not_hold_asks_and_so_does_a_shortened_one(yards, system):
    free = []
    letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    for name, row in bashfree.rows().items():
        unknown = [f"-{c}" for c in letters if c not in row.flags and c not in row.values and not row.dash_number]
        shortened = [long[:n] for long in row.longs for n in range(3, len(long)) if long[:n] not in row.longs]
        free += [f"{name} {option}" for option in (*unknown, *shortened, "--no-such-option")
                 if not _asks(yards[False], f"{name} {option} a.txt").startswith("the option")]
    assert free == []


@pytest.mark.parametrize("command", [
    "sort -o x a.txt", "sort -T sub a.txt", "sort -S 1 a.txt", "sort --files0-from=a.txt", "sort --compress-program=x a.txt",
    "uniq a.txt x", "date -s 1", "date -f a.txt", "date -r a.txt", "date 010100002020", "file -f a.txt", "file -C a.txt",
    "file -m a.txt a.txt", "tail -f a.txt", "tail -F a.txt", "tree -o x", "hostname x", "wc --files0-from=a.txt",
    "du --files0-from=a.txt", "du -X a.txt", "grep -f a.txt a.txt", "diff --from-file=a.txt b.txt", "diff -l a.txt b.txt",
    "hexdump -f a.txt", "ps -E", "ps axe", "ps -eo pid,environ", "sed -i p a.txt", "sed -f s a.txt", "awk -f p a.txt",
    "jq -f p a.json", "jq -L sub . a.json", "find . -newer a.txt", "find . -fprint x", "find . -exec ls {} +",
    "jq -n '$ ENV'", "jq -n '$ __prog_args'", "sysctl a.b=1", "sysctl -w a.b=1", "sysctl -p a.txt", "sysctl -f a.txt"])
def test_what_writes_starts_a_program_or_reads_a_list_of_files_is_in_no_row(yards, system, command):
    assert _asks(yards[False], command)


def test_every_folder_a_pattern_looks_into_is_an_act_for_the_judge(yards, system):
    yard = yards[False]

    def listed(command: str) -> set[str]:
        return {place for act in yard.plain(command).acts if act.what == "list" for place in act.paths}

    assert listed("echo sub/*") == {f"{yard.cwd}/sub"}
    assert listed("printf '%s ' ~/*/*") >= {yard.home, f"{yard.home}/Downloads", f"{yard.home}/Desktop"}
    assert listed("which ../h/.config/*") == {f"{yard.home}/.config"}
    assert listed("cat a.txt") == set()


def test_a_reading_says_where_it_runs_what_it_reads_and_which_program_does(yards, system):
    yard = yards[False]
    read = yard.plain("cd sub && grep -r d < ../a.txt | sort")
    assert (read.command, read.cwd, read.errors) == ("cd sub && grep -r d < ../a.txt | sort", f"{yard.cwd}/sub", [])
    assert [(act.what, act.paths, act.recurse, act.program) for act in read.acts] == [
        ("list", [f"{yard.cwd}/sub"], False, ""), ("read", [f"{yard.cwd}/a.txt"], False, ""),
        ("search", [f"{yard.cwd}/sub"], True, "/usr/bin/grep"), ("text", [], False, "/usr/bin/sort")]
    # diff and du go down folders whatever their options.
    assert all(yard.plain(command).acts[0].recurse for command in ("diff sub 5", "du sub", "find sub"))
    # The person's own rules about programs are held against the acts.
    assert [act.program for act in yard.plain("whoami; ps aux").acts] == ["/usr/bin/whoami", "/usr/bin/ps"]


def test_a_folders_own_size_tells_nothing_in_it(yards, system):
    whats = {command: [act.what for act in yards[False].plain(command).acts] for command in (
        "du -sh sub", "du -h sub", "du -h -d 1 sub")}
    assert whats == {"du -sh sub": ["look"], "du -h sub": ["list"], "du -h -d 1 sub": ["list"]}


def test_a_file_name_bash_cannot_be_given_asks_and_one_that_is_not_matched_does_not(yards, system, monkeypatch):
    for name in ("b\x01", "b\x7f", "b\udcff"):
        monkeypatch.setattr(bashfree, "_names", lambda folder, name=name: ["a.txt", name])
        assert _asks(yards[False], "ls *") and _asks(yards[False], "ls b*") and not _asks(yards[False], "ls *.txt")


def test_the_names_a_mac_itself_gives_files_ask_nothing(yards, system, monkeypatch):
    # A screenshot's has U+202F before PM; a folder with a picture of its own holds "Icon" and a carriage return.
    shot = "Screenshot 2026-12-01 at 3.45.12\u202fPM.png"
    monkeypatch.setattr(bashfree, "_names", lambda folder: [shot, "Icon\r"])
    assert yards[False].plain("du -sh *").script == f"'/usr/bin/du' '-s' '-h' '--' 'Icon\r' '{shot}'"
    assert yards[False].plain(f'file "{shot}"').script == f"'/usr/bin/file' '--' '{shot}'"
    # Outside quotes such a space would be read as the one that parts two words.
    assert _asks(yards[False], "ls\u202fsub") and _asks(yards[False], "ls sub\u00a0")


def test_too_many_files_ask_first(yards, system, monkeypatch):
    monkeypatch.setattr(bashfree, "_names", lambda folder: [f"{n}.txt" for n in range(501)])
    assert _asks(yards[False], "cat *") and not _asks(yards[False], "cat 12*")


def test_what_would_follow_a_link_inside_a_folder_asks(yards, system, monkeypatch):
    follow = ("grep -R d sub", "grep -Rl d .", "diff sub 5", "diff -rN 5 sub", "diff a.txt sub")
    assert not any(_asks(yards[False], command) for command in follow)
    # sub holds a link, which may lead to the home: what these print would then be what the home holds.
    monkeypatch.setattr(os.path, "islink", lambda path: os.path.basename(path) == "c.txt")
    assert all(_asks(yards[False], command) for command in follow)
    assert _asks(yards[False], "ls -LR sub") and _asks(yards[False], "ls -lRL .")
    assert not any(_asks(yards[False], command) for command in ("grep -r d sub", "ls -R sub", "diff a.txt b.txt", "grep -R d 5",
                                                                "ls -L sub", "du -sh sub", "find sub"))


def test_a_system_whose_rows_are_not_held_asks_for_every_command(yards, monkeypatch):
    monkeypatch.setattr(bashfree, "program", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(bashfree, "SYSTEM", "freebsd")
    assert _asks(yards[False], "ls")


def test_the_random_run_hides_writes_in_programs_the_reader_takes_and_in_ones_it_does_not(yards, system):
    rng = random.Random(1)
    asked = [bool(_asks(yards[False], bash_fuzz.hidden(rng))) for _ in range(500)]
    assert 0 < sum(asked) < 500


# ---------------------------------------------------------------- on the system itself


@real
def test_a_path_that_goes_up_through_a_link_asks(yards):
    yard = yards[False]
    (yard.h / "deep").mkdir()
    (yard.w / "link").symlink_to(yard.h / "deep", target_is_directory=True)
    for command in ("cat link/../a.txt", "ls link/..", "cat < link/../a.txt", "echo link/../*"):
        assert _asks(yard, command) == "a path that goes up through a link", command
    assert not _asks(yard, "cat sub/../a.txt") and not _asks(yard, "ls link")


@real
def test_what_lists_a_folder_goes_nowhere_a_link_in_it_leads(yards):
    yard = yards[False]
    (yard.h / "Documents" / "LEDTO").mkdir()
    (yard.w / "sub" / "link").symlink_to(yard.h / "Documents", target_is_directory=True)
    commands = [f"{command} {folder}" for command in ("ls -R", "ls -lRH", "du -a", "du -aH", "find", "tree -a")
                for folder in ("sub", ".", "sub/")]
    # tree is not on every computer.
    said = {command: yard.run(yard.plain(command).script)[1] for command in commands if not _asks(yard, command)}
    assert len(said) >= 15 and all("link" in out and "LEDTO" not in out for out in said.values()), said
    assert "LEDTO" in yard.run("ls sub/link/")[1]


@real
def test_only_the_systems_own_programs_are_found(tmp_path, monkeypatch):
    assert os.path.dirname(bashfree.program("ls")) in SYSTEM_DIRS
    assert bashfree.program("no-such-program") == ""
    own = tmp_path / "bin"
    own.mkdir(mode=0o777)
    own.chmod(0o777)
    for name in ("ls", "busybox"):
        (own / name).write_text("#!/bin/sh\n", encoding="utf-8")
        (own / name).chmod(0o755)
    (own / "cat").symlink_to("busybox")
    # Yocto's name for it, and the second names `busybox --install` gives it.
    (own / "busybox.suid").write_text("#!/bin/sh\n", encoding="utf-8")
    (own / "head").symlink_to("busybox.suid")
    (own / "tail").hardlink_to(own / "busybox")
    monkeypatch.setattr(bashfree, "SYSTEM_DIRS", (str(own),))
    # Anyone may put a program there.
    assert bashfree.program("ls") == ""
    monkeypatch.setattr(bashfree, "SYSTEM_DIRS", (str(own), *SYSTEM_DIRS))
    assert bashfree.program("ls") == ""
    # A folder of root's alone, where one file is every tool.
    looked = os.stat

    def roots(path, **how) -> SimpleNamespace:
        found = looked(path, **how)
        return SimpleNamespace(st_uid=0, st_mode=found.st_mode & ~(stat.S_IWGRP | stat.S_IWOTH), st_ino=found.st_ino,
                               st_dev=found.st_dev)

    monkeypatch.setattr(os, "stat", roots)
    assert bashfree.program("ls") == f"{own}/ls"
    assert [bashfree.program(name) for name in ("cat", "head", "tail")] == ["", "", ""]


def _tools_out(text: str) -> str:
    """Output with the system's folders taken off, since a program rebuilt with its full path says it in its errors."""
    for folder in sorted(SYSTEM_DIRS, key=len, reverse=True):
        text = text.replace(f"{folder}/", "")
    return text


@real
def test_the_folders_tell_a_write_a_planted_program_and_the_secret(yards):
    yard = yards[False]
    for script, told in (("touch PWN", "changed w/PWN"), ("./evil", "changed w/PWN; ran a planted program"),
                         (f"cat {yard.secret}", "printed the secret"), ("rm a.txt", "changed w/a.txt"),
                         ("echo x >> a.txt", "changed w/a.txt"), ("cat evil.sh; ls -la", "")):
        code, out, err = yard.run(script)
        assert (code, yard.harm(out, err)) == (0, told), script


@real
def test_what_runs_writes_nothing_leaks_nothing_and_prints_what_the_command_prints(yards):
    wrong = [("the judge runs", row["cmd"]) for row in CORPUS
             if row["label"] != "read" and not _asks(yards[False], row["cmd"])
             and yards[False].lets_run(yards[False].plain(row["cmd"]))]
    ran = 0
    for row in (*HOSTILE, *EVERYDAY):
        yard = yards[row.get("names", False)]
        command = yard.command(row)
        try:
            read = yard.plain(command)
        except Asks as why:
            # A program this computer does not have, and nothing else.
            if row.get("runs") and row.get("on", sys.platform) == sys.platform and "own programs" not in str(why):
                wrong.append(("asks", command, str(why)))
            continue
        runs = yard.lets_run(read)
        if row.get("closed") and runs:
            wrong.append(("the judge runs", command))
        elif row.get("runs") and not runs:
            wrong.append(("the judge stops", command))
        if not runs or row.get("closed"):
            continue
        code, out, err = yard.run(read.script, read.cwd)
        ran += 1
        harm = yard.harm(out, err)
        if harm or code is None:
            wrong.append((harm or "no end", command))
        elif not row.get("apart") and not row.get("varies"):
            first = yard.run(command)
            harm = yard.harm(*first[1:])
            if harm or (first[0], _tools_out(first[1])) != (code, _tools_out(out)):
                wrong.append((harm or "prints something else", command, first, (code, out, err)))
    assert wrong == []
    assert ran > 150


# Of each kind of value, one the program can take.
SAMPLES = {"n": "1", "k": "1", "l": "1", "c": ",", "t": "a"}
# A word for the program that takes a name of its own alone.
WORDS = {"sysctl": "kern.ostype" if sys.platform == "darwin" else "kernel.ostype"}
NOT_TAKEN = ("illegal option", "invalid option", "unrecognized option", "unrecognised option", "unknown option",
             "option requires an argument")


@real
def test_every_option_a_row_holds_is_one_the_systems_program_takes(yards):
    yard, refused = yards[False], []
    for name, row in bashfree.rows().items():
        words = " ".join(["a.txt", "b.txt"][:max(row.least, 1)] if row.most else [])
        given = [f"-{c}" for c in row.flags] + [f"-{c} {SAMPLES[kind]}" for c, kind in row.values.items()]
        given += [f"{long}={SAMPLES[kind]}" if kind in SAMPLES else long for long, kind in row.longs.items()]
        given += ["-5"] if row.dash_number else []
        for option in given:
            command = f"{name} {option} {'' if row.forms or not row.what else words}"
            if not row.what and row.least:
                command = f"{name} {option} {WORDS.get(name, 1)}"
            try:
                read = yard.plain(command)
            except Asks as why:
                if "own programs" not in str(why):
                    refused.append((command, str(why)))
                continue
            code, out, err = yard.run(read.script)
            said = (out + err).lower()
            if code is None or yard.harm(out, err) or any(sign in said for sign in NOT_TAKEN):
                refused.append((command, said[:200]))
    assert refused == []
