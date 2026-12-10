"""Explicit live retrieval calibration against public, reviewed example questions.

No chat/child data is used or written. Google embeddings are billable. Scores are
retrieval similarity, not clinical confidence. Run after real Qdrant ingestion.
"""
import argparse
import asyncio
import json
from pathlib import Path

from .config import Settings
from .gemini import Gemini
from .retrieval import VectorStore

CASES = Path(__file__).resolve().parents[1] / "knowledge" / "relevance.json"


async def evaluate(gateway, store, cases):
    results = []
    for case in cases:
        rows = await store.search(await gateway.embed(case["question"]))
        found = {row["metadata"]["document_id"] for row in rows}
        expected = set(case["expected_document_ids"])
        passed = bool(found & expected) if expected else not rows
        results.append(dict(id=case["id"], passed=passed, expected=sorted(expected),
            retrieved=sorted(found), scores=[row["score"] for row in rows]))
    return results


async def main(args):
    settings = Settings()
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("replace-"):
        raise SystemExit("Live relevance evaluation requires server-side GEMINI_API_KEY and a populated Qdrant collection.")
    if args.min_score is not None:
        settings.rag_min_score = args.min_score
    if args.top_k is not None:
        settings.rag_top_k = args.top_k
    gateway, store = Gemini(settings), VectorStore(settings)
    try:
        results = await evaluate(gateway, store, json.loads(CASES.read_text(encoding="utf-8")))
        report = dict(model=settings.gemini_embedding_model, dimensions=settings.gemini_embedding_dimensions,
            collection=settings.qdrant_collection, min_score=settings.rag_min_score, top_k=settings.rag_top_k,
            passed=sum(r["passed"] for r in results), total=len(results), cases=results)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if not all(row["passed"] for row in results):
            raise SystemExit(1)
    finally:
        await gateway.close()
        await store.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--min-score", type=float)
    parser.add_argument("--top-k", type=int)
    asyncio.run(main(parser.parse_args()))
