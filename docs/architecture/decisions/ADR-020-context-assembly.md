# ADR-020: Context assembly, built around the DJ's needs

- **Status:** Accepted; step 1 is implemented
- **Date:** 2026-12-24
- **Related milestones:** M6 (Context Engine), M8 (Context-Aware DJ)

## Context

The agent runtime passes through a `CONTEXT` state that does nothing, and the
`context_engine.context` package is empty. A run sees only the system prompt, the user's message
and tool results. The DJ needs more: what the user is doing now, what they prefer, and what they
have listened to before.

Building the DJ first would put that logic inside one application. Building a general context
system first risks guessing what an application needs. The model's input is also small: with
`llama3.2:1b`, Ollama uses 4,096 tokens, and a run with one search already uses about 2,350 for
input and reserves 256 for the answer.

## Decision

Build the context system first, in small steps, with DJ requests as its test cases.

1. **Two kinds of context item.** A *fact* is true until replaced ("prefers instrumental music
   while coding"). An *event* happened at a time ("played track X at 14:02 while coding"). Both
   carry an ID, text, source, time and optional expiry. *Memories* derived by a model come later.
2. **Sources behind one interface.** A source returns items for a request. The first are the
   current session, which the user states explicitly, and stored items.
3. **SQLite storage**, as the architecture already plans. Python includes it, so there is no new
   dependency. Items stay on this machine and the user can list and delete them.
4. **Deterministic selection in code, not by the model.** Drop expired items, rank by relevance
   and recency, then fill a fixed token budget, 500 to start. The same input always gives the
   same result.
5. **The application assembles context before the first model call**, during the `CONTEXT` state.
   It is marked as information about the user, not as instructions.
6. **Every choice is visible.** A run event lists which items were used, which were left out and
   why, without copying private text into the event.

## Steps

| Step | Result |
| --- | --- |
| 1 | Item types, SQLite store, and deterministic selection with tests |
| 2 | Agent runs use selected context, with the run event and inspector view |
| 3 | A small set of DJ requests with the items each should use, to measure selection |
| 4 | Listening history import, as events |
| 5 | DJ tools: search tracks, then create a playlist with the user's approval |

Step 1 fixes these starting rules, to be measured in step 3:

- Relevance is the share of the request's words found in the item, ignoring common words. It does
  not know that "code" and "coding" are related.
- Recency adds up to 0.25 and halves every 14 days.
- An event must share a word with the request. A fact need not, but then ranks lower.
- Token counts are estimated at three bytes per token, because no exact tokenizer is available for
  every local model.

## Alternatives

- **Start with the DJ application.** Faster to demo, but context would be tied to music and have to
  be pulled out later.
- **Build the full context system first**, with memories, decay and conflict handling. Too much
  guessing before one real use.
- **Store context in the document index.** Simple, but documents have no expiry or current state,
  and private context would mix with uploaded files.
- **Let the model fetch context with a tool.** Small models often skip tool calls, so important
  context could be missed.

## Consequences

- The runtime gains one optional input. Runs without context behave as they do today.
- Context competes with search results for the model's input, so the budget must be measured.
- Relevance starts simple and must be tested against step 3 before anything more complex is added.
- Where listening history comes from is not decided here. Connecting an external music service
  needs its own decision about access and privacy.
