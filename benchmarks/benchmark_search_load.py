"""Opt-in search time as the collection grows and searches overlap, on the local machine.

Larger collections are copies of the technical-v1 documents, stored through the normal ingestion
path. Copies keep their text but get slightly shifted vectors, so they are not exact duplicates.
This measures load only: copied text says nothing about search quality.
"""

from __future__ import annotations

import argparse
import math
import platform
import random
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter, sleep
from typing import Any

from benchmarks.benchmark_search_latency import RESULTS, percentile
from benchmarks.evaluation_artifacts import write_artifact
from benchmarks.rag_pipeline import indexed_pipeline
from benchmarks.technical_dataset import (
    DEFAULT_TECHNICAL_DATASET,
    dataset_summary,
    load_technical_dataset,
)
from context_engine.knowledge.chunking import ChunkingConfig, StructureAwareChunker
from context_engine.knowledge.ingestion import SourceIngestionCoordinator
from context_engine.retrieval import Document, Embedding, RetrievalRequest

PATHS = ("dense", "lexical", "hybrid", "reranked")
SHIFT = 0.02


def shifted(values: Sequence[float], seed: str) -> tuple[float, ...]:
    """Move a unit vector a little, the same way every time for the same seed."""
    rng = random.Random(int.from_bytes(sha256(seed.encode()).digest()[:8], "big"))
    moved = [value + rng.gauss(0, SHIFT) for value in values]
    length = math.sqrt(sum(value * value for value in moved))
    return tuple(value / length for value in moved)


class CopyEmbeddings:
    """Reuse the original passages' vectors, so copies need no model inference."""

    def __init__(self, provider: Any, vectors: Mapping[str, Sequence[float]]) -> None:
        self._provider = provider
        self._vectors = vectors
        self.model_id = provider.model_id
        self.dimensions = provider.dimensions

    def embed_documents(self, documents: Sequence[Document]) -> tuple[Embedding, ...]:
        return tuple(
            Embedding(
                shifted(self._vectors[d.content], d.document_id), self.model_id, self.dimensions
            )
            for d in documents
        )

    def embed_query(self, query: str) -> Embedding:
        embedding: Embedding = self._provider.embed_query(query)
        return embedding


def run_searches(
    retriever: Any,
    queries: Sequence[str],
    *,
    workers: int,
    clock: Callable[[], float] = perf_counter,
) -> tuple[list[dict[str, Any]], float]:
    """Return every attempt, failed ones included, and the seconds all of them took together."""

    def one(query: str) -> dict[str, Any]:
        started = clock()
        try:
            retriever.retrieve(RetrievalRequest(query, RESULTS))
        except Exception as exc:
            return {"error": f"{type(exc).__name__}: {exc}"}
        return {"seconds": clock() - started}

    started = clock()
    with ThreadPoolExecutor(workers) as pool:
        samples = list(pool.map(one, queries))
    return samples, clock() - started


def summarize(samples: Sequence[Mapping[str, Any]], elapsed: float) -> dict[str, Any]:
    times = [1000 * s["seconds"] for s in samples if "seconds" in s]
    return {
        "attempts": len(samples),
        "failures": len(samples) - len(times),
        "median_ms": median(times) if times else None,
        "p95_ms": percentile(times, 0.95) if times else None,
        "searches_per_second": len(times) / elapsed,
    }


def server_memory_mb(url: str) -> float | None:
    with urllib.request.urlopen(url.rstrip("/") + "/metrics", timeout=10) as response:
        for line in response.read().decode().splitlines():
            if line.startswith("memory_resident_bytes "):
                return float(line.split()[1]) / 2**20
    return None


def disk_mb(directory: Path) -> float:
    return sum(p.stat().st_blocks * 512 for p in directory.rglob("*") if p.is_file()) / 2**20


def wait_until_indexed(store: Any, timeout_seconds: float = 300) -> float:
    """Do not time searches while Qdrant is still building its index."""
    started = perf_counter()
    while perf_counter() - started < timeout_seconds:
        status = store._client.get_collection(store.collection_config.collection_name).status
        if str(getattr(status, "value", status)) == "green":
            return perf_counter() - started
        sleep(0.5)
    raise RuntimeError("Qdrant did not finish indexing in time.")


