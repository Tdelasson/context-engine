"""Regrade saved retrieval artifacts against another label revision, without a tokenizer or model.

Rankings, selected passages and token counts are read from the artifact and never recomputed;
use ``replay_rag_ablation`` to verify those.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from statistics import mean
from typing import Any

from benchmarks.compare_rag_ablation import chosen_held_out
from benchmarks.evaluation_artifacts import read_artifact
from benchmarks.technical_dataset import (
    TechnicalDataset,
    TechnicalQuery,
    grouped_interval,
    load_technical_dataset,
    measure_evidence,
    require_same_corpus,
)
from context_engine.retrieval import Document, SearchResult

STAGES = ("candidates_20", "ranked_5", "selected")


def without_declarations(query: TechnicalQuery, texts: Mapping[str, str]) -> TechnicalQuery:
    """Drop bare API-name spans, so a passage counts even when its heading was cut off."""
    requirements = []
    for fact in query.requirements:
        alternatives = []
        for item in fact.alternatives:
            described = tuple(
                s
                for s in item.spans
                if len(texts[s.source_id][s.start_offset : s.end_offset].split()) > 1
            )
            alternatives.append(replace(item, spans=described or item.spans))
        requirements.append(replace(fact, alternatives=tuple(alternatives)))
    return replace(query, requirements=tuple(requirements))


def regrade(
    artifact: dict[str, Any], dataset: TechnicalDataset, *, ignore_declarations: bool = False
) -> dict[str, Any]:
    """Held-out complete-fact recall per path, at each path's frozen development choice."""
    require_same_corpus(artifact["dataset"], dataset)
    texts = {s.provenance.source_id: s.text for s in dataset.corpus.processed_sources}
    revisions = {
        s.provenance.source_id: s.provenance.content_sha256
        for s in dataset.corpus.processed_sources
    }
    queries = {q.query_id: q for q in dataset.queries}
    paths: dict[str, Any] = {}
    per_query: dict[str, dict[str, float]] = {}
    for path in artifact["chosen_on_development"]:
        scores: dict[str, list[tuple[str, float]]] = {stage: [] for stage in STAGES}
        complete, losses, tokens = [], Counter[str](), []
        for query_id, row in chosen_held_out(artifact, path).items():
            query = queries[query_id]
            if row["selected_output"]["query"] != query.text:
                raise ValueError("Changed query text requires new retrieval, not regrading.")
            saved = [c["document"] for c in artifact["saved_candidates"][f"{path}:{query_id}"]]
            if any(
                d["metadata"]["content_sha256"] != revisions.get(d["metadata"]["source_id"])
                for d in saved
            ):
                raise ValueError("Candidate source revisions do not match the label corpus.")
            tokens.append(row["token_count"])
            if not query.requirements:
                continue
            if ignore_declarations:
                query = without_declarations(query, texts)
            candidates = [SearchResult(Document.from_mapping(**d), 0.0) for d in saved]
            by_id = {c.document.document_id: c for c in candidates}
            measured = {
                "candidates_20": measure_evidence(candidates, query),
                "ranked_5": measure_evidence(candidates[:5], query),
                "selected": measure_evidence([by_id[i] for i in row["selected_ids"]], query),
            }
            for stage in STAGES:
                scores[stage].append((query.group, measured[stage]["recall"]))
            complete.append(float(measured["selected"]["all_required"]))
            per_query.setdefault(query_id, {})[path] = measured["selected"]["recall"]
            for key, covered in measured["selected"]["coverage"].items():
                if covered < 1:
                    found = measured["candidates_20"]["coverage"][key] == 1
                    losses["found_but_ranked_too_low" if found else "not_found"] += 1
        paths[path] = {
            **{stage: grouped_interval(scores[stage]) for stage in STAGES},
            "all_required": mean(complete) if complete else None,
            "mean_tokens": mean(tokens) if tokens else None,
            "losses": dict(losses),
        }
    return {
        "dataset_id": dataset.corpus.dataset_id,
        "dataset_sha256": dataset.corpus.sha256,
        "ignore_declarations": ignore_declarations,
        "paths": paths,
        "per_query_selected_recall": per_query,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    artifact, dataset = read_artifact(args.artifact), load_technical_dataset(args.dataset)
    report = {
        "artifact": args.artifact.name,
        "strict": regrade(artifact, dataset),
        "declarations_ignored": regrade(artifact, dataset, ignore_declarations=True),
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
