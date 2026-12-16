"""How remembered lines are ranked for recall (recall/person.py, recall/chatlog.py): BM25 over the pool, Chinese by
two-character pieces, a newer line before an older one, relevance, recency and importance weighed alike as Generative
Agents weighs them, a kept fact's vector when an embedding model is set, and the embedding cache keeping only what is
used."""
from __future__ import annotations

from mibo.model import embeddings
from mibo.recall import personview
from mibo.text import ranking
from mibo.text.textproc import focus_tokens

DAY = 86400.0


def test_the_lexical_signal_is_bm25_over_the_pool() -> None:
    docs = [("deploy x1", ""), ("chatter 1", ""), ("others z2", "")]
    lex = ranking.Lexicon({"deploy"}, docs)
    scores = [lex.score(d, (1.0, 0.3)) for d in docs]
    # One term of average rarity in a row of average length counts 1.0.
    assert scores[0] > 0 and scores[1] == scores[2] == 0.0
    assert abs(scores[0] - 1.0) < 1e-9, scores

    docs = [("rare aa", ""), ("common a", ""), ("common b", ""), ("common c", "")]
    lex = ranking.Lexicon({"rare", "common"}, docs)
    assert lex.score(docs[0], (1.0, 0.3)) > lex.score(docs[1], (1.0, 0.3)), "a rare term outweighs a common one"
    assert lex.score(("rare", ""), (1.0, 0.3)) > lex.score(("", "rare"), (1.0, 0.3)), "the first field counts most"
    assert ranking.Lexicon(set(), docs).score(docs[0], (1.0, 0.3)) == 0.0

    zh_docs = [("服务器又挂了",), ("今天吃什么",)]
    zh = ranking.Lexicon(focus_tokens("服务器挂了怎么办", "zh"), zh_docs)
    assert zh.score(zh_docs[0], (1.0,)) > 0 == zh.score(zh_docs[1], (1.0,))


def test_a_newer_line_ranks_before_an_older_one_that_says_the_same() -> None:
    assert (ranking.recency(0, 14), ranking.recency(14 * DAY, 14), ranking.recency(28 * DAY, 14)) == (1.0, 0.5, 0.25)
    assert ranking.recency(-30 * DAY, 14) == 1.0, "a time in the future counts as now"
    weights = ranking.MEMORY_WEIGHTS
    assert ranking.score(weights, lexical=1.0, age_s=DAY) > ranking.score(weights, lexical=1.0, age_s=30 * DAY)


def test_relevance_recency_and_importance_weigh_alike_each_scaled_over_the_pool() -> None:
    # Generative Agents: each part min-max scaled to [0, 1], all alphas 1 (arXiv 2304.03442).
    scores = ranking.retrieval_scores([2.0, 0.0, 1.0], [0.5, 1.0, 0.25], [0.5, 0.0, 1.0])
    assert scores == [1.0 + 0.25 / 0.75 + 0.5, 1.0, 0.5 + 0.0 + 1.0]
    assert ranking.retrieval_scores([3.0, 3.0], [1.0, 1.0], [0.5, 0.5]) == [0.0, 0.0], "no part tells them apart"


def test_a_fact_found_by_its_meaning_ranks_first_only_with_an_embedding_model() -> None:
    # "I moved to Shanghai" shares no word with "lives in Hangzhou": only a vector finds it.
    now = 1_764_000_000.0
    rest = [{"id": "f1", "text": "住在杭州", "at": now - 10 * DAY, "imp": 3},  # copy: voice
            {"id": "f2", "text": "喜欢在周末打羽毛球", "at": now - DAY, "imp": 3},  # copy: voice
            {"id": "f3", "text": "养了一只橘猫", "at": now - 100 * DAY, "imp": 3}]  # copy: voice
    vectors = {"住在杭州": [1.0, 0.0], "喜欢在周末打羽毛球": [0.0, 1.0], "养了一只橘猫": [0.0, 1.0]}  # copy: voice

    def ranked(similar) -> list[str]:
        return [f["text"] for f in personview._ranked(rest, [], "我搬到上海了", "zh", now, similar)[0]]  # copy: voice
    assert ranked(None)[0] == "喜欢在周末打羽毛球"  # copy: voice
    assert ranked(lambda text: ranking.cosine([1.0, 0.0], vectors[text]))[0] == "住在杭州"  # copy: voice


def test_the_embedding_cache_keeps_only_the_vectors_still_used(tmp_path) -> None:
    cache = embeddings.EmbeddingCache(tmp_path)
    vec = embeddings.unit([1.0, 2.0])
    cache.put("other-model", {"k1": vec}, persist=True)
    assert embeddings.EmbeddingCache(tmp_path).get("m", "k1") is None, "another model's vectors are not this one's"
    cache.put("m", {f"k{i}": vec for i in range(150)}, persist=True)
    cache.put("m", {"query": vec}, persist=False)
    cache.prune("m", {"k1", "k2"})
    assert cache.db.read("SELECT model, key FROM embeddings ORDER BY key") == [("m", "k1"), ("m", "k2")]
    fresh = embeddings.EmbeddingCache(tmp_path)
    assert list(fresh.get("m", "k1")) == list(vec) and fresh.get("m", "k3") is None
    assert fresh.get("m", "query") is None, "a query's vector is never stored"
