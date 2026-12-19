"""Tests for the embedding side of recall, left for the stage that rebuilds recall: an embedding neighbour
outranks a word match, vectors are cached, and an unreachable endpoint is reported once. The lexical and
recency ranking and the cache prune are in tests/parts/ranking/test_recall_ranking.py.

The embedding path runs through a real agent, against an /embeddings endpoint on 127.0.0.1 with hand-picked
vectors. Nothing here reaches a network or needs a key.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from harness.character import character

from mibo.engine.agent import Agent
from mibo.text import ranking

# ---------------------------------------------------------------------------
# Ranking with an embedding
# ---------------------------------------------------------------------------

def test_an_embedding_neighbour_with_no_shared_words_needs_embeddings() -> None:
    w = ranking.MEMORY_WEIGHTS
    query = [1.0, 0.0, 0.0]
    paraphrase = {"lexical": 0.0, "vec": [0.6, 0.8, 0.0]}  # unit length, cosine 0.6
    word_match = {"lexical": 0.3, "vec": [0.0, 0.0, 1.0]}

    def rank(q) -> list[str]:
        scored = {name: ranking.score(w, lexical=r["lexical"],
                                      similarity=ranking.cosine(q, r["vec"]))
                  for name, r in (("paraphrase", paraphrase), ("word_match", word_match))}
        return sorted(scored, key=scored.get, reverse=True)

    assert rank(None) == ["word_match", "paraphrase"], "embedding: without a query vector the word match wins"
    assert rank(query) == ["paraphrase", "word_match"], "embedding: with one the paraphrase wins"
    assert ranking.cosine(query, None) is None, "embedding: a missing row vector is no signal, not an error"


# ---------------------------------------------------------------------------
# Through the real agent
# ---------------------------------------------------------------------------

def make_agent(tmp: Path, **settings) -> Agent:
    """The embedding cache sits beside memory.json, so it is in `tmp` too."""
    return character(tmp, lang="en", **{"persona_name": "B", "memory_calls_per_day": 0, **settings})


# ---------------------------------------------------------------------------
# Embeddings, against a stub endpoint
# ---------------------------------------------------------------------------

FELINE = [1.0, 0.0, 0.0]
OTHER = [0.0, 0.0, 1.0]
QUERY = "my kitten threw up"


class StubEndpoint:
    """An OpenAI-style /embeddings endpoint on 127.0.0.1: FELINE for any text naming a cat, OTHER for the rest.
    Records every request."""

    def __init__(self, *, status: int = 200):
        self.status = status
        self.requests: list[list[str]] = []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_POST(self) -> None:
                texts = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["input"]
                stub.requests.append(texts)
                body = {"error": "unavailable"} if stub.status != 200 else {"object": "list", "data": [
                    {"object": "embedding", "index": i,
                     "embedding": FELINE if ("feline" in t or "kitten" in t) else OTHER}
                    for i, t in enumerate(texts)]}
                raw = json.dumps(body).encode()
                self.send_response(stub.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.embedding = {"embedding_model": "stub-embed",
                              "embedding_base_url": f"http://127.0.0.1:{self.server.server_address[1]}/v1"}

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


async def prepared(a: Agent, focus: str = QUERY) -> None:
    """One turn's async half: the query now, what was read in the background."""
    await a._prepare_retrieval(focus, "g1")
    if a.vectors.backfilling is not None:
        await a.vectors.backfilling


async def test_vectors_are_cached_in_memory_and_on_disk(tmp_path: Path) -> None:
    endpoint = StubEndpoint()
    a = make_agent(tmp_path, **endpoint.embedding)
    try:
        await prepared(a)
        assert endpoint.requests == [[QUERY]], f"first run: the query is embedded - {endpoint.requests!r}"

        endpoint.requests.clear()
        await prepared(a)
        assert endpoint.requests == [], f"second run: no request at all - {endpoint.requests!r}"

        restarted = make_agent(tmp_path, **endpoint.embedding)
        await prepared(restarted)
        assert endpoint.requests == [[QUERY]], f"after a restart: only the query, which is never written to disk - {endpoint.requests!r}"
    finally:
        endpoint.close()


async def test_the_startup_probe_reports_an_unreachable_endpoint(tmp_path: Path, caplog) -> None:
    caplog.set_level(logging.INFO, logger="agent")
    endpoint = StubEndpoint(status=404)
    a = make_agent(tmp_path, **endpoint.embedding)
    try:
        await a.vectors.probe()
    finally:
        endpoint.close()
    assert any("embedding endpoint failed" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records), "probe: a configured but unreachable endpoint is reported"
    assert a.vectors.retry_at > time.monotonic(), "probe: and not retried on the next turn"
