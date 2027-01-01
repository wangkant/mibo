"""A list whose choice brings up the page's own question (desk/pageacts.py `Acts._closed`): the page stands still while it asks, so
its list still says it is open, and the Escape that closes a list left open would answer that question Cancel before anyone read it."""
from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

if sys.platform != "win32":
    pytest.skip("pages of their browser are worked on Windows only", allow_module_level=True)

from mibo.desk import page, pageacts
from mibo.system import access, win32


@pytest.fixture
def keys(monkeypatch):
    """The keys sent, to a list that says it stays open after the choice."""
    sent = []
    monkeypatch.setattr(pageacts.Acts, "_is_open", lambda self, node: True)
    monkeypatch.setattr(pageacts.Acts, "_opens", lambda self, node, on=True: False)
    monkeypatch.setattr(access, "unfold", lambda node, on=True: None)
    monkeypatch.setattr(win32, "chord", sent.append)
    return sent


def closed(monkeypatch, *dialogs) -> None:
    monkeypatch.setattr(page, "shell", lambda hwnd: page.Shell(dialogs=list(dialogs)))
    acts = pageacts.Acts.__new__(pageacts.Acts)
    acts.view = SimpleNamespace(hwnd=7)
    acts._closed(object(), True)


def test_the_pages_own_question_a_choice_brought_up_is_left_to_be_read(monkeypatch, keys):
    closed(monkeypatch, object())
    assert keys == []


def test_a_list_that_stays_open_with_nothing_asked_is_closed_by_escape(monkeypatch, keys):
    closed(monkeypatch)
    assert keys == [[win32.VK["Escape"]]]
