"""The watch put on a page before anything is typed there (opheld.TYPED_WATCHED) names only kinds of request that the
oldest WebView2 runtime tried takes. It refuses the whole watch for one it does not know, and nothing is typed unwatched."""
from __future__ import annotations

from mibo.web.opheld import TYPED_WATCHED

# Each named alone to version 131, the one on GitHub's windows-2022 runners; it refused EventSource.
TAKEN = {"Document", "XHR", "Fetch", "Ping", "Other", "Image", "Script", "Stylesheet", "Font", "Media"}


def test_the_watch_names_no_kind_an_older_runtime_refuses():
    assert {pattern["resourceType"] for pattern in TYPED_WATCHED} == TAKEN
