"""The person's interests the sources are drawn toward: what they ticked and what they said they like, never what
they said they do not want."""
from __future__ import annotations

from datetime import datetime, timezone

from mibo.feed import profile
from mibo.feed.sources import catalog

NOON = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc).timestamp()


def test_interests_come_from_what_the_owner_said_they_like_never_a_dislike(tmp_path):
    runtime = tmp_path / "runtime"
    # Nothing said and nothing ticked: no interest.
    assert catalog.interests(runtime) == []
    profile.like(runtime, "sailing small boats", NOON)
    assert catalog.interests(runtime) == ["sailing small boats"]
    profile.dislike(runtime, "赛车", "topic", NOON, words="不喜欢看赛车")
    profile.like(runtime, "一部讲完整个赛车季的长纪录片", NOON)
    assert profile.search_topics(runtime) == ["sailing small boats"]
    assert catalog.interests(runtime) == ["sailing small boats"]
