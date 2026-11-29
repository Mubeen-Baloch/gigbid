"""Embedding and reranking backends (all open models; `hash`/`lexical` are offline stand-ins)."""
from __future__ import annotations

import hashlib
import math
import os
import re
from collections import Counter
from functools import lru_cache

import httpx
import numpy as np

from agent import settings

TOKEN = re.compile(r"[a-z0-9][a-z0-9.+#/-]*[a-z0-9+#]|[a-z0-9]")
STOP = set("a an and the of for to in on with by is are was be i we our you your it this that as at from or "
           "have has had will can my me us they their them".split())


def tokenize(text: str) -> list[str]:
    out = []
    for t in TOKEN.findall(text.lower()):
        if t in STOP:
            continue
        out.append(t)
        if "-" in t or "/" in t:  # "document-q-a-assistant" also yields its parts
            out += [p for p in re.split(r"[-/]", t) if len(p) > 1 and p not in STOP]
    return out


class HashEmbedder:
    """Signed feature hashing of words and character trigrams. Deterministic and CPU-only.

    It captures lexical overlap and spelling variants, not meaning; real runs should set
    GIGBID_EMBED_BACKEND=ollama (nomic-embed-text) or sentence-transformers (BGE-M3).
    """

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        toks = tokenize(text)
        feats = toks + [f"#{t[i:i+3]}" for t in toks if len(t) > 3 for i in range(len(t) - 2)]
        for f, c in Counter(feats).items():
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            w = (1.0 if not f.startswith("#") else 0.35) * (1 + math.log(c))
            v[h % self.dim] += w if (h >> 32) & 1 else -w
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)


class OllamaEmbedder:
    def __init__(self, model: str, url: str | None = None) -> None:
        self.model, self.url = model, (url or os.getenv("OLLAMA_URL", "http://ollama:11434")).rstrip("/")
        self.dim = len(self.embed(["probe"])[0])

    def embed(self, texts: list[str]) -> np.ndarray:
        r = httpx.post(f"{self.url}/api/embed", json={"model": self.model, "input": texts}, timeout=120)
        r.raise_for_status()
        v = np.array(r.json()["embeddings"], dtype=np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)


class STEmbedder:
    def __init__(self, model: str) -> None:
        from sentence_transformers import SentenceTransformer  # optional extra: local-models
        self.m = SentenceTransformer(model, device="cpu")
        self.dim = self.m.get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.m.encode(texts, normalize_embeddings=True), dtype=np.float32)


@lru_cache(maxsize=1)
def embedder():
    cfg = settings.get("embeddings")
    b = cfg["backend"]
    if b == "ollama":
        return OllamaEmbedder(cfg["model"])
    if b == "sentence-transformers":
        return STEmbedder(cfg["model"])
    return HashEmbedder(cfg.get("dim", 384))


class LexicalReranker:
    """Offline stand-in for a cross-encoder: BM25-style overlap of query terms in the passage,
    with an exact-phrase bonus for multi-word requirements."""

    def score(self, query: str, passages: list[str]) -> list[float]:
        q = set(tokenize(query))
        out = []
        for p in passages:
            pt = tokenize(p)
            tf = Counter(pt)
            s = sum((tf[t] * 2.2) / (tf[t] + 1.2) for t in q if t in tf)
            s /= (len(q) or 1)
            if len(query) > 3 and query.lower() in p.lower():
                s += 0.5
            out.append(s / (1 + 0.002 * len(pt)))
        return out


class CrossEncoderReranker:
    def __init__(self, model: str) -> None:
        from sentence_transformers import CrossEncoder
        self.m = CrossEncoder(model, device="cpu")

    def score(self, query: str, passages: list[str]) -> list[float]:
        return [float(x) for x in self.m.predict([(query, p) for p in passages])]


@lru_cache(maxsize=1)
def reranker():
    cfg = settings.get("reranker")
    return CrossEncoderReranker(cfg["model"]) if cfg["backend"] == "cross-encoder" else LexicalReranker()
