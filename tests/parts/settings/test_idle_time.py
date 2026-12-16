"""How long the person has been still (activity.idle), read from the system and nothing else."""
from __future__ import annotations

import sys

import pytest

from mibo.system import activity


@pytest.mark.skipif(sys.platform != "win32", reason="GetLastInputInfo")
def test_the_idle_time_is_read_on_windows():
    idle = activity.idle()
    assert isinstance(idle, float) and 0 <= idle < 50 * 24 * 3600
