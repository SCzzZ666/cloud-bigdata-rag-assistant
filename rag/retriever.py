"""Top-K retrieval entrypoint owned by member C.

Sprint 2: dense (FAISS) + lexical (BM25) hybrid retrieval with RRF fusion and
heuristic rerank. The public ``retrieve()`` signature keeps returning the
contract-compliant ``RetrievedChunk[]`` shape.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from rag.embedding import EmbeddingProvider, get_embedding_provider
from rag.hybrid_store import BM25Index, hybrid_retrieve, load_or_build_bm25
from rag.vector_store import DEFAULT_INDEX_DIR, FaissVectorStore, build_index, load_index


class Retriever:
    def __init__(
        self,
        *,
        index_dir: str | Path = DEFAULT_INDEX_DIR,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self.index_dir = Path(index_dir)
        self.embedding_provider = embedding_provider or get_embedding_provider()
        self.vector_store: FaissVectorStore | None = None
        self.bm25: BM25Index | None = None

    def set_store(self, store: FaissVectorStore) -> None:
        self.vector_store = store

    def set_bm25(self, index: BM25Index) -> None:
        self.bm25 = index

    def build(self, chunks: list[dict[str, Any]]) -> FaissVectorStore:
        store = build_index(chunks, embedding_provider=self.embedding_provider)
        self.vector_store = store
        return store

    def load(self) -> FaissVectorStore:
        self.vector_store = load_index(
            self.index_dir,
            embedding_provider=self.embedding_provider,
        )
        return self.vector_store

    def _ensure_loaded(self) -> None:
        if self.vector_store is None:
            self.load()
        if self.bm25 is None:
            try:
                self.bm25 = load_or_build_bm25(self.index_dir)
            except FileNotFoundError:
                self.bm25 = None

    def retrieve(self, question: str, top_k: int = 5) -> list[dict[str, Any]]:
        if not isinstance(question, str) or not question.strip():
            raise ValueError("Question must be a non-empty string.")

        bounded_top_k = max(1, min(int(top_k), 10))
        self._ensure_loaded()

        dense_results = self.vector_store.search(question.strip(), top_k=bounded_top_k * 2)
        if self.bm25 is not None and self.bm25.chunk_count:
            return hybrid_retrieve(
                question.strip(),
                dense_results=dense_results,
                bm25=self.bm25,
                top_k=bounded_top_k,
            )
        return dense_results[:bounded_top_k]


def retrieve(
    question: str,
    top_k: int = 5,
    *,
    index_dir: str | Path = DEFAULT_INDEX_DIR,
    embedding_provider: EmbeddingProvider | None = None,
) -> list[dict[str, Any]]:
    retriever = Retriever(
        index_dir=index_dir,
        embedding_provider=embedding_provider,
    )
    return retriever.retrieve(question, top_k=top_k)