"""The structural signs of a sensitive window: a password field makes an ordinary name ask, and a display affinity
other than none is read as kept out of captures."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("the app operates other programs on Windows only", allow_module_level=True)

from mibo import acting
from mibo.desk import win32


def test_the_signs_ask_whatever_the_name_and_the_words_still_ask_without_them():
    assert not acting.sensitive_window("Kontor", "Kontor.exe", "Сводка")
    assert acting.sensitive_window("Kontor", "Kontor.exe", "Сводка", password=True)
    assert acting.sensitive_window("Outlook", "outlook.exe", "收件箱")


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
