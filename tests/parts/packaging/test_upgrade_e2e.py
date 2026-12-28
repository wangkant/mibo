"""tools/upgrade_e2e.py: what an older release has no such thing for is left out of what the new one must show, and only
by the refusal that says so."""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def tool():
    path, before = list(sys.path), set(sys.modules)
    sys.path[:0] = [str(ROOT / "tools")]
    try:
        spec = importlib.util.spec_from_file_location("upgrade_e2e", ROOT / "tools" / "upgrade_e2e.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.path[:] = path
        for name in set(sys.modules) - before:
            del sys.modules[name]


class Release:
    """An older release's page that refuses one route with `refusal`, and reads back whatever was made."""

    def __init__(self, tool, refused: str, refusal: dict, home: Path) -> None:
        self.tool, self.refused, self.refusal, self.home = tool, refused, refusal, home

    def _call(self, path: str, payload: dict | None) -> object:
        if path == self.refused:
            raise urllib.error.HTTPError(path, 400, "", {}, io.BytesIO(json.dumps(self.refusal).encode()))
        return {"id": "chat-1"}

    def post(self, path: str, payload: dict, absent: str | None = None) -> object:
        return self.tool.App.post(self, path, payload, absent)

    def get(self, path: str) -> object:
        # Every mark, as each route's answer holds it.
        return {"marks": [mark for row in self.tool.MADE for mark in row[4] if not mark.startswith('"')],
                "lang": "en", "on": False}

    def said(self) -> str:
        return ""


def test_a_release_without_ones_own_character_is_not_asked_to_show_it(tool, tmp_path):
    release = Release(tool, "character", {"error": "invalid_character"}, tmp_path)
    _, made = tool.fill(release, "http://model")
    assert "a character" not in [what for what, _, _ in made]
    assert len(made) == len(tool.MADE) - 1


def test_another_refusal_of_the_same_route_still_fails(tool, tmp_path):
    release = Release(tool, "character", {"error": "name_required"}, tmp_path)
    with pytest.raises(SystemExit, match="character answered 400"):
        tool.fill(release, "http://model")
