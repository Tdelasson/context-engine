# ADR-021: Make tool use work for small local models

- **Status:** Accepted
- **Date:** 2026-12-24
- **Related issues:** #79
- **Extends:** ADR-017 and ADR-019

## Context

Running the app's own setup on the technical questions showed five problems that a larger model
alone does not solve:

1. A reply with several tool calls ended the run with an error.
2. `llama3.2:1b` often chose the calculator for names such as `statistics.mean`.
3. It searched for one or two words instead of the question.
4. `llama3.2:3b` sometimes printed a tool call as text, which the app showed as the answer.
5. An answer that hit the length limit was asked for again with the same input. At temperature 0
   that gives the same answer until the iterations run out.

Only about a fifth of a search result was passage text. The rest was hashes, offsets and
configuration, so two search results did not fit in Ollama's default 4,096-token context.

## Decision

1. **Run up to four tool calls from one reply, one at a time, in order.** Each passes validation,
   policy and approval by itself. With more than four, the run fails and none of them run.
   `ModelResponse.further_tool_calls` holds the calls after the first.
2. **Say in the tool descriptions when to use each tool**, and describe each input.
   `ToolInputField` gains an optional `description`. The system prompt is unchanged.
3. **Give the model only the passage and its origin.** Scores and full metadata move to
   `diagnostics["passages"]` on the trace. `include_source_metadata` keeps the old rendering for
   the published benchmarks.
4. **Tell the model what was wrong before asking again.** This covers answers that were cut off
   and tool calls printed as text. A printed call is never run, because it skipped the provider's
   tool format.

## Choosing the descriptions

First replies of `llama3.2:1b` on the 63 development questions, plus eight arithmetic questions:

| Wording | Chose the calculator | Search found every fact, of 57 | Arithmetic sent to the calculator, of 8 |
| --- | ---: | ---: | ---: |
| Before | 14 | 12 | 8 |
| **New descriptions** | **2** | **22** | **8** |
| New system prompt | 4 | 17 | 7 |
| Both | 0 | 21 | 8 |

Searching with the user's exact question finds every fact for 27 of the 57, so the model still
loses some by rewording.

## Measured effect

The same questions before and after, in the app's own setup on one laptop. One AI scored all
answers with the rubric and knew which version wrote them.

| Held-out questions | 1B before | 1B after | 3B before | 3B after |
| --- | ---: | ---: | ---: | ---: |
| Questions | 61 | 61 | 30 | 30 |
| Right, of 55 and 27 answerable | 13 | **21** | 13 | **20** |
| Partly right | 12 | 18 | 3 | 4 |
| Wrong | 21 | 14 | 4 | 3 |
| Said it could not answer | 5 | 0 | 0 | 0 |
| No usable answer | 4 | 2 | 7 | 0 |
| Search found every fact | 24 | 28 | 13 | 18 |
| Used the calculator | 7 | 0 | 0 | 0 |
| **Invented an answer, of 6 and 3 unanswerable** | 3 | **5** | 0 | **1** |
| Median model time per question | 18.6 s | 6.4 s | 39.5 s | 14.1 s |
| Questions with a call over 30 s | 0 | 0 | 23 | 0 |
| Median input tokens per question | 2,362 | 1,044 | 2,381 | 1,064 |

- **Invented answers did not improve and may be worse.** The models now nearly always answer.
  Nine unanswerable questions are too few to be sure, but this needs its own fix.
- All changes were measured together, so this does not say which one helped most.
- The two remaining 1B failures printed a tool call in a form the check missed. It was added
  afterwards, so the table does not include it.
- Scored answers: [1B](../../../benchmarks/results/technical-v3-answers-llama32-1b-adr021.json.gz),
  [3B](../../../benchmarks/results/technical-v3-answers-llama32-3b-adr021.json.gz).

## Alternatives

- **Run only the first of several calls.** This silently drops part of what the model asked for.
- **Run calls in parallel.** Approvals and traces are simpler to follow in order, and the tools
  are fast compared with the model.
- **Always search with the user's question.** It finds more, but takes the search away from the
  model. It is worth testing next.
- **Turn printed calls into real ones.** Many are invalid JSON or name tools that do not exist.

## Consequences

- One reply can start several side effects, so tools that need approval ask once per call.
- The inspector shows the latest successful search in its evidence view. Earlier searches in the
  same run are in the trace.
- Clients that read `score` or `metadata` from `tool_results[].output` must read
  `traces[].diagnostics.passages`.
