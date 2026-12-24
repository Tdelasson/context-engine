"""Regrade every saved #78 comparison against one label revision, without a tokenizer or model.

Rankings, selected passages and token counts come from the artifacts and are never recomputed.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path
from statistics import mean
from typing import Any

from benchmarks.evaluation_artifacts import read_artifact
from benchmarks.technical_dataset import (
    TechnicalDataset,
    grouped_interval,
    load_technical_dataset,
    measure_evidence,
    require_same_corpus,
)
from context_engine.retrieval import Document, SearchResult

RESULTS = Path(__file__).parent / "results"
ARTIFACTS = {
    "qdrant": "technical-v2-qdrant-128-16.json.gz",
    "l6-128": "technical-v2-dense-128-16.json.gz",
    "l6-96": "technical-v2-dense-l6-96-0.json.gz",
    "l12-96": "technical-v2-dense-l12-96-0.json.gz",
}
PATHS = ("dense", "lexical", "hybrid", "reranked")
# Split, budget, overlap threshold and whether ranking diagnostics were included.
Setting = tuple[str, int, float | None, bool]
CHOSEN: Setting = ("held_out", 4096, None, False)
Scores = dict[str, tuple[str, float]]


def regrade_setting(
    artifact: Mapping[str, Any], dataset: TechnicalDataset, path: str, setting: Setting
) -> tuple[Scores, float]:
    """Return each answerable question's (group, recall) and the mean tokens of all questions."""
    require_same_corpus(artifact["dataset"], dataset)
    split, budget, threshold, diagnostics = setting
    queries = {q.query_id: q for q in dataset.queries}
    scores: Scores = {}
    tokens = []
    for row in artifact["queries"]:
        if (
            row["path"],
            row["split"],
            row["budget"],
            row["threshold"],
            row["include_ranking_diagnostics"],
        ) != (path, split, budget, threshold, diagnostics):
            continue
        query = queries[row["query_id"]]
        if row["selected_output"]["query"] != query.text:
            raise ValueError("Changed query text requires new retrieval, not regrading.")
        tokens.append(row["token_count"])
        if not query.requirements:
            continue
        saved = {
            c["document"]["document_id"]: c["document"]
            for c in artifact["saved_candidates"][f"{path}:{query.query_id}"]
        }
        selected = [
            SearchResult(Document.from_mapping(**saved[i]), 0.0) for i in row["selected_ids"]
        ]
        scores[query.query_id] = (query.group, measure_evidence(selected, query)["recall"])
    if not scores:
        raise ValueError(f"The artifact has no results for {path} with {setting}.")
    return scores, mean(tokens)


def pair(left: tuple[Scores, float], right: tuple[Scores, float]) -> dict[str, Any]:
    """Compare two settings on the same questions. Positive means the right one is better."""
    (a, a_tokens), (b, b_tokens) = left, right
    if a.keys() != b.keys():
        raise ValueError("Paired query sets must match exactly.")
    return {
        "left_recall": mean(score for _, score in a.values()),
        "right_recall": mean(score for _, score in b.values()),
        "left_mean_tokens": a_tokens,
        "right_mean_tokens": b_tokens,
        "difference": grouped_interval([(a[k][0], b[k][1] - a[k][1]) for k in a]),
        "improved": sorted(k for k in a if b[k][1] > a[k][1]),
        "regressed": sorted(k for k in a if b[k][1] < a[k][1]),
    }


def compare_all(
    artifacts: Mapping[str, Mapping[str, Any]], dataset: TechnicalDataset
) -> dict[str, Any]:
    def grade(name: str, path: str = "dense", setting: Setting = CHOSEN) -> tuple[Scores, float]:
        return regrade_setting(artifacts[name], dataset, path, setting)

    report: dict[str, Any] = {
        "chunks: 96/0 to 128/16": pair(grade("l6-96"), grade("l6-128")),
        "embedding: L6 to L12 at 96/0": pair(grade("l6-96"), grade("l12-96")),
    }
    for left, right in (
        ("dense", "lexical"),
        ("dense", "hybrid"),
        ("lexical", "hybrid"),
        ("dense", "reranked"),
        ("lexical", "reranked"),
        ("hybrid", "reranked"),
    ):
        report[f"search: {left} to {right}"] = pair(grade("qdrant", left), grade("qdrant", right))
    for path in PATHS:
        chosen = grade("qdrant", path)
        report[f"ranking details: included to omitted, {path}"] = pair(
            grade("qdrant", path, ("held_out", 4096, None, True)), chosen
        )
        report[f"overlap removal: off to 0.8, {path}"] = pair(
            chosen, grade("qdrant", path, ("held_out", 4096, 0.8, False))
        )
        report[f"budget: 2048 to 4096 tokens, {path} (development)"] = pair(
            grade("qdrant", path, ("development", 2048, None, False)),
            grade("qdrant", path, ("development", 4096, None, False)),
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dataset = load_technical_dataset(args.dataset)
    artifacts = {name: read_artifact(RESULTS / file) for name, file in ARTIFACTS.items()}
    report = {
        "dataset_id": dataset.corpus.dataset_id,
        "dataset_sha256": dataset.corpus.sha256,
        "artifacts": ARTIFACTS,
        "comparisons": compare_all(artifacts, dataset),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
