# Independent AI label review and v3 results

Recorded on 2026-12-24 at the repository owner's request. The reviewer was Claude Opus 5.6,
an AI other than the labels' author (Codex). **No human has reviewed these labels.**

## What was judged

All 136 questions: 124 main and 12 published-PDF. Each reference fact was compared with its
labelled source text. No reference fact or answerability label was wrong. 42 main records
changed (34 questions and the 8 compound questions that reuse them); the other 94 are approved.
Changed records stay `draft`, because a reviewer cannot independently approve its own edits.

| Problem in v2 | Change in v3 |
| --- | --- |
| The filtering fact in `pdf-two-page` was labelled with a blank line | Labelled the filtering paragraph |
| 19 labels required text their reference fact does not use | Trimmed to the answering text |
| 15 labels required a separate heading although the statement identifies its subject | Accepted the statement alone |
| 4 questions had another passage stating the whole fact | Accepted that passage |

Example: `mkstemp` counted as missed on all four methods although each returned "the user of
`mkstemp` is responsible for deleting the temporary file", because the heading was cut off.

The rules were applied to both splits. The extra passages came from questions that at least one
method missed, pooled over all four methods.
The [ledger](../../benchmarks/data/retrieval/evidence-review-2026-12-24.json) lists every
decision; v1 and v2 are unchanged.

## Held-out results

The saved rankings and passages are the same as before; only the grading changed. Recall is the
share of required facts fully contained in the five passages given to the model, over 55 answerable
questions. It is not answer accuracy.

| Method | v2 labels | v3 labels | 95% interval (v3) | v3, headings never required | Found in top 20 (v3) |
| --- | ---: | ---: | --- | ---: | ---: |
| Dense (default) | 39.1% | 50.0% | 37.0–62.3% | 50.0% | 80.9% |
| Lexical | 51.8% | 61.8% | 54.5–69.1% | 63.6% | 76.4% |
| Hybrid | 55.5% | 61.8% | 46.3–76.4% | 64.5% | 86.4% |
| Hybrid + reranking | 64.5% | 70.9% | 60.9–81.8% | 72.7% | 86.4% |

- Reranking beats dense by 20.9 points (5.6–36.1), hybrid by 9.1 (0.9–18.5) and lexical by 9.1
  (3.5–15.7). It leads under v2, v3 and the heading-free check.
- Hybrid without reranking no longer leads lexical.
- For dense, 19 of 32 missed facts were in the top 20 but ranked too low; 13 were not found.
- The published-PDF diagnostic is unchanged: 0% for dense, lexical and hybrid, 16.7% for
  reranked, over six questions on one topic.

## Limits

These questions had already been inspected, so this is not fresh validation. The held-out set has
only six topic groups, all Python documentation. Speed and memory are not measured here (#80).
Defaults are unchanged.

## Reproduce

No tokenizer, model or server is needed. The same tool reproduces the published v2 scores from
the v2 manifests.

```bash
PYTHONPATH=src python -m benchmarks.regrade_retrieval \
  --artifact benchmarks/results/technical-v2-qdrant-128-16.json.gz \
  --dataset benchmarks/data/retrieval/technical-v1/dataset-v3.json \
  --output /tmp/technical-v3-retrieval-regrade.json
```

Use `technical-pdf-v2-qdrant.json.gz` with the PDF v3 manifest for the PDF diagnostic.
