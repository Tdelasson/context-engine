"""Regrading the saved #78 comparisons from recorded selections."""

from typing import Any

import pytest

from benchmarks.evaluation_artifacts import read_artifact
from benchmarks.regrade_ablations import ARTIFACTS, CHOSEN, RESULTS, pair, regrade_setting
from benchmarks.technical_dataset import (
    DEFAULT_TECHNICAL_DATASET,
    TechnicalDataset,
    load_technical_dataset,
)


@pytest.fixture(scope="module")
def artifact() -> dict[str, Any]:
    return read_artifact(RESULTS / ARTIFACTS["l6-96"])


@pytest.fixture(scope="module")
def v2() -> TechnicalDataset:
    return load_technical_dataset(DEFAULT_TECHNICAL_DATASET.with_name("dataset-v2.json"))


def test_the_original_labels_reproduce_every_recorded_score(
    artifact: dict[str, Any], v2: TechnicalDataset
) -> None:
    scores, _ = regrade_setting(artifact, v2, "dense", CHOSEN)
    recorded = {
        row["query_id"]: row["stages"]["selected"]["recall"]
        for row in artifact["queries"]
        if (row["split"], row["budget"], row["threshold"], row["include_ranking_diagnostics"])
        == CHOSEN
        and row["stages"]["selected"]["supported"]
    }
    assert {key: recall for key, (_, recall) in scores.items()} == recorded
    assert len(scores) == 55


def test_a_setting_without_results_is_rejected(
    artifact: dict[str, Any], v2: TechnicalDataset
) -> None:
    with pytest.raises(ValueError, match="no results"):
        regrade_setting(artifact, v2, "hybrid", CHOSEN)


def test_pairs_report_direction_and_need_the_same_questions() -> None:
    left = ({"a": ("g", 1.0), "b": ("h", 0.0)}, 10.0)
    right = ({"a": ("g", 0.5), "b": ("h", 1.0)}, 20.0)
    result = pair(left, right)
    assert result["difference"]["estimate"] == pytest.approx(0.25)
    assert (result["improved"], result["regressed"]) == (["b"], ["a"])
    with pytest.raises(ValueError, match="match exactly"):
        pair(left, ({"a": ("g", 1.0)}, 1.0))
