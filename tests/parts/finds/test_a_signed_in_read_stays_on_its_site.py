"""The signed-in reader (window/signedread.py) reads with the person's session on one site: its hidden view is sent
to an address of that site alone, and an address of another site is refused before anything navigates."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from mibo.web import tabs
from mibo.window import signedread


def hidden() -> tuple[signedread._Hidden, list[str]]:
    """A _Hidden for a.example with no view: the reader's form runs what it is handed, but making the view; the core
    records where it is sent and has loaded it at once."""
    went: list[str] = []
    reader = SimpleNamespace(ui=lambda work: None if getattr(work, "__name__", "") == "_make" else work())
    view = signedread._Hidden(reader, "https://a.example/start")

    def navigate(url: str) -> None:
        went.append(url)
        view.core.Source = url
        view.loaded.set()

    view.core = SimpleNamespace(Navigate=navigate, Source="")
    return view, went


def test_an_address_of_another_site_is_refused_and_never_navigated_to():
    view, went = hidden()
    with pytest.raises(tabs.TabError):
        view.goto("https://b.example/")
    assert went == []


def test_an_address_of_its_own_site_is_navigated_to():
    view, went = hidden()
    assert view.goto("https://a.example/inbox", timeout=5) == "https://a.example/inbox"
    assert went == ["https://a.example/inbox"]
