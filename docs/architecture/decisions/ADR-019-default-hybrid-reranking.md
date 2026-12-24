# ADR-019: Hybrid retrieval with reranking as the default

- **Status:** Accepted
- **Date:** 2026-12-24
- **Related issues:** #77, #78, #80

## Context

Dense retrieval stayed the default while the evidence for alternatives was weak. The larger
technical set now separates the strategies. Held-out evidence found in the top five results, and
median search time on a laptop CPU:

| Strategy | Evidence found | Median time |
| --- | ---: | ---: |
| Dense | 50.0% | 63 ms |
| Lexical | 61.8% | 52 ms |
| Hybrid | 61.8% | 171 ms |
| Hybrid + reranking 20 candidates | 70.9% | 466 ms |

Reranked results beat dense by 20.9 points (95% interval 5.6 to 36.1). See the
[label review](../../experiments/technical-independent-label-review.md) and the
[latency report](../../experiments/search-latency.md).

## Decision

The application defaults to hybrid retrieval followed by local cross-encoder reranking of 20
candidates. Dense and lexical retrieval, and turning reranking off, remain settings. Evidence
selection stays off. The reranking model is still loaded only from local files, as in ADR-012.

The app no longer sends ranking stages to the model. They move to the tool trace as
`diagnostics["ranking"]`, following ADR-017, and the inspector reads them there. With hybrid
reranking they added about 5,000 characters per search. In the live check that overflowed
Ollama's 4,096-token context for `llama3.2:1b`: the prompt was cut and neither of two questions
got an answer. The library option `include_ranking_diagnostics` keeps its old default, so recorded
benchmarks stay reproducible.

## Alternatives

- **Keep dense:** about 0.4 seconds faster per search, but finds the least evidence.
- **Hybrid without reranking:** found no more held-out evidence than lexical alone.
- **Rerank 10 candidates:** saves about 0.14 seconds and loses 4.5 points.
- **Download the model automatically:** simpler setup, but reverses the explicit-download rule in
  ADR-012.

## Consequences

- Setup has one more step: downloading the reranking model (about 92 MB). Without it the app stops
  at startup with a `reranking` error. There is no silent fallback to another strategy.
- Hybrid uses the combined collection, so files uploaded under the dense default must be uploaded
  again. The old collection is not changed or deleted.
- API clients that read ranking stages from `tool_results[].output` must read
  `traces[].diagnostics.ranking` instead.
- Qdrant 1.16.3 or newer is required.
- The evidence comes from Python documentation with AI-reviewed labels, and measures finding
  evidence rather than answer quality. Recheck the choice on the DJ application's own data.
