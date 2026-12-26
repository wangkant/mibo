"""What the settings' tests share."""
from __future__ import annotations

import pytest

from mibo.window import shortcut


@pytest.fixture(autouse=True)
def _the_links_are_as_windows_is_said_to_tell(request, monkeypatch) -> None:
    """A test that stands in what Windows says of the links in its `places` lays none of them there as a file."""
    if "places" in request.fixturenames:
        monkeypatch.setattr(shortcut, "linked", lambda: True)
