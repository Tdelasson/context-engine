# Search latency on a laptop CPU

Recorded on 2026-12-24 for the search part of #80. Defaults are unchanged.

| Method | Median | 95th percentile | Median, 2 threads | Held-out evidence found |
| --- | ---: | ---: | ---: | ---: |
| Lexical | 52 ms | 58 ms | 53 ms | 61.8% |
| Dense (default) | 63 ms | 67 ms | 67 ms | 50.0% |
| Hybrid | 171 ms | 179 ms | 179 ms | 61.8% |
| Hybrid + reranking 10 | 322 ms | 351 ms | 446 ms | 66.4% |
| Hybrid + reranking 20 | 466 ms | 510 ms | 707 ms | 70.9% |

- Reranking 20 results adds about 0.3 seconds to hybrid search and finds the most evidence.
- Reranking 10 instead of 20 saves about 0.14 seconds and loses 4.5 points of evidence.
- An earlier full run with a prototype of this script gave medians within 5 ms and the same
  evidence scores.
- Loading the models and indexing the 29 documents took 138 seconds. The benchmark process peaked
  at 783 MB, excluding Qdrant.

## How it was measured

AMD Ryzen 7 5700U, 14 GiB RAM, no GPU. PyTorch used 8 threads by default. Qdrant 1.20.0 ran in a
local container; the client was 1.21.0. The index held 3,135 passages from the technical-v1
documents, with 128/16 chunks and MiniLM-L6 embeddings.

Each time covers one whole search returning five results, including embedding the question. After
four warm-up questions, all 124 questions ran twice per method in shuffled order; the two-thread
figures use 40 questions, also twice. There were no failures. Evidence scores use the
[v3 labels](technical-independent-label-review.md) and 55 held-out questions.

## Not measured

Larger collections, simultaneous searches, Qdrant's memory and storage, first-search latency after
startup, evidence selection and answer generation. #80 stays open for these. The evidence scores
cover Python documentation only, so they do not settle a default for other data.

## Reproduce

Needs the `benchmark` and `qdrant` extras, local model snapshots and a running Qdrant. It takes
about 10 minutes; leave the machine otherwise idle.

```bash
PYTHONPATH=src python -m benchmarks.benchmark_search_latency \
  --embedding-reference "$L6_SNAPSHOT" --reranking-reference "$RERANKER_SNAPSHOT" \
  --qdrant-url http://127.0.0.1:6333 --output /tmp/search-latency.json.gz
```

Raw samples: `benchmarks/results/technical-v3-search-latency.json.gz`. The reranker's local path
was replaced with its model name and revision.
