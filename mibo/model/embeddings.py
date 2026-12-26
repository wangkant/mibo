"""Optional embedding vectors for retrieval: the /embeddings call, its cache and the agent's Vectors.

Off unless EMBEDDING_MODEL is set. Vectors are fetched in the async path ahead
of a turn and cached in memory and in the runtime database by model and text
hash; the ranking only ever reads the cache."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import math
import sys
import time
from array import array
from collections import OrderedDict
from collections.abc import Callable, Iterable
from pathlib import Path

from mibo.model import chatgpt, transport
from mibo.model.endpoints import embedding_endpoint
from mibo.store import db

logger = logging.getLogger("agent")

#: Texts per request: some OpenAI-compatible providers refuse more than 10.
BATCH_SIZE = 10
#: Fits a 512-token model; a longer input is refused by some, failing its batch.
MAX_TEXT_CHARS = 500
#: The query is embedded while the turn waits for it.
QUERY_TIMEOUT_S = 3.0
BATCH_TIMEOUT_S = 30.0
#: How long a failed endpoint is left alone before the next try.
RETRY_AFTER_S = 300.0
QUERY_CACHE_SIZE = 64


def clip(text: str) -> str:
    return (text or "").strip()[:MAX_TEXT_CHARS]


def text_key(text: str) -> str:
    """Cache key of a text as it is embedded."""
    return hashlib.sha256(clip(text).encode("utf-8")).hexdigest()[:32]


def unit(values) -> array:
    vec = array("f", values)
    norm = math.sqrt(sum(x * x for x in vec))
    if not norm:
        raise ValueError("zero or empty embedding")
    return array("f", (x / norm for x in vec))


async def fetch(client, model: str, texts: list[str]) -> list[array]:
    """Unit vectors for `texts`, in order, from one request through the SDK's client (transport.client)."""
    answer = await client.embeddings.create(model=model, input=[clip(t) for t in texts], timeout=BATCH_TIMEOUT_S)
    rows = sorted(answer.data, key=lambda row: row.index)
    if len(rows) != len(texts):
        raise ValueError(f"{len(texts)} texts sent, {len(rows)} vectors back")
    return [unit(row.embedding) for row in rows]


def _bytes(vec: array) -> bytes:
    vec = array("f", vec)
    if sys.byteorder == "big":
        vec.byteswap()
    return vec.tobytes()


def _vector(blob: bytes) -> array:
    vec = array("f")
    vec.frombytes(blob)
    if sys.byteorder == "big":
        vec.byteswap()
    return vec


def blob_of(text: str) -> bytes:
    """A vector as the old cache file wrote it (base64 of little-endian floats), as the database keeps it."""
    return base64.b64decode(text)


