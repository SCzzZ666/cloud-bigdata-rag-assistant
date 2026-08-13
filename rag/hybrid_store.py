"""Hybrid retrieval: BM25 lexical index + reciprocal rank fusion + rerank.

Owned by member C/D. This module adds a lexical retrieval layer on top of the
existing FAISS dense search and combines both rankings.

Pipeline:

    dense  (FAISS inner product, from rag.vector_store)
    + lexical (BM25, this module)
    -> Reciprocal Rank Fusion
    -> heuristic rerank (score boost when tokens overlap)
    -> RetrievedChunk[] (contract-compliant)

The BM25 index is rebuilt lazily from ``vector_store/faiss_index/metadata.json``
records, so the backend only needs to keep persisting the FAISS store.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable

from rag.text_splitter import tokenize_for_bm25


def _avg_document_length(lengths: Iterable[int]) -> float:
    total = 0
    count = 0
    for value in lengths:
        total += value
        count += 1
    return total / count if count else 0.0


class BM25Index:
    """Classic Okapi BM25 over pre-tokenized Chinese/English chunks."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._chunks: list[dict[str, Any]] = []
        self._document_tokens: list[list[str]] = []
        self._document_lengths: list[int] = []
        self._avgdl: float = 0.0
        self._doc_freq: dict[str, int] = {}
        self._built = False

    @property
    def chunk_count(self) -> int:
        return len(self._chunks)

    def build(self, chunks: Iterable[dict[str, Any]]) -> None:
        self._chunks = list(chunks)
        self._document_tokens = [tokenize_for_bm25(chunk.get("content") or "") for chunk in self._chunks]
        self._document_lengths = [len(tokens) for tokens in self._document_tokens]
        self._avgdl = _avg_document_length(self._document_lengths)

        self._doc_freq = {}
        for tokens in self._document_tokens:
            for token in set(tokens):
                self._doc_freq[token] = self._doc_freq.get(token, 0) + 1
        self._built = True

    def score(self, query_tokens: Iterable[str]) -> list[float]:
        if not self._built or not self._document_tokens:
            return []

        doc_count = len(self._document_tokens)
        scores = [0.0] * doc_count
        query_terms = set(query_tokens)
        for term in query_terms:
            if term not in self._doc_freq:
                continue
            idf = math.log(1.0 + (doc_count - self._doc_freq[term] + 0.5) / (self._doc_freq[term] + 0.5))
            for doc_index, tokens in enumerate(self._document_tokens):
                term_freq = tokens.count(term)
                if term_freq == 0:
                    continue
                doc_len = self._document_lengths[doc_index]
                denom = term_freq + self.k1 * (1 - self.b + self.b * (doc_len / self._avgdl if self._avgdl else 1.0))
                scores[doc_index] += idf * (term_freq * (self.k1 + 1)) / denom
        return scores

    def top(self, query: str, top_k: int = 10) -> list[dict[str, Any]]:
        query_tokens = tokenize_for_bm25(query)
        scores = self.score(query_tokens)
        if not scores:
            return []

        ranked_positions = sorted(range(len(scores)), key=lambda idx: scores[idx], reverse=True)
        results: list[dict[str, Any]] = []
        for position in ranked_positions[:top_k]:
            if scores[position] <= 0:
                break
            results.append(
                {
                    "chunk_id": self._chunks[position]["chunk_id"],
                    "score": scores[position],
                }
            )
        return results

    def to_dict(self) -> dict[str, Any]:
        return {
            "k1": self.k1,
            "b": self.b,
            "chunks": self._chunks,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "BM25Index":
        index = cls(k1=float(payload.get("k1", 1.5)), b=float(payload.get("b", 0.75)))
        index.build(payload.get("chunks") or [])
        return index


DEFAULT_INDEX_DIR = Path("vector_store/faiss_index")
DEFAULT_BM25_FILE = "bm25_index.json"


def _load_chunk_records(index_dir: str | Path) -> list[dict[str, Any]]:
    target_dir = Path(index_dir)
    metadata_path = target_dir / "metadata.json"
    if not metadata_path.exists():
        raise FileNotFoundError(f"FAISS metadata file not found: {metadata_path}")
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    records = list(payload.get("records") or [])
    chunks = []
    for record in records:
        chunks.append(
            {
                "chunk_id": record["chunk_id"],
                "document_id": record["document_id"],
                "filename": record["filename"],
                "page": record.get("page"),
                "chunk_index": record["chunk_index"],
                "content": record["content"],
                "metadata": record.get("metadata") or {},
            }
        )
    return chunks


def _cached_bm25_path(index_dir: str | Path) -> Path:
    return Path(index_dir) / DEFAULT_BM25_FILE


def load_or_build_bm25(index_dir: str | Path) -> BM25Index:
    """Load a cached BM25 index, or build it from FAISS metadata records."""

    cached_path = _cached_bm25_path(index_dir)
    if cached_path.exists():
        try:
            payload = json.loads(cached_path.read_text(encoding="utf-8"))
            if payload.get("chunks"):
                return BM25Index.from_dict(payload)
        except (json.JSONDecodeError, KeyError):  # pragma: no cover - defensive
            pass

    index = BM25Index()
    index.build(_load_chunk_records(index_dir))
    return index


def save_bm25(index: BM25Index, index_dir: str | Path) -> Path:
    cached_path = _cached_bm25_path(index_dir)
    cached_path.parent.mkdir(parents=True, exist_ok=True)
    cached_path.write_text(json.dumps(index.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return cached_path


def clear_bm25(index_dir: str | Path) -> None:
    _cached_bm25_path(index_dir).unlink(missing_ok=True)


def reciprocal_rank_fusion(
    *rankings: list[str],
    k: int = 60,
    top_k: int = 10,
) -> list[tuple[str, float]]:
    """Fuse multiple ranked lists of chunk ids with reciprocal rank fusion."""

    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)

    fused = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    return fused[:top_k]


def _lexical_overlap_ratio(query_tokens: set[str], content: str) -> float:
    content_tokens = set(tokenize_for_bm25(content))
    if not query_tokens or not content_tokens:
        return 0.0
    return len(query_tokens & content_tokens) / len(query_tokens)


def hybrid_retrieve(
    question: str,
    *,
    dense_results: list[dict[str, Any]],
    bm25: BM25Index,
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """Fuse dense (FAISS) and lexical (BM25) results and rerank by overlap."""

    if not bm25.chunk_count:
        return dense_results[:top_k]

    dense_order = [item["chunk_id"] for item in dense_results]
    lexical_top = bm25.top(question, top_k=max(top_k * 3, 10))
    lexical_order = [item["chunk_id"] for item in lexical_top]

    fused = reciprocal_rank_fusion(dense_order, lexical_order, top_k=max(top_k * 2, 10))
    by_id = {item["chunk_id"]: item for item in dense_results}

    query_tokens = set(tokenize_for_bm25(question))
    reranked: list[dict[str, Any]] = []
    for chunk_id, fusion_score in fused:
        item = by_id.get(chunk_id)
        if item is None:
            continue
        item = dict(item)
        content = str(item.get("content") or "")
        overlap = _lexical_overlap_ratio(query_tokens, content)
        item["score"] = round(float(item["score"]) * 0.7 + overlap * 0.3, 6)
        item["_fusion_score"] = round(fusion_score, 6)
        reranked.append(item)

    reranked.sort(key=lambda item: item["_fusion_score"], reverse=True)
    results = reranked[:top_k]
    for item in results:
        item.pop("_fusion_score", None)
    return results