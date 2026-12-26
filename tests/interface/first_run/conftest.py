"""What the first run's tests share."""
from __future__ import annotations

import pytest

from mibo.panels import detect


@pytest.fixture(autouse=True)
def _a_stand_in_server_is_waited_for(request, monkeypatch) -> None:
    """A stand-in model server on a runner with much to do answers later than a person would be kept waiting."""
    if "local_server" in request.fixturenames:
        monkeypatch.setattr(detect, "PROBE_S", 20)
        monkeypatch.setattr(detect, "ANSWER_S", 30)
