"""The signs of a sensitive window: a password manager's, a bank's or a mail client's by its program's kind, a
program whose kind could not be read, and, whatever the kind, a password field; and a display affinity other than none
is read as kept out of captures."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo.desk import kind
from mibo.safety import acting
from mibo.system import win32


def test_the_kinds_that_hold_money_passwords_or_mail_ask_and_a_password_field_asks_whatever_the_kind():
    assert [k for k in kind.KINDS if acting.sensitive_window(k)] == ["password_manager", "money", "mail"]
    assert acting.sensitive_window("") and acting.sensitive_window("other", password=True)


@pytest.mark.parametrize(("succeeded", "affinity", "excluded"), [
    (True, 0x00, False),  # WDA_NONE
    (True, 0x01, True),  # WDA_MONITOR
    (True, 0x11, True),  # WDA_EXCLUDEFROMCAPTURE
    (False, 0x00, False),  # the call failed: no affinity was read
])
def test_a_window_is_kept_out_of_captures_by_any_display_affinity_but_none(succeeded, affinity, excluded,
                                                                            monkeypatch):
    def get(hwnd, out):
        out._obj.value = affinity
        return int(succeeded)

    monkeypatch.setattr(win32, "user32", SimpleNamespace(GetWindowDisplayAffinity=get))
    assert win32.capture_excluded(7) is excluded
