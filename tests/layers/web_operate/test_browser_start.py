"""The installed browser starts where Windows has put a compatibility layer on the app's process: Edge would start
itself again without the layer and end, taking the pipe the app drives it over."""
from __future__ import annotations

import asyncio

import pytest

from mibo.web import installed_browser


@pytest.mark.browser
def test_the_browser_starts_under_a_windows_compatibility_layer(tmp_path, monkeypatch):
    if not installed_browser.find_browser():
        pytest.skip("no Edge, Chrome or Chromium installed here")
    monkeypatch.setenv("__COMPAT_LAYER", "DetectorsAppHealth")
    browser = installed_browser.Browser(tmp_path / "profile")

    async def pages() -> int:
        try:
            return len((await browser.start()).pages)
        finally:
            await browser.stop()

    assert asyncio.run(pages()) == 1
