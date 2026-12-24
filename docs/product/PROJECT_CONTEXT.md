# Context Engine — Project Context

## Project

Context Engine is a local-first context-aware agent runtime for building intelligent, controllable AI applications.

The first reference application will be Context-Aware DJ.

## Current milestone

M1–M4 complete. M5 — Modern RAG is in progress: the retrieval pipeline is merged, and
search and answer quality are measured (#77–#79). Load testing (#80) remains. Next: M6 —
Context Engine.

## Development workflow

Issue
→ AI coding agent
→ Feature Branch
→ PR
→ CI
→ Human review
→ Merge

AI coding agents are used for issue-driven implementation and must follow `AGENTS.md`.
Pull requests receive automated review before human review.

## Source of truth

- Product requirements: `docs/product/prd.md`
- Roadmap: `docs/product/roadmap.md`
- Architecture: `docs/architecture/overview.md`
- Embedding & Retrieval architecture: `docs/architecture/embedding-and-retrieval.md`
- Tool Runtime architecture: `docs/architecture/tool-runtime.md`
- Architecture decisions: `docs/architecture/decisions/`
- AI agent rules: `AGENTS.md`

## Core architecture decisions

- Agent Runtime owns execution state and state transitions.
- State transitions are explicit and deterministic.
- AgentExecutionState is immutable.
- Applications may register tools, but tools must pass through runtime validation and policy before execution.
- Tool policy can allow, deny, or require human approval.
- Human approval is resolved through a provider-independent runtime abstraction.
- Tool execution produces structured ToolResults and execution traces.
- Model access is provider-independent.
- Embedding generation is provider-independent through `EmbeddingProvider`.
- Initial embedding inference uses direct local execution through `LocalEmbeddingProvider`; Ollama is not required.
- `EmbeddingProvider` distinguishes document and query embedding and supports batch document embedding.
- One embedding model/configuration is used per vector-store collection.
- `VectorStore` stores and searches vectors; it does not generate embeddings.
- Qdrant is the initial vector-store implementation and runs locally through Docker.
- Cosine similarity is the initial metric, subject to embedding-model recommendations.
- Retrieval is exposed through a dedicated `Retriever` abstraction.
- M4 uses simple document ingestion and stores document content alongside vector-store records.
- Context is logically separated from knowledge and retrieval.
- Security boundaries must prevent model-generated actions and tools from bypassing runtime policy.

## Current implementation

### M1 Foundation

Complete:
- repository structure and documentation
- Python project configuration
- pytest, ruff, mypy, and pre-commit
- GitHub Actions CI

### M2 Agent Runtime

Complete:
- explicit AgentExecutionState and transition map
- deterministic AgentRuntime execution loop
- provider-independent ModelGateway
- structured model/tool-call contracts
- Ollama gateway integration

### M3 Deterministic Tool Use

Complete:
- typed tool interface and registry
- input schema validation
- deterministic ToolRuntime execution
- ALLOW / DENY / REQUIRE_APPROVAL policy decisions
- structured tool errors
- ToolExecutionTrace
- provider-independent human approval resolver
- end-to-end local Ollama calculator tool-calling integration

Implementation sequence:
- #29 End-to-end calculator agent integration
- #32 Tool policy enforcement
- #34 Deterministic tool execution tracing
- #36 Human approval for selected tool calls

## Current work

M4 delivered embedding contracts, direct local inference, Qdrant-backed storage and filtering,
simple ingestion, retrieval, the model-independent benchmark, and the `search_documents` tool.

The integrated Agent Workbench (#53, PR #57) is merged. It supports live local model proposals,
deterministic document search/calculation, uploads, evidence, and execution traces, first through a Streamlit workbench and now through the React app (the Streamlit workbench was removed in #93).
See `docs/product/agent-workbench.md` for setup, behavior, failure guidance, and live verification.

M5 processing, PDF extraction, chunking, and durable source ingestion (#59–#62) are implemented.
The chunked dense benchmark (#64, PR #71) is implemented, with pinned source evidence spans,
development/held-out queries, recorded MiniLM chunk/model comparisons, and deployed Qdrant
verification. See [the dense benchmark report](../experiments/m5-chunked-dense-benchmark.md)
for results, failure analysis, and measurement limits. Retrieval defaults are unchanged.
Lexical BM25 (#66, PR #72), hybrid reciprocal rank fusion (#67, PR #74), and optional local
cross-encoder reranking (#68, PR #73) are implemented with recorded comparisons against
the evidence-span benchmark. Hybrid retrieval with reranking is the default (ADR-019). Optional deterministic evidence
selection and application-controlled token budgeting (#69) are implemented with pinned
answering-tokenizer accounting and recorded dense/hybrid-reranked comparisons. See
[the selection report](../experiments/m5-evidence-selection.md) for coverage regressions
and the distinction between evidence JSON budgets and full request context limits.
Automatic context assembly remains M6 work.

## M4 Candidate Models

- BGE-M3
- Qwen3-Embedding-0.6B
- Qwen3-Embedding-8B
- nomic-embed-text
- all-MiniLM-L6-v2

The initial default is `sentence-transformers/all-MiniLM-L6-v2`, selected by the M4 benchmark on
the recorded local CPU environment. It matched the strongest measured retrieval quality while using
the smallest parameter footprint and providing the best local throughput and query latency. The
Qwen3-Embedding-8B candidate remains a documented hardware exclusion and should be evaluated when
suitable hardware is available.

## M4 Evaluation

M4 uses a small hand-curated, model-independent retrieval dataset. It measures Recall@K, MRR, NDCG@K, embedding throughput/latency, vector-search latency, memory usage, model size, and vector dimensionality.

This focused benchmark establishes an M4 baseline. The broader evaluation and MLOps framework remains a later M9 concern.

## Roadmap

M1 Foundation
↓
M2 Agent Runtime
↓
M3 Deterministic Tool Use
↓
M4 Embeddings & Vector Search
↓
M5 Modern RAG
↓
M6 Context Engine
↓
M7 Local LLM Inference
↓
M8 Context-Aware DJ
↓
M9 Evaluation & MLOps
↓
M10 Hardening & v1.0

## Staged technical-workbench evaluation

The #77–#79 follow-up adds a pinned public-document dataset, controlled staged
retrieval/selection comparisons and an opt-in actual-runtime answer runner. Authored
labels and generated answers require independent review; provisional evidence
results are not certified answer accuracy. See
[the evaluation report](../experiments/english-technical-rag-evaluation.md).
Answer quality with two local models is in
[the answer report](../experiments/rag-answer-quality.md). Search latency (#80) is measured; memory and
load are not.
