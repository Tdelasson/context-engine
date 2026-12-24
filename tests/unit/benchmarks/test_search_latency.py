"""Latency aggregation, failure accounting and timing boundaries."""

import random
from itertools import count

import pytest

from benchmarks.benchmark_search_latency import RESULTS, percentile, summarize, time_searches
from benchmarks.technical_dataset import load_technical_dataset
from context_engine.retrieval import RetrievalRequest, SearchResult


class Search:
    def __init__(self, *, fails: bool = False) -> None:
        self.fails = fails
        self.requests: list[RetrievalRequest] = []

    def retrieve(self, request: RetrievalRequest) -> tuple[SearchResult, ...]:
        self.requests.append(request)
        if self.fails:
            raise ConnectionError("server down")
        return ()


def test_percentile_is_nearest_rank() -> None:
    assert percentile(list(range(1, 101)), 0.95) == 95
    assert percentile([3.0], 0.95) == 3.0
    for values, fraction in (([], 0.5), ([1.0], 0.0), ([1.0], 1.1)):
        with pytest.raises(ValueError):
            percentile(values, fraction)


def test_every_path_gets_the_same_queries_and_failures_stay_counted() -> None:
    queries = load_technical_dataset().queries[:3]
    paths = {"good": Search(), "bad": Search(fails=True)}
    ticks = count()
    samples = time_searches(
        paths, queries, threads=2, repeats=2, rng=random.Random(1), clock=lambda: float(next(ticks))
    )
    expected = sorted(q.text for q in queries for _ in range(2))
    for path in paths.values():
        assert sorted(r.query for r in path.requests) == expected
        assert all(r.top_k == RESULTS for r in path.requests)
    bad, good = summarize(samples)
    assert (bad["path"], bad["attempts"], bad["failures"], bad["median_ms"]) == ("bad", 6, 6, None)
    assert (good["attempts"], good["failures"]) == (6, 0)
    assert good["median_ms"] == good["p95_ms"] == 1000


def test_thread_settings_are_summarized_separately() -> None:
    samples = [{"threads": t, "path": "dense", "seconds": t / 1000} for t in (2, 8)]
    assert [(r["threads"], r["median_ms"]) for r in summarize(samples)] == [(2, 2.0), (8, 8.0)]