class EmbeddingCache:
    """Unit vectors of one model by text key, kept in memory and in the runtime database (store/db.py) so a restart
    does not re-embed. Query vectors are one-off, so they stay in a small in-memory LRU and are never stored."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.db = db.at(self.path)
        self._model: str | None = None
        self._stored: dict[str, array] = {}
        self._queries: OrderedDict[str, array] = OrderedDict()

    def _load(self, model: str) -> None:
        if model == self._model:
            return
        self._model = model
        self._queries.clear()
        self._stored = {key: _vector(blob) for key, blob in self.db.read(
            "SELECT key, vec FROM embeddings WHERE model = ?", (model,))}

    def get(self, model: str, key: str) -> array | None:
        self._load(model)
        vec = self._stored.get(key)
        return self._queries.get(key) if vec is None else vec

    def has(self, model: str, key: str) -> bool:
        return self.get(model, key) is not None

    def put(self, model: str, vectors: dict[str, array], *, persist: bool) -> None:
        self._load(model)
        if not persist:
            for key, vec in vectors.items():
                self._queries[key] = vec
                self._queries.move_to_end(key)
            while len(self._queries) > QUERY_CACHE_SIZE:
                self._queries.popitem(last=False)
            return
        self._stored.update(vectors)
        with self.db.write() as conn:
            conn.executemany("INSERT OR REPLACE INTO embeddings VALUES (?,?,?)",
                             [(model, key, _bytes(vec)) for key, vec in vectors.items()])

    def prune(self, model: str, keep: set[str]) -> None:
        """Only `keep` stays: not the vectors of forgotten memories, rotated rows or another model."""
        self._load(model)
        gone = [key for key in self._stored if key not in keep]
        for key in gone:
            del self._stored[key]
        with self.db.write() as conn:
            conn.execute("DELETE FROM embeddings WHERE model != ?", (model,))
            conn.executemany("DELETE FROM embeddings WHERE model = ? AND key = ?", [(model, key) for key in gone])


class Vectors:
    """The agent's embeddings: the endpoint (the main client's address and key when it has none of its own), the
    cache in `folder()`, a failed endpoint left alone for RETRY_AFTER_S and reported once, and the background
    backfill of `wanted()` (text key -> text), one task at a time, launched with `spawn`."""

    def __init__(self, models, model: str, base_url: str, api_key: str, *, folder: Callable[[], Path],
                 spawn: Callable, wanted: Callable[[], dict[str, str]]) -> None:
        # The ChatGPT plan has no embeddings: retrieval by meaning needs an address of its own there.
        self.model = "" if chatgpt.serves(models.base_url) and not base_url else model
        self._models = models
        self._base_url, self._api_key = base_url, api_key
        self._folder = folder
        self._spawn = spawn
        self._wanted = wanted
        self._cache: EmbeddingCache | None = None
        #: The backfill in flight, and when a failed endpoint is next tried.
        self.backfilling: asyncio.Task | None = None
        self.retry_at = 0.0
        self._warned = False

    @property
    def cache(self) -> EmbeddingCache:
        """In the database beside memory.json, rebuilt whenever that folder moves."""
        folder = self._folder()
        if self._cache is None or self._cache.path != folder:
            self._cache = EmbeddingCache(folder)
        return self._cache

    @property
    def due(self) -> bool:
        """Whether a turn should embed now: a model is set and no failure is being waited out."""
        return bool(self.model) and time.monotonic() >= self.retry_at

    def stored(self, key: str) -> array | None:
        if not self.model:
            return None
        return self.cache.get(self.model, key)

    def query(self, text: str) -> array | None:
        if not (self.model and text.strip()):
            return None
        return self.stored(text_key(text))

    async def _embed(self, texts: list[str], timeout_s: float) -> list:
        url, key = embedding_endpoint(
            base_url=self._models.base_url, api_key=self._models.api_key,
            embedding_base_url=self._base_url, embedding_api_key=self._api_key)
        return await asyncio.wait_for(fetch(transport.client(url, key), self.model, texts), timeout_s)

    def _failed(self, exc: BaseException) -> None:
        self.retry_at = time.monotonic() + RETRY_AFTER_S
        if not self._warned:
            self._warned = True
            logger.warning(
                "[Agent] embedding endpoint failed (model=%s, %s: %s); retrieval "
                "ranks without embeddings, next try in %ds",
                self.model, type(exc).__name__, exc, RETRY_AFTER_S)

    def _answered(self) -> None:
        if self._warned:
            self._warned = False
            logger.info("[Agent] embedding endpoint answers again (model=%s)", self.model)

    async def probe(self) -> None:
        """Say at startup whether a configured embedding endpoint answers, and
        embed the pools before the first turn needs them."""
        if not self.model:
            return
        try:
            vectors = await self._embed(["hi"], 15.0)
        except Exception as e:
            self._failed(e)
            return
        logger.info("[Agent] embedding probe OK: model=%s dims=%d", self.model, len(vectors[0]))
        self.backfill()

    async def prepare(self, texts: Callable[[], Iterable[str]]) -> None:
        """Embed a turn's query texts before its prompt is built, then backfill in the background. Never raises."""
        model, cache = self.model, self.cache
        try:
            query = [text for text in dict.fromkeys(texts()) if text.strip() and not cache.has(model, text_key(text))]
            if query:
                vectors = await self._embed(query, QUERY_TIMEOUT_S)
                cache.put(model, {text_key(t): v for t, v in zip(query, vectors)}, persist=False)
                self._answered()
            self.backfill()
        except Exception as exc:
            self._failed(exc)

    def backfill(self) -> None:
        """Embed what `wanted()` names that has no vector yet, in the background; the rest of the model's vectors
        are pruned."""
        if self.backfilling is not None and not self.backfilling.done():
            return
        model, cache = self.model, self.cache
        wanted = self._wanted()
        cache.prune(model, set(wanted))
        # An empty input fails the whole batch it is in.
        missing = [(key, text) for key, text in wanted.items() if not cache.has(model, key) and clip(text)]
        if missing:
            self.backfilling = self._spawn(self._backfill_run(missing))

    async def _backfill_run(self, missing: list[tuple[str, str]]) -> None:
        model, cache = self.model, self.cache
        try:
            for i in range(0, len(missing), BATCH_SIZE):
                batch = missing[i:i + BATCH_SIZE]
                vectors = await self._embed([text for _, text in batch], BATCH_TIMEOUT_S)
                cache.put(model, {key: vec for (key, _), vec in zip(batch, vectors)}, persist=True)
            self._answered()
        except Exception as exc:
            self._failed(exc)
