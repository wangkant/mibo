"""Which words of what the app keeps of the person give them away in outgoing text (review.kept_in): the lines they
typed lately say which pairs and words are too common to give anyone away (review.common_terms, after Elasticsearch's
common terms query), never a list; with no chat to tell, none is."""
from __future__ import annotations

from mibo.safety import review


def test_a_pair_or_word_is_common_past_one_line_in_a_hundred_counted_over_a_thousand_at_least():
    few = ["今天天气不错", "nice weather today"] * 10 + ["其他的话"] * 5  # copy: voice
    assert not {"天气", "weather"} & review.common_terms(few)  # copy: voice
    assert {"天气", "weather"} <= review.common_terms([*few, "天气真好", "weather again"])  # copy: voice
    many = ["今天天气不错"] * 25 + ["其他的话"] * 2475  # copy: voice
    assert "天气" not in review.common_terms(many)  # copy: voice
    assert "天气" in review.common_terms([*many, "天气"])  # copy: voice


def test_only_a_kept_lines_words_their_chat_does_not_use_all_the_time_give_it_away():
    chat = ["上海今天下雨"] * 11  # copy: voice
    kept = review.Kept(["住在上海闵行区"], chat)  # copy: voice
    assert review.kept_in("上海今天下雨了", kept) == []  # copy: voice
    assert review.kept_in("我也住闵行", kept) == ["闵行"]  # copy: voice
    # With no chat of theirs, nothing is common.
    assert review.kept_in("上海今天下雨了", ["住在上海闵行区"]) == ["上海"]  # copy: voice


def test_a_kept_line_made_of_common_words_alone_gives_it_away_only_whole():
    kept = review.Kept(["Lin Xiao"], ["Lin Xiao, good morning"] * 11)
    assert review.kept_in("Lin Xiao here, great video", kept) == ["lin", "xiao"]
    assert review.kept_in("Xiao here, great video", kept) == []


def test_a_run_of_digits_is_never_common():
    kept = review.Kept(["手机13812345678"], ["我的手机13812345678"] * 50)  # copy: voice
    assert review.kept_in("有事打 13812345678", kept) == ["13812345678"]  # copy: voice
