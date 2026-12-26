"""A command is judged and said by the acts read in it, never by a word in a file's name or a switch of another command: in the
full set a rename, a move into a folder and a new encoding are no "system" step; what changes something leads the step's line,
a script is named and not its interpreter, git by what it does; plain code that no reader follows is not called obfuscated,
and .NET's own assemblies load. What only takes away what starts by itself is no access given. (2026-12-24: photos renamed from
"mail-1" asked in red as data sent over the network, and a step that rewrote every file read as looking at them.)"""
from __future__ import annotations

import sys

import pytest

from mibo.shell import bashread, older, words
from mibo.shell import read as reading
from mibo.shell.acts import DROPPED, FOR_GOOD, Reading, loses, never, stays

WINDOWS = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")
POSIX = pytest.mark.skipif(sys.platform == "win32", reason="POSIX places")


def read(command: str, folder) -> Reading:
    return reading.read(command, str(folder)) if sys.platform == "win32" else bashread.read(command, str(folder), str(folder))


@pytest.fixture
def place(tmp_path):
    for name in ("mail-1.txt", "mail-2.txt", "a.py", "fix.py", "setup-old.txt"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("command", [
    pytest.param("Get-ChildItem mail-*.txt | Rename-Item -NewName { $_.Name -replace 'mail', 'letter' }", marks=WINDOWS),
    pytest.param("New-Item -ItemType Directory -Force old; Move-Item mail-1.txt old -Force", marks=WINDOWS),
    pytest.param("(Get-Content mail-1.txt) | Set-Content mail-1.txt -Encoding utf8", marks=WINDOWS),
    pytest.param("for f in mail-*.txt; do mv \"$f\" \"letter-$f\"; done", marks=POSIX),
    pytest.param("mkdir -p old && mv mail-1.txt old/", marks=POSIX)])
def test_a_word_in_a_name_or_a_plain_switch_makes_no_system_step(place, command):
    read_ = read(command, place)
    assert older.Older().system(reading.Verdict("ask", [a for a in read_.acts if a.kind != "read"]), command, None) is None


def test_the_words_of_a_program_nobody_reads_still_do():
    program = reading.Act("program", "program", "runs", name="robocopy a b /MIR", args=["a", "b", "/MIR"])
    assert older.Older().system(reading.Verdict("ask", [program]), program.name, None) == "system" and loses(program)
    named = reading.Act("program", "script", "runs", name="python mail.py --notes setup.md")
    assert older.Older().system(reading.Verdict("ask", [named]), named.name, None) is None and not loses(named)


@pytest.mark.parametrize(("words_", "taken"), [
    (["clean", "-fd"], True), (["clean", "-n"], False), (["reset", "--hard", "origin/main"], True), (["reset", "HEAD~1"], False),
    (["checkout", "--", "."], True), (["checkout", "main"], False), (["stash", "clear"], True), (["stash"], False), (["pull"], False),
    # (2026-12-24: git's own options before its word hid a deletion, and a file taken out of the next commit was called one.)
    (["-C", "site", "clean", "-fd"], True), (["-c", "color.ui=never", "reset", "--hard"], True), (["restore", "a.txt"], True),
    (["restore", "--staged", "a.txt"], False), (["restore", "--staged", "--worktree", "a.txt"], True), (["rm", "--cached", "a.txt"], False),
    (["rm", "a.txt"], True)])
def test_what_git_takes_away_is_told_by_its_whole_words(words_, taken):
    assert loses(reading.Act("program", "program", "runs git", name="git", program="git", args=words_)) is taken


SAID = {
    "a rewrite of many": pytest.param("Get-ChildItem *.py | ForEach-Object { (Get-Content $_) -replace \"`t\", '    ' | Set-Content $_ }", "Write", marks=WINDOWS),
    "a script": ("python fix.py" if sys.platform == "win32" else "python3 fix.py", "Run the script fix.py"),
    "a module": (f"python{'' if sys.platform == 'win32' else '3'} -m http.server 8000", "Run the script http.server"),
    "git": ("git clean -fd", "Run git clean"),
    "git in another folder": ("git -C site clean -fd", "Run git clean"),
    "a container's volumes": ("docker volume prune -f", "Run docker volume prune"),
    "a hyphened name": ("docker-compose down -v", "Run docker compose down"),
    "a listing beside a move": pytest.param("Get-ChildItem; Get-Content a.py; Move-Item mail-1.txt old.txt", "“mail-1.txt”", marks=WINDOWS),
    "the same in bash": pytest.param("ls; cat a.py; mv mail-1.txt old.txt", "“mail-1.txt”", marks=POSIX),
}


@pytest.mark.parametrize(("command", "first"), [*SAID.values()], ids=SAID)
def test_what_changes_something_leads_the_steps_line(place, command, first):
    said = words.summary(read(command, place), "en", "card")
    assert first in said and not said.startswith(("List", "Read", "Get")), said


@WINDOWS
def test_a_letter_printed_and_a_name_given_to_files_are_said_as_they_are(place):
    assert words.summary(read("Get-Content a.py | Out-Printer", place), "en", "ed") == "Read “a.py”, then sent the files to the printer"
    assert words.summary(read("schtasks /delete /tn Backup /f", place), "en", "ed") == "Changed the system with schtasks"
    assert words.summary(read("Get-ChildItem *.txt | Rename-Item -NewName { 'a_' + $_.Name }", place), "en", "ed") == (
        "Listed all .txt files, then renamed all .txt files")
    many = read("Get-ChildItem -Recurse -File | ForEach-Object { Rename-Item $_.FullName ('a_' + $_.Name) }", place)
    assert "files in files" not in words.summary(many, "en", "ed")
    for command in ("Remove-LocalUser old", "net user old /delete"):
        # What it deletes no undo restores: it is asked as that, and is no setting that starts something later.
        assert any(DROPPED.search(a.why) for a in read(command, place).acts), command


@WINDOWS
@pytest.mark.parametrize(("command", "what"), [
    ("Add-Type -TypeDefinition 'public class A {}'", "unreadable"), ("(New-Object -ComObject WScript.Shell).SendKeys('x')", "unreadable"),
    ("powershell -EncodedCommand ZABpAHIA", "hidden")])
def test_plain_code_that_no_reader_follows_is_not_called_obfuscated(place, command, what):
    acts = [a for a in read(command, place).acts if a.kind == "hidden"]
    assert acts and {a.what for a in acts} == {what} and all(map(never, acts))
    refused = words.refused(reading.Verdict("refuse", acts), "en")
    assert ("can't analyze in advance" in refused) is (what == "unreadable") and ("obfuscated" in refused) is (what == "hidden")


@WINDOWS
def test_an_assembly_of_net_s_own_loads_and_its_types_are_read_as_any_other(place):
    acts = read("Add-Type -AssemblyName System.Drawing; $i = [System.Drawing.Image]::FromFile(\"$PWD\\a.png\"); $i.Save(\"$PWD\\b.png\")", place).acts
    assert not [a for a in acts if a.kind == "hidden"] and any(a.kind == "unknown" for a in acts)
    assert [a.kind for a in read("Add-Type -AssemblyName Microsoft.VisualBasic", place).acts] == ["hidden"]


@pytest.mark.parametrize("command", [
    pytest.param("Get-Content a.py | Out-Printer", marks=WINDOWS), pytest.param("Restart-Service Spooler", marks=WINDOWS),
    pytest.param("Remove-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -Name Spotify", marks=WINDOWS),
    pytest.param("schtasks /delete /tn Backup /f", marks=WINDOWS), pytest.param("schtasks /change /tn Backup /disable", marks=WINDOWS),
    pytest.param("systemctl --user disable spotify", marks=POSIX), pytest.param("systemctl restart cups", marks=POSIX),
    pytest.param("crontab -r", marks=POSIX), pytest.param("launchctl remove com.old.helper", marks=POSIX)])
def test_taking_away_what_starts_by_itself_is_not_adding_to_it(place, command):
    system = [a for a in read(command, place).acts if a.kind == "system"]
    assert system and not any(map(stays, system)) and not any(map(never, system))


@pytest.mark.parametrize("command", [
    pytest.param("schtasks /create /tn x /tr calc /sc daily", marks=WINDOWS),
    pytest.param("New-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -Name A -Value calc", marks=WINDOWS),
    pytest.param("systemctl --user enable x.service", marks=POSIX)])
def test_adding_to_it_still_is(place, command):
    assert any(stays(a) for a in read(command, place).acts if a.kind == "system")


def test_the_bin_emptied_is_read_as_what_nothing_restores(place):
    command = "Clear-RecycleBin -Force" if sys.platform == "win32" else "gio trash --empty"
    assert [a.what for a in read(command, place).acts if a.kind == "unknown"] == ["empty_bin"] and "empty_bin" in FOR_GOOD
