"""The reason a write to a protected place is asked names what loads it: a tool's config file is not said to run
when a shell starts. The reason reaches the model and the log (read._system_places)."""
from __future__ import annotations

import pytest

from mibo.shell.grants import CODE_PROTECTED_NAMES, Grants, norm


@pytest.mark.parametrize("name", CODE_PROTECTED_NAMES)
def test_a_tools_config_file_is_asked_for_what_loads_it(tmp_path, name):
    places = Grants(tmp_path / "home" / "runtime" / "desktop", tmp_path / "home").places
    why = places.runs_later(norm(tmp_path / "project" / name))
    assert why == f"{name} is loaded by a tool that runs code"
