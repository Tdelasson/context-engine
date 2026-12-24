"""Regrading saved retrieval results against another label revision."""

from pathlib import Path
from typing import Any

import pytest

from benchmarks.evaluation_artifacts import read_artifact
from benchmarks.regrade_retrieval import regrade
from benchmarks.technical_dataset import DEFAULT_TECHNICAL_DATASET, load_technical_dataset

RESULTS = Path(__file__).parents[3] / "benchmarks/results"
PDF = DEFAULT_TECHNICAL_DATASET.parent.parent / "technical-pdf-v1"


@pytest.fixture
def artifact() -> dict[str, Any]:
    return read_artifact(RESULTS / "technical-pdf-v2-qdrant.json.gz")


def test_regrade_reproduces_the_recorded_scores_for_the_same_labels(
    artifact: dict[str, Any],
) -> None:
    dataset = load_technical_dataset(PDF / "dataset-v2.json")
    paths = regrade(artifact, dataset)["paths"]
    for path, config in artifact["chosen_on_development"].items():
        recorded = [
            row["stages"]["selected"]["recall"]
            for row in artifact["queries"]
            if row["path"] == path
            and row["split"] == "held_out"
            and all(
                row[k] == config[k] for k in ("budget", "threshold", "include_ranking_diagnostics")
            )
        ]
        assert paths[path]["selected"]["estimate"] == pytest.approx(sum(recorded) / len(recorded))


def test_ignoring_declarations_never_lowers_a_score(artifact: dict[str, Any]) -> None:
    dataset = load_technical_dataset(PDF / "dataset-v3.json")
    strict = regrade(artifact, dataset)["per_query_selected_recall"]
    lenient = regrade(artifact, dataset, ignore_declarations=True)["per_query_selected_recall"]
    assert all(lenient[q][p] >= score for q, row in strict.items() for p, score in row.items())


@pytest.mark.parametrize("change", ["query", "source"])
def test_regrade_rejects_results_from_other_questions_or_sources(
    artifact: dict[str, Any], change: str
) -> None:
    for row in artifact["queries"]:
        if change == "query":
            row["selected_output"]["query"] = "Another question?"
    for candidates in artifact["saved_candidates"].values():
        if change == "source":
            candidates[0]["document"]["metadata"]["content_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        regrade(artifact, load_technical_dataset(PDF / "dataset-v3.json"))
