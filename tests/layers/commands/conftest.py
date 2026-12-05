"""What the command tests share."""
from __future__ import annotations

import pytest

from mibo.shell import read as reading
from mibo.shell import run as running


@pytest.fixture(scope="module")
def kept_powershells():
    """Windows PowerShell's parser and the confined PowerShells waiting for a command, kept for a whole module and
    closed after its last test: each test's app closes them as it stops (shell/panel.py mount), and the next test
    would start them again, about 20 s on CI. For a module none of whose tests is about their start and none of
    which changes what a waiting PowerShell keeps from the environment (run.ENV_KEPT)."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(reading.PARSER, "close", lambda: None)
        patch.setattr(running.SPARE, "close", lambda: None)
        yield
    reading.PARSER.close()
    running.SPARE.close()
