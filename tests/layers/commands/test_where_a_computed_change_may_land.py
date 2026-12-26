"""A place a PowerShell command works out as it runs (shell/paths.py): what Windows and PowerShell tell by a name written out, and
places joined of known parts, are the places they are; else the reading says which folders the change stays in, when all it is made
of is a listing's items, what they are called, plain names, numbers and dates, and none when any part may hold anything.

Nothing runs: the commands are read."""
from __future__ import annotations

import os
import sys

import pytest

from mibo.shell import read as reading

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="read.py reads commands with Windows PowerShell's parser")

KNOWN = [
    ("Set-Content (Join-Path $env:TEMP 'a.txt') x", r"{TEMP}\a.txt"), ("Set-Content ($env:TEMP + '\\a.txt') x", r"{TEMP}\a.txt"),
    ('$d = $env:TEMP; Set-Content "$d\\a-$(\'b\').txt" x', r"{TEMP}\a-b.txt"), ("Set-Content $env:TEMP\\a.txt x", r"{TEMP}\a.txt"),
    ("Set-Content ([IO.Path]::Combine($env:TEMP, 'b', 'a.txt')) x", r"{TEMP}\b\a.txt"),
    ("$p = Join-Path (Split-Path (Join-Path $env:TEMP 'b\\c')) 'a.txt'; Set-Content $p x", r"{TEMP}\b\a.txt"),
    ("Set-Content ([Environment]::GetEnvironmentVariable('TEMP') + '\\a.txt') x", r"{TEMP}\a.txt"),
]
WITHIN = [
    ("foreach ($f in Get-ChildItem -File) { Rename-Item $f.FullName ('trip-' + $f.Name) }", ["."]),
    ("$i = 1; Get-ChildItem *.jpg | ForEach-Object { Copy-Item a.txt (\"img{0:D3}.jpg\" -f $i); $i++ }", ["."]),
    ("Get-ChildItem *.txt | ForEach-Object { Copy-Item $_.FullName (Join-Path 'sub' $_.Name) }", [".", "sub"]),
    ("Get-ChildItem sub | ForEach-Object { Set-Content ($_.FullName + '.bak') x }", ["sub"]),
    ("$files = Get-ChildItem sub -File; foreach ($f in $files) { Set-Content \"$($f.DirectoryName)\\$($f.BaseName).txt\" x }", ["sub"]),
    ("Set-Content \"log-$(Get-Date -Format yyyy-MM-dd).txt\" x", ["."]),
    ("'x' > ((Get-Date).Year.ToString() + '.txt')", ["."]),
    ("Get-ChildItem *.jpg | ForEach-Object { Move-Item $_.FullName (Join-Path $_.Name.Split('_')[0] $_.Name) }", ["."]),
    # A name written out for what a computed folder holds, or for the folder itself, is one of the places it may be.
    ("Get-ChildItem -Directory | ForEach-Object { Set-Content (Join-Path $_.FullName '.npmrc') x }", [".", ".npmrc"]),
    ("Get-ChildItem *.json | ForEach-Object { Copy-Item $_.FullName (Join-Path '.vscode' $_.Name) }", [".", ".vscode"]),
]
ANYWHERE = [
    "Set-Content (Get-Content where.txt) x", "$n = Get-Content w; Set-Content $n x", "Import-Csv map.csv | ForEach-Object { Move-Item $_.Old $_.New }",
    "foreach ($x in 'a', '..\\b') { Set-Content (Join-Path $x 'f.txt') x }", "Get-ChildItem | ForEach-Object { Set-Content ('..\\' + $_.Name) x }",
    "Get-ChildItem | ForEach-Object { Set-Content ($_.Name -replace '_', '\\') x }", "Get-ChildItem | ForEach-Object { Set-Content $_.Parent.FullName x }",
    "function Join-Path { 'D:\\x' }; Set-Content (Join-Path $env:TEMP 'a.txt') x", "Set-Variable PROFILE (Get-Content w); Set-Content $PROFILE x",
    "Get-ChildItem | Select-Object -ExpandProperty Target | ForEach-Object { Set-Content $_ x }",
    "$p = 'n.txt'; foreach ($i in 1, 2) { Set-Content $p x; $p = '..\\v.txt' }",
    "Get-ChildItem | ForEach-Object { Set-Content ([IO.Path]::Combine($_.Name.Split('_'))) x }",
    "$d = 'sub'; Set-Item variable:d (Get-Content w); Set-Content \"$d\\a.txt\" x",
]


def changes(command: str, folder) -> list:
    return [act for act in reading.read(command, str(folder)).acts if act.write or act.dest or (act.unresolved and act.kind != "read")]


@pytest.mark.parametrize(("command", "place"), KNOWN)
def test_a_place_of_known_parts_is_that_place(tmp_path, command, place):
    (act,) = changes(command, tmp_path)
    assert [path.lower() for path in act.paths] == [place.format(TEMP=os.environ["TEMP"]).lower()] and not act.unresolved


@pytest.mark.parametrize(("command", "within"), WITHIN)
def test_a_computed_place_says_which_folders_it_stays_in(tmp_path, command, within):
    (tmp_path / "sub").mkdir()
    (act,) = changes(command, tmp_path)
    assert act.unresolved and set(act.within) == {os.path.normpath(tmp_path / name) for name in within}, act.within


@pytest.mark.parametrize("command", ANYWHERE)
def test_a_place_any_part_of_which_may_hold_anything_may_be_anywhere(tmp_path, command):
    for act in changes(command, tmp_path):
        assert act.unresolved and act.within == [], command
