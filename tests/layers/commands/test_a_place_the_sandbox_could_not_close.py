"""Settings says that commands may still get at a place only where that is so (shell/guards.py Keeper.open_places): a key
no guard could be put on is named while this account may write it, and not where Windows itself lets the account only
read it, as it does the person's Policies key on every computer. A stand-in key; nothing real is guarded."""
from __future__ import annotations

import sys

import pytest
from harness.guard_standin import keys, lay_out

from mibo.shell import confine, guards

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="these are Windows' own limits on a command")
ONLY_READ = "D:P(A;CIOI;KR;;;WD)"


def test_a_key_the_account_may_only_read_is_no_place_a_command_gets_at(tmp_path, monkeypatch):
    laid, real = lay_out(tmp_path), guards._add
    with keys(monkeypatch, tmp_path):
        policies = next(place.path for place in guards.places(laid["home"]) if place.path.endswith(r"\Policies"))

        def add(path, *rest, **named):
            if path == policies:
                raise confine.Unconfined(5, "stand-in: Windows takes no entry on it")
            return real(path, *rest, **named)

        monkeypatch.setattr(guards, "_add", add)
        keeper = guards.Keeper(laid["home"])
        keeper.keep()
        assert keeper.open_places() == [policies]
        was = guards.sddl(policies, "key")
        guards._write(policies, "key", ONLY_READ)
        closed = keeper.open_places()
        guards._write(policies, "key", was)
        assert closed == [] and keeper.open_places() == [policies]
