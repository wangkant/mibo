"""The platforms the person chose (“Recommendation preferences”) as a preference, not a filter: a lift in the sources' prior
shared among a platform's lists that the person reads."""
from __future__ import annotations

import pytest

from mibo.feed import reactions as feed
from mibo.feed.sources import weights
from mibo.feed.sources.base import Source


def source(key: str, platform: str = "", lang: str = "zh") -> Source:
    return Source(key, key, "", "video", None, lang=lang, platform=platform)


def test_a_chosen_platform_lifts_its_sources_prior_shared_among_its_lists():
    listed = [source("bili-a", "bilibili.com"), source("bili-b", "bilibili.com"), source("douyu-hot", "douyu.com"),
              source("news")]
    prior = {row["source"].key: row["prior"] for row in weights.weigh(listed, {}, "zh")}
    assert prior == dict.fromkeys(prior, 1.0)
    chosen = {row["source"].key: row["prior"]
              for row in weights.weigh(listed, {}, "zh", platforms={"bilibili.com", "douyu.com"})}
    assert chosen == {"bili-a": 1 + weights.PLATFORM / 2, "bili-b": 1 + weights.PLATFORM / 2,
                      "douyu-hot": 1 + weights.PLATFORM, "news": 1.0}


def test_a_chosen_platform_is_shared_only_among_the_lists_in_languages_the_person_reads():
    listed = [source("apple-zh", "apple.com"), source("apple-de", "apple.com", "de"), source("apple-fr", "apple.com", "fr")]
    prior = {row["source"].key: row["prior"] for row in weights.weigh(listed, {}, "zh", platforms={"apple.com"})}
    assert prior == {"apple-zh": 1 + weights.PLATFORM, "apple-de": weights.OTHER_LANG, "apple-fr": weights.OTHER_LANG}


def test_a_saved_platform_the_registry_no_longer_knows_is_left_out(tmp_path):
    runtime = tmp_path / "runtime"
    feed.keep_platforms(runtime, ["bilibili.com", "gone.example"])
    assert feed.load_platforms(runtime) == ["bilibili.com"]


def test_an_unknown_platform_is_refused_and_one_chosen_twice_is_kept_once():
    assert feed.clean_platforms(["douyin.com", "bilibili.com", "douyin.com"]) == ["douyin.com", "bilibili.com"]
    for wrong in (["evil.example"], ["douyin.com", 3], "douyin.com", None):
        with pytest.raises(ValueError, match="feed_platforms"):
            feed.clean_platforms(wrong)
