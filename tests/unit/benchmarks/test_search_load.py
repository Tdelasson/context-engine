"""Load benchmark: copied vectors, overlapping searches and failure accounting."""

import math
from pathlib import Path
from threading import Barrier

import pytest

from benchmarks.benchmark_search_load import disk_mb, run_searches, shifted, summarize
from context_engine.retrieval import RetrievalRequest


def test_shifted_vectors_are_repeatable_close_and_not_duplicates() -> None:
    original = (1.0,) + (0.0,) * 383
    moved = shifted(original, "copy1:a")
    assert moved == shifted(original, "copy1:a") != shifted(original, "copy2:a")
    assert math.sqrt(sum(v * v for v in moved)) == pytest.approx(1)
    assert 0.8 < moved[0] < 1


def test_searches_really_overlap_and_failures_stay_counted() -> None:
    barrier = Barrier(2, timeout=5)

    class Search:
        def retrieve(self, request: RetrievalRequest) -> tuple[()]:
            barrier.wait()  # Only passes when two searches run at the same time.
            if request.query == "bad":
                raise ConnectionError("server down")
            return ()

    samples, elapsed = run_searches(Search(), ["good", "bad"], workers=2)
    assert "seconds" in samples[0] and samples[1]["error"] == "ConnectionError: server down"
    result = summarize(samples, elapsed)
    assert (result["attempts"], result["failures"]) == (2, 1)
    assert summarize(samples[1:], 1.0)["median_ms"] is None


def test_disk_use_counts_nested_files(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "file").write_bytes(b"x" * 1_000_000)
    assert disk_mb(tmp_path) >= 0.9
