"""Run Sprint 2 hybrid retrieval evaluation and persist metrics.

Builds a FAISS + BM25 index from the base-question chunk set (deterministic,
mock embeddings by default), runs the hybrid retriever over the 100 base
questions and reports Recall@K / MRR / citation rate.

Run from the repository root:

    python scripts/run_sprint2_eval.py [--k 5] [--mode mock|real]
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from rag.embedding import EmbeddingProvider  # noqa: E402
from rag.hybrid_store import BM25Index, save_bm25  # noqa: E402
from rag.retriever import Retriever  # noqa: E402
from rag.vector_store import FaissVectorStore  # noqa: E402
from scripts.rag_eval import EvalReport, citation_rate, evaluate_retrieval, locate_source  # noqa: E402

BASE_QUESTIONS_PATH = PROJECT_ROOT / "docs" / "evaluation" / "base_questions_100.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Sprint 2 hybrid retrieval evaluation")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--mode", default="mock", choices=["mock", "real"])
    args = parser.parse_args()

    if not BASE_QUESTIONS_PATH.exists():
        print("base questions missing; run scripts/generate_base_questions.py first")
        return

    payload = json.loads(BASE_QUESTIONS_PATH.read_text(encoding="utf-8"))
    chunks = payload["chunks"]
    questions = payload["questions"]

    with tempfile.TemporaryDirectory() as tmp:
        index_dir = Path(tmp)

        provider = EmbeddingProvider(mode=args.mode)
        store = FaissVectorStore(embedding_provider=provider)
        store.build_index(chunks)
        store.save(index_dir)

        bm25 = BM25Index()
        bm25.build(chunks)
        save_bm25(bm25, index_dir)

        retriever = Retriever(index_dir=index_dir, embedding_provider=provider)
        retriever.load()
        retriever.set_bm25(bm25)

        answers: list[list[dict]] = []
        for question in questions:
            results = retriever.retrieve(question["question"], top_k=args.k)
            answers.append(results)

    metrics = evaluate_retrieval(questions, answers, k=args.k)

    # Citation: verify every relevant result maps back to a real chunk.
    documents = [
        {"document_id": document["document_id"], "filename": document["filename"], "chunks": chunks}
        for document in payload["documents"]
    ]
    citation = citation_rate(questions, answers, documents)
    located_examples = []
    for question, results in zip(questions, answers, strict=True):
        for result in results:
            document = next(
                (item for item in documents if item["document_id"] == result.get("document_id")),
                None,
            )
            if document is not None and locate_source(document, result):
                located_examples.append(
                    {
                        "question_id": question["question_id"],
                        "chunk_id": result["chunk_id"],
                        "source": result.get("source"),
                    }
                )
            break

    report = {
        "engine": "hybrid_bm25+faiss+rrf",
        "embedding_mode": args.mode,
        "base_questions": metrics["count"],
        "metrics": metrics,
        "citation_rate": citation,
        "citation_examples": located_examples[:5],
    }
    output_path = EvalReport().save(report, "sprint2_hybrid_metrics.json")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"metrics saved -> {output_path}")


if __name__ == "__main__":
    main()