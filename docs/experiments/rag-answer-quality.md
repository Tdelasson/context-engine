# How good are the answers?

Report for #79, recorded on 2026-12-24. It ran the app's own path (prompt, tools, reranked hybrid
search, three passages, at most four model calls) on the [v3 questions](technical-independent-label-review.md)
with two local models.

**The app is not ready to answer document questions with these models.** `llama3.2:1b` answered 29
of 112 answerable questions correctly. `llama3.2:3b` did better on a 30-question sample, but was
too slow for the app's 30-second limit on the test laptop.

**Who scored this:** one AI read every answer and applied the [rubric](rag-answer-review-rubric.md).
No human or second reviewer has checked the scores, which the rubric asks for. It also knew which
model wrote each answer. The notes are in the saved results, so every score can be checked.

## `llama3.2:1b`, all 124 questions

| Answerable questions | Development (57) | Held-out (55) |
| --- | ---: | ---: |
| Correct | 29.8% (17.5 to 41.2) | 29.1% (21.4 to 40.0) |
| States every required fact | 28.1% (15.8 to 42.9) | 20.0% (10.7 to 29.1) |

"Correct" here is the rubric's factual check, which also accepts four partial answers without
mistakes. By the stricter grade below, 29 of 112 are right.

| Grade, both splits | Answerable (112) |
| --- | ---: |
| Right | 29 |
| Partly right | 22 |
| Wrong | 39 |
| Said it could not answer | 13 |
| No usable answer | 9 |

Of the 12 unanswerable questions, 2 got a clean "not in the documents" answer, 3 said so and then
speculated, 6 got an invented answer and 1 ran out of model calls.

## Both models on the same 30 held-out questions

| | 1B | 3B |
| --- | ---: | ---: |
| Right, of 27 answerable | 5 | 13 |
| Partly right | 7 | 3 |
| Wrong | 10 | 4 |
| Said it could not answer | 4 | 0 |
| No usable answer | 1 | 7 |
| Correctly said "not in the documents", of 3 | 0 | 3 |
| Median model time per question | 18 s | 39 s |
| Questions with a model call over 30 s | 0 | 23 |

3B alone was right on 11 questions and 1B alone on 3. This is a small sample.

## Search or model?

| `llama3.2:1b`, answerable questions | Right |
| --- | ---: |
| Every required fact was in the passages (35) | 18 |
| Something was missing (77) | 11 |

Both parts lose answers. With the user's exact question, the same search finds more, so much of
the search loss comes from the words the model searches for. In 17 of all 124 questions, 1B called
the calculator first. 3B sometimes wrote a tool call as plain text, which the app then showed as the
answer. These are app problems that a separate change addresses.

## Citations and task success

No answer cites its passages, because the app's prompt does not ask for citations. Citation support
is therefore 0, and the rubric's combined "task success" is 1.6% for 1B on both splits. That number
says more about the missing citations than about the answers.

## Request size and time

| | 1B | 3B |
| --- | ---: | ---: |
| Model calls | 244 | 59 |
| Input tokens reported by Ollama, median | 280 | 287 |
| Input tokens reported by Ollama, maximum | 2,198 | 2,259 |
| Time per call, median | 1.8 s | 9.1 s |
| Time per call, 95th percentile | 22.6 s | 53.0 s |
| Time per call, maximum | 29.7 s | 59.9 s |

One search fits in Ollama's default 4,096 tokens; two of these results would not leave room for an
answer. The times are from one laptop (16 GB memory, processor only) with other light work
running, so use them as a rough guide. The runs allowed 300 seconds per call instead of the app's 30.

## Setup

| | |
| --- | --- |
| Models | `llama3.2:1b` Q8_0 (`baf6a787fdff`), `llama3.2:3b` Q4_K_M (`a80c4f17acd5`) |
| Server | Ollama 0.40.16, default context, at most 256 answer tokens |
| Search | 128/16 chunks, MiniLM-L6 embeddings, 20 candidates reranked, 3 passages |

Ollama ran out of memory in a first 3B attempt while 1B was still loaded. That attempt saved no
answers and is not counted. The retry had only 3B loaded.

## What is still unknown

- Whether a human or a second reviewer agrees with the scores.
- Long conversations and several searches in one run. The earlier
  [long-history test](english-technical-rag-evaluation.md) timed out.
- How much answers vary between runs; no question was repeated.
- Whether Ollama cut any input. It does not report this.
- Time to the first word, and results on a computer with a graphics card.
- Anything other than Python documentation.

## Reproduce

Needs Ollama, a Qdrant server and the local model folders. Add `--query-ids` for a sample.

```bash
PYTHONPATH=src python -m benchmarks.benchmark_rag_answers --setup app \
  --model-id llama3.2:1b --timeout-seconds 300 \
  --embedding-reference /path/to/all-MiniLM-L6-v2 \
  --reranking-reference /path/to/ms-marco-MiniLM-L6-v2 \
  --qdrant-url http://127.0.0.1:6333 --output /tmp/answers.json.gz
```

Scored answers: [1B](../../benchmarks/results/technical-v3-answers-llama32-1b.json.gz),
[3B](../../benchmarks/results/technical-v3-answers-llama32-3b.json.gz). The local model path in them
was replaced with the model's name.
