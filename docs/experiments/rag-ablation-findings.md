# Which search choices the evidence supports

Final report for #78, recorded on 2026-12-24. It rescored the saved comparisons on the current
[v3 labels](technical-independent-label-review.md); no search was rerun and nothing was retuned.

Scores are the share of required facts fully contained in the passages given to the model, over 55
held-out questions in six topic groups. They are not answer accuracy. Differences are in
percentage points with a 95% interval; an interval that includes zero is not a clear result.

## Supported

| Choice | Hypothesis | Result | Difference |
| --- | --- | --- | --- |
| Rerank hybrid results | A cross-encoder orders 20 candidates better | 61.8% → 70.9% | +9.1 (0.9 to 18.5) |
| Reranked hybrid over dense | Exact names and reranking help API questions | 50.0% → 70.9% | +20.9 (5.6 to 36.1) |
| Reranked hybrid over lexical | Same | 61.8% → 70.9% | +9.1 (3.5 to 15.7) |
| Leave ranking details out, hybrid | They use up the token budget | 44.5% → 61.8% | +17.3 (7.3 to 30.0) |
| Leave ranking details out, reranked | Same | 57.3% → 70.9% | +13.6 (7.9 to 18.5) |
| 128-token chunks with 16 overlap over 96/0 | Longer chunks keep facts whole | 35.5% → 50.0% | +14.5 (1.8 to 27.8) |
| 4,096 over 2,048 evidence tokens, reranked | More room fits more facts | 44.7% → 60.5% | +15.8 (5.3 to 31.6) |

The budget row uses the 57 development questions, because 2,048 was not run on held-out ones.
The chunk rows use dense search only.

## Not supported, or unclear

| Choice | Result | Difference |
| --- | --- | --- |
| Hybrid without reranking over lexical | 61.8% → 61.8% | 0.0 (-11.1 to 10.0) |
| Lexical over dense | 50.0% → 61.8% | +11.8 (-0.9 to 24.1) |
| MiniLM-L12 over L6 embeddings, at 96/0 | 35.5% → 34.5% | -0.9 (-11.8 to 7.1) |
| Removing overlapping passages (0.8) | unchanged on all four methods | 0.0 |
| Leaving ranking details out, dense | 50.0% → 50.0% | 0.0 |

Reranking 10 candidates instead of 20 lost 4.5 points and saved about 0.14 seconds; see the
[latency report](search-latency.md).

## Where facts are lost

| Method | Not in the top 20 | Found, but not passed on |
| --- | ---: | ---: |
| Dense | 13 | 19 |
| Lexical | 15 | 9 |
| Hybrid | 9 | 15 |
| Hybrid + reranking | 9 | 9 |

"Not in the top 20" can only be fixed by better search or chunking. "Found, but not passed on" is
a ranking or packaging loss.

## Controls and confounders

- Selection, overlap and ranking-detail comparisons replay identical candidates at an equal
  4,096-token budget. Both the search and the reranker see the same index.
- The chunk comparison changes size and overlap together, so it cannot say which one helped.
- L12 was only compared at 96/0, not at the chunk size in use.
- Hybrid weights, smoothing and candidate counts were fixed, not tuned.
- The questions had been inspected before the labels were corrected, so this is not fresh
  validation. All of it is Python documentation, in six topic groups.
- The original nine-question suite is too small to separate the methods. Its
  [results](english-technical-rag-evaluation.md) are kept and unchanged.

## What follows

The app uses 128/16 chunks, reranked hybrid search with 20 candidates, and keeps ranking details
out of the model's input (ADR-019). It passes three passages to the model, not the five measured
here, so its share of facts found will be lower. Evidence selection stays off: overlap removal
showed no benefit, and the budget only matters with more passages.

Still uncertain: other embedding models, tuned hybrid weights, and any data other than technical
documentation.

## Reproduce

No tokenizer, model or server is needed. The v2 labels reproduce the previously published scores.

```bash
PYTHONPATH=src python -m benchmarks.regrade_ablations \
  --dataset benchmarks/data/retrieval/technical-v1/dataset-v3.json \
  --output /tmp/technical-v3-ablation-regrade.json
```