def run(args: argparse.Namespace) -> dict[str, Any]:
    dataset = load_technical_dataset(DEFAULT_TECHNICAL_DATASET)
    queries = [q.text for q in random.Random(80).sample(list(dataset.queries), args.queries)]
    levels = []
    with indexed_pipeline(
        dataset.corpus,
        args.embedding_reference,
        model_id="sentence-transformers/all-MiniLM-L6-v2",
        qdrant_url=args.qdrant_url,
        reranking_reference=args.reranking_reference,
    ) as (paths, configuration):
        store, provider = paths["dense"]._vector_store, paths["dense"]._embedding_provider
        name = store.collection_config.collection_name
        vectors: dict[str, Sequence[float]] = {}
        offset = None
        while True:
            points, offset = store._client.scroll(
                name, limit=512, offset=offset, with_payload=True, with_vectors=True
            )
            for point in points:
                if "content" in point.payload:
                    vectors[point.payload["content"]] = point.vector["dense"]
            if offset is None:
                break
        coordinator = SourceIngestionCoordinator(
            chunker=StructureAwareChunker(
                ChunkingConfig(provider.model_id, 128, 16), provider.build_token_counter()
            ),
            embedding_provider=CopyEmbeddings(provider, vectors),
            vector_store=store,
            embedding_identity=provider.indexing_identity,
        )
        copies = 1
        for scale in args.scales:
            started = perf_counter()
            for copy in range(copies, scale):
                for source in dataset.corpus.sources:
                    outcome = coordinator.ingest(
                        replace(
                            source,
                            source_id=f"copy{copy}:{source.source_id}",
                            source_name=f"copy{copy}-{source.source_name}",
                        ),
                        dataset.corpus.processing_limits,
                    )
                    if outcome.status == "failed":
                        raise RuntimeError(f"Copy ingestion failed: {outcome}")
            copies = scale
            ingest_seconds = perf_counter() - started
            index_seconds = wait_until_indexed(store)
            started = perf_counter()
            states = store.list_source_states()
            listing_seconds = perf_counter() - started
            level: dict[str, Any] = {
                "scale": scale,
                "documents": len(states),
                "passages": sum(len(s.active.chunk_ids) for s in states if s.active),
                "added_in_seconds": ingest_seconds,
                "index_wait_seconds": index_seconds,
                "source_listing_ms": 1000 * listing_seconds,
                "qdrant_memory_mb": server_memory_mb(args.qdrant_url),
                "qdrant_disk_mb": disk_mb(args.storage_directory),
                "runs": [],
            }
            for path in PATHS:
                run_searches(paths[path], queries[:3], workers=1)
                for workers in args.workers if path in {"dense", "reranked"} else (1,):
                    samples, elapsed = run_searches(paths[path], queries, workers=workers)
                    level["runs"].append(
                        {
                            "path": path,
                            "workers": workers,
                            **summarize(samples, elapsed),
                            "samples": samples,
                        }
                    )
            levels.append(level)
            print(
                scale,
                level["passages"],
                [(r["path"], r["workers"], r["median_ms"], r["failures"]) for r in level["runs"]],
                flush=True,
            )
    return {
        "platform": platform.platform(),
        "dataset": dataset_summary(dataset),
        "configuration": configuration,
        "vector_shift": SHIFT,
        "queries": queries,
        "levels": levels,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedding-reference", required=True)
    parser.add_argument("--reranking-reference", required=True)
    parser.add_argument("--qdrant-url", required=True)
    parser.add_argument(
        "--storage-directory", type=Path, required=True, help="Qdrant's storage, on this machine."
    )
    parser.add_argument("--scales", type=int, nargs="+", default=[1, 4, 10])
    parser.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4])
    parser.add_argument("--queries", type=int, default=30)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.scales != sorted(set(args.scales)) or min(*args.scales, *args.workers) < 1:
        parser.error("Scales must increase, and scales and workers must be positive.")
    write_artifact(args.output, run(args))


if __name__ == "__main__":
    main()
