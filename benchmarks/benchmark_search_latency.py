"""Opt-in search latency per retrieval path, one query at a time, on the local machine.

Times whole ``retrieve`` calls, including query embedding. Indexing and model loading are
recorded separately. Answer generation and concurrent load are not measured.
"""

from __future__ import annotations

import argparse
import os
import platform
import random
import resource
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from importlib import import_module
from importlib.metadata import version
from math import ceil
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from typing import Any

from benchmarks.evaluation_artifacts import write_artifact
from benchmarks.rag_pipeline import indexed_pipeline
from benchmarks.technical_dataset import (
    DEFAULT_TECHNICAL_DATASET,
    TechnicalQuery,
    dataset_summary,
    load_technical_dataset,
    measure_evidence,
)
from context_engine.retrieval import RetrievalRequest
from context_engine.retrieval.reranking import RerankingRetriever, RerankingRetrieverConfig

RESULTS = 5
WARM_UP_QUERIES = 4


def percentile(values: Sequence[float], fraction: float) -> float:
    """Nearest-rank percentile: always an observed value."""
    if not values or not 0 < fraction <= 1:
        raise ValueError("Percentiles need observations and a fraction in (0, 1].")
    return sorted(values)[ceil(fraction * len(values)) - 1]


def summarize(samples: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Failures stay in the attempt count, but have no duration to average."""
    grouped: dict[tuple[int, str], list[Mapping[str, Any]]] = defaultdict(list)
    for sample in samples:
        grouped[sample["threads"], sample["path"]].append(sample)
    rows = []
    for (threads, path), attempts in sorted(grouped.items()):
        times = [1000 * s["seconds"] for s in attempts if "seconds" in s]
        rows.append(
            {
                "threads": threads,
                "path": path,
                "attempts": len(attempts),
                "failures": len(attempts) - len(times),
                "median_ms": median(times) if times else None,
                "p95_ms": percentile(times, 0.95) if times else None,
                "max_ms": max(times) if times else None,
            }
        )
    return rows


def time_searches(
    paths: Mapping[str, Any],
    queries: Sequence[TechnicalQuery],
    *,
    threads: int,
    repeats: int,
    rng: random.Random,
    clock: Callable[[], float] = perf_counter,
) -> list[dict[str, Any]]:
    """Shuffle paths together, so background activity does not favour one of them."""
    samples = []
    for repeat in range(repeats):
        jobs = [(path, query) for path in paths for query in queries]
        rng.shuffle(jobs)
        for path, query in jobs:
            sample: dict[str, Any] = {
                "threads": threads,
                "rep": repeat,
                "path": path,
                "query": query.query_id,
            }
            started = clock()
            try:
                paths[path].retrieve(RetrievalRequest(query.text, RESULTS))
            except Exception as exc:
                sample["error"] = f"{type(exc).__name__}: {exc}"
            else:
                sample["seconds"] = clock() - started
            samples.append(sample)
    return samples


def run(args: argparse.Namespace) -> dict[str, Any]:
    torch: Any = import_module("torch")
    dataset = load_technical_dataset(args.dataset)
    queries = dataset.queries[: args.max_queries]
    default_threads = torch.get_num_threads()
    started = perf_counter()
    with indexed_pipeline(
        dataset.corpus,
        args.embedding_reference,
        model_id="sentence-transformers/all-MiniLM-L6-v2",
        qdrant_url=args.qdrant_url,
        reranking_reference=args.reranking_reference,
    ) as (paths, configuration):
        setup_seconds = perf_counter() - started
        reranked = paths["reranked"]
        paths["reranked10"] = RerankingRetriever(
            reranked._upstream, reranked._reranker, config=RerankingRetrieverConfig(10, 10)
        )
        rng = random.Random(80)
        warm_up = time_searches(
            paths, queries[:WARM_UP_QUERIES], threads=default_threads, repeats=1, rng=rng
        )
        samples = []
        limited = rng.sample(list(queries), min(40, len(queries)))
        for threads, selected in ((default_threads, list(queries)), (2, limited)):
            torch.set_num_threads(threads)
            samples += time_searches(
                paths, selected, threads=threads, repeats=args.repeats, rng=rng
            )
        torch.set_num_threads(default_threads)
        held_out = [q for q in queries if q.split == "held_out" and q.answerable]
        recall = {}
        for path, retriever in paths.items():
            limit = 10 if path == "reranked10" else 20
            scores = [
                measure_evidence(retriever.retrieve(RetrievalRequest(q.text, limit))[:RESULTS], q)[
                    "recall"
                ]
                for q in held_out
            ]
            recall[path] = mean(scores) if scores else None
    return {
        "environment": {
            "cpu_count": os.cpu_count(),
            "platform": platform.platform(),
            "python": platform.python_version(),
            "torch_threads_default": default_threads,
            **{n: version(n) for n in ("torch", "sentence-transformers", "qdrant-client")},
        },
        "dataset": dataset_summary(dataset),
        "configuration": configuration,
        "setup_seconds": setup_seconds,
        "peak_process_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "warm_up_samples": warm_up,
        "summary": summarize(samples),
        "held_out_recall": recall,
        "samples": samples,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_TECHNICAL_DATASET)
    parser.add_argument("--embedding-reference", required=True)
    parser.add_argument("--reranking-reference", required=True)
    parser.add_argument("--qdrant-url", required=True)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--max-queries", type=int, help="Only for a quick trial run.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.repeats < 1 or (args.max_queries is not None and args.max_queries < 1):
        parser.error("Repeats and query limits must be positive.")
    write_artifact(args.output, run(args))


if __name__ == "__main__":
    main()
