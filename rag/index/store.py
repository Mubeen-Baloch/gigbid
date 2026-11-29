"""Portfolio index: one Qdrant collection per chunk set plus a BM25 index alongside.

Chunk sets: `std` (structured chunks), `naive` (fixed 400-char chunks for V0) and `ctx`
(structured chunks with a contextual line prepended, for V6). Every query is filtered by
tenant, so one user's portfolio never leaks into another's results (E4).
"""
from __future__ import annotations

import threading
import uuid

import numpy as np
from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Okapi

from agent import settings
from rag.index.embed import embedder, tokenize
from rag.ingest import chunkers
from rag.models import Chunk, Item

CHUNKSETS = ("std", "naive", "ctx")
_client: QdrantClient | None = None
_lock = threading.Lock()


def qdrant() -> QdrantClient:
    global _client
    if _client is None:
        url = settings.get("vector_store.url", ":memory:")
        _client = QdrantClient(location=":memory:") if url in ("", ":memory:") else QdrantClient(url=url)
    return _client


def make_chunks(item: Item, chunkset: str) -> list[Chunk]:
    if chunkset == "naive":
        return chunkers.fixed(item)
    chunks = chunkers.structured(item)
    if chunkset == "ctx":
        line = chunkers.context_line(item)
        for c in chunks:
            c.text = f"{line}\n{c.text}"
    return chunks


class PortfolioIndex:
    def __init__(self, tenant: str) -> None:
        self.tenant = tenant
        self.items: dict[str, Item] = {}
        self.chunks: dict[str, list[Chunk]] = {cs: [] for cs in CHUNKSETS}
        self._bm25: dict[str, BM25Okapi | None] = {cs: None for cs in CHUNKSETS}
        self.version = 0

    def _collection(self, cs: str) -> str:
        return f"{settings.get('vector_store.collection', 'portfolio')}_{cs}"

    def _ensure(self, cs: str, dim: int) -> None:
        name = self._collection(cs)
        if not qdrant().collection_exists(name):
            qdrant().create_collection(name, vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE))
            if settings.get("vector_store.url", ":memory:") not in ("", ":memory:"):
                qdrant().create_payload_index(name, "tenant", models.PayloadSchemaType.KEYWORD)

    def add(self, items: list[Item]) -> int:
        """Incremental (re-)indexing: replaces chunks of the given items only."""
        with _lock:
            ids = {i.id for i in items}
            for cs in CHUNKSETS:
                self.chunks[cs] = [c for c in self.chunks[cs] if c.item_id not in ids]
            emb = embedder()
            n = 0
            for cs in CHUNKSETS:
                new = [c for it in items for c in make_chunks(it, cs)]
                if not new:
                    continue
                vecs = emb.embed([c.text for c in new])
                self._ensure(cs, vecs.shape[1])
                coll = self._collection(cs)
                qdrant().delete(coll, points_selector=models.FilterSelector(filter=models.Filter(must=[
                    models.FieldCondition(key="tenant", match=models.MatchValue(value=self.tenant)),
                    models.FieldCondition(key="item_id", match=models.MatchAny(any=list(ids)))])))
                qdrant().upsert(coll, points=[
                    models.PointStruct(id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.tenant}/{c.id}")),
                                       vector=v.tolist(), payload={"tenant": self.tenant, "chunk_id": c.id,
                                                                    "item_id": c.item_id})
                    for c, v in zip(new, vecs)])
                self.chunks[cs].extend(new)
                n += len(new)
            for it in items:
                self.items[it.id] = it
            for cs in CHUNKSETS:
                self._bm25[cs] = BM25Okapi([tokenize(c.text) for c in self.chunks[cs]]) if self.chunks[cs] else None
            self.version += 1
            return n

    def remove(self, item_ids: list[str]) -> None:
        with _lock:
            for cs in CHUNKSETS:
                self.chunks[cs] = [c for c in self.chunks[cs] if c.item_id not in item_ids]
                if qdrant().collection_exists(self._collection(cs)):
                    qdrant().delete(self._collection(cs), points_selector=models.FilterSelector(filter=models.Filter(must=[
                        models.FieldCondition(key="tenant", match=models.MatchValue(value=self.tenant)),
                        models.FieldCondition(key="item_id", match=models.MatchAny(any=item_ids))])))
                self._bm25[cs] = BM25Okapi([tokenize(c.text) for c in self.chunks[cs]]) if self.chunks[cs] else None
            for i in item_ids:
                self.items.pop(i, None)
            self.version += 1

    # ---- search primitives: return [(chunk, score)] best first
    def dense(self, query: str, k: int = 20, cs: str = "std", qvec: np.ndarray | None = None) -> list[tuple[Chunk, float]]:
        if not self.chunks[cs]:
            return []
        v = qvec if qvec is not None else embedder().embed([query])[0]
        res = qdrant().query_points(self._collection(cs), query=v.tolist(), limit=k, query_filter=models.Filter(must=[
            models.FieldCondition(key="tenant", match=models.MatchValue(value=self.tenant))])).points
        by_id = {c.id: c for c in self.chunks[cs]}
        return [(by_id[p.payload["chunk_id"]], float(p.score)) for p in res if p.payload["chunk_id"] in by_id]

    def bm25(self, query: str, k: int = 20, cs: str = "std") -> list[tuple[Chunk, float]]:
        idx = self._bm25[cs]
        if idx is None:
            return []
        scores = idx.get_scores(tokenize(query))
        order = np.argsort(-scores)[:k]
        return [(self.chunks[cs][i], float(scores[i])) for i in order if scores[i] > 0]


_indexes: dict[str, PortfolioIndex] = {}


def get_index(tenant: str) -> PortfolioIndex:
    if tenant not in _indexes:
        _indexes[tenant] = PortfolioIndex(tenant)
    return _indexes[tenant]


def index_persona(tenant: str, persona: str) -> PortfolioIndex:
    from rag.ingest.loaders import load_persona
    idx = get_index(tenant)
    if not idx.items:
        idx.add(load_persona(persona))
    return idx
