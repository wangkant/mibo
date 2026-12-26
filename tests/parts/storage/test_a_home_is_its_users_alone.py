"""The home is opened to its user alone (store/homeperms.py), whatever its parent folder grants, and what is made in it
later with it."""
from __future__ import annotations

import ctypes
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from mibo.store import homeperms


@pytest.mark.skipif(os.name == "nt", reason="Windows has access lists in place of a mode")
def test_its_mode_is_its_users_alone(tmp_path: Path) -> None:
    home = tmp_path / "home"
    homeperms.secure_home(home)
    assert stat.S_IMODE(home.stat().st_mode) == 0o700


def _access(path: Path) -> tuple[bool, set[tuple[str, str]]]:
    """Whether the access list is the path's own, and who may do everything there, each with how the entry came."""
    from mibo.shell import confine
    k32, adv = confine._api()
    held = ctypes.c_void_p()
    assert adv.GetNamedSecurityInfoW(str(path), 1, 4, None, None, None, None, ctypes.byref(held)) == 0
    said = confine._list_text(held)
    k32.LocalFree(held)
    whole = set(re.findall(r"\(A;(\w*);FA;;;([\w-]+)\)", said))
    assert said.count("(") == len(whole), said
    return said.startswith("D:P"), whole


@pytest.mark.skipif(os.name != "nt", reason="Windows' access lists")
def test_its_list_names_its_user_the_system_and_the_administrators_and_no_program_is_started(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    (home / "runtime").mkdir(parents=True)
    (home / "runtime" / "from before.txt").write_text("x", encoding="utf-8")

    def started(*args, **named):
        raise AssertionError(f"a program was started: {args}")
    monkeypatch.setattr(subprocess, "Popen", started)
    homeperms.secure_home(home)
    (home / "later.txt").write_text("x", encoding="utf-8")
    own, whole = _access(home)
    who = {name for _, name in whole}
    assert own and len(who) == 3 and {"SY", "BA"} < who and not {"WD", "AU", "BU"} & who
    assert whole == {("OICI", name) for name in who}
    for inside in (home / "runtime" / "from before.txt", home / "later.txt"):
        assert _access(inside) == (False, {("ID", name) for name in who})
