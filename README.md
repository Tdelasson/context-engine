# Context Engine

> A local-first, context-aware agent runtime for building controllable AI applications.

Context Engine keeps probabilistic model behavior separate from deterministic application
behavior. The model proposes actions; the runtime validates, authorizes, executes, and
records them. Everything runs locally: Ollama for the language model, local embedding
inference, and Qdrant for search.

It is an engineering and learning project covering agentic AI, deterministic tool use,
modern RAG, local inference, and evaluation. The planned reference application is a
**Context-Aware DJ**.

## How it works

```text
User prompt
    ↓
LLM proposes a tool call
    ↓
Schema validation → Policy (allow / deny / require approval)
    ↓
Deterministic tool execution
    ↓
Structured result + execution trace
    ↓
LLM answers from the result
```

The model never executes a tool or changes runtime state directly.

## Status

Milestones 1–4 are complete and milestone 5 (Modern RAG) is in its final stage.

| Area | State |
| --- | --- |
| Agent runtime with an explicit state machine | Done |
| Tool runtime: validation, policy, human approval, tracing | Done |
| Local embeddings, Qdrant vector search, retrieval benchmark | Done |
| Document processing (text, Markdown, PDF), chunking, durable ingestion | Done |
| Lexical BM25, hybrid retrieval, cross-encoder reranking, evidence selection | Done (hybrid with reranking is the default; evidence selection is optional) |
| Typed run events, core application facade, and `/api/v1` HTTP API with a live event stream | Done |
| Configurable tool approval with an interactive approve/reject flow | Done |
| React app: run thread, live technical inspector, and Knowledge sources screen (replaces the Streamlit workbench) | Done |
| Larger RAG evaluation: dataset, ablations, answer quality | In progress |
| Context system, inference optimization, Context-Aware DJ | Planned |

See the [roadmap](docs/product/roadmap.md) for details.

## Try it

The Context Engine app is a local React UI where you can ask questions over indexed
documents, upload your own, approve tool calls, and inspect every tool call and trace.

You need Python 3.11+, [Node.js](https://nodejs.org) LTS, [Ollama](https://ollama.com), and
Docker.

```bash
git clone https://github.com/Tdelasson/context-engine.git
cd context-engine
python -m pip install -e ".[api,pdf]" "huggingface-hub>=0.34"
docker run --rm -p 6333:6333 qdrant/qdrant
```

In a second terminal, build the React app and start the API, which also serves the UI:

```bash
ollama pull llama3.2:1b
hf download cross-encoder/ms-marco-MiniLM-L6-v2 config.json model.safetensors \
  tokenizer.json tokenizer_config.json special_tokens_map.json vocab.txt
cd frontend
npm ci
npm run build
cd ..
python -m context_engine.api --static-dir frontend/dist
```

Open `http://127.0.0.1:8000`. The first start downloads a small embedding model.
The reranking model (about 92 MB) is only read from local files, so download it first as above.
Configuration, optional retrieval strategies, and troubleshooting are in the
[app guide](docs/product/agent-workbench.md).

The UI ([`frontend/`](frontend/)) shows the run thread with a live technical inspector, an
approve/reject flow for tools that need approval, and a Knowledge screen for uploading and
managing sources. For development, run `npm run dev` in `frontend/` next to the API; it
proxies `/api` to port 8000.

### Local HTTP API

`python -m context_engine.api` serves `/api/v1` on `127.0.0.1:8000` (OpenAPI at
`/openapi.json`). It has no authentication and is for local use only. See the
[HTTP API reference](docs/api/http-api.md).

## Documentation

- [Product requirements](docs/product/prd.md) and [roadmap](docs/product/roadmap.md)
- [Architecture overview](docs/architecture/overview.md), with
  [tool runtime](docs/architecture/tool-runtime.md) and
  [embedding and retrieval](docs/architecture/embedding-and-retrieval.md) details
- [Architecture decision records](docs/architecture/decisions/)
- [API notes](docs/api/) for processing, chunking, ingestion, and reranking
- [Experiments and benchmark results](docs/experiments/)

## Contributing

Development setup, validation commands, and opt-in integration tests are in
[CONTRIBUTING.md](CONTRIBUTING.md). Rules for AI coding agents are in [AGENTS.md](AGENTS.md).

## License

[MIT](LICENSE)
