"""Answer scoring, app-setup fidelity, and runs that survive errors and resume."""

import json
import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.client import RemoteDisconnected
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import benchmarks.benchmark_rag_answers as runner
from benchmarks.benchmark_rag_ablation import FrozenRetriever
from benchmarks.benchmark_rag_answers import (
    EvaluationOllamaGateway,
    citation_identifiers,
    run_query,
    summarize_reviews,
)
from benchmarks.evaluation_artifacts import read_artifact
from context_engine.core.prompts import SYSTEM_PROMPT as APP_SYSTEM_PROMPT
from context_engine.core.settings import ApplicationSettings
from context_engine.models import ModelFinishReason, ModelRequest, ModelResponse, ModelToolCall
from context_engine.models.ollama import OllamaModelGateway
from tests.unit.benchmarks.test_rag_evaluation import fixture_query
from tests.unit.retrieval.test_evidence_selection import Counter, candidate
from tests.unit.tools.retrieval.test_agent_integration import _SequenceGateway


def call(tool: str, **arguments: object) -> ModelResponse:
    return ModelResponse(
        "fixture",
        "",
        ModelFinishReason.STOP,
        tool_call=ModelToolCall.from_mapping(tool, arguments),
    )


def reply(text: str) -> ModelResponse:
    return ModelResponse("fixture", text, ModelFinishReason.STOP)


def answered(responses: list[ModelResponse], **review: object) -> dict[str, Any]:
    """One real run of the fixture question, approved by a reviewer."""
    query, result = fixture_query()
    row = run_query(
        query,
        FrozenRetriever([result]),
        Counter(),
        _SequenceGateway(responses),
        model_id="fixture",
    )
    row["review"].update(
        {
            "status": "approved",
            "reviewer": "reviewer",
            "requirements": {"fact": True},
            "factual_correctness": True,
            "unsupported_claims": False,
            "citation_support": True,
            "abstained": False,
            **review,
        }
    )
    return row


def score(row: dict[str, Any], metric: str = "task_success") -> float:
    estimate = summarize_reviews([row])["splits"]["development"][metric]["estimate"]
    assert isinstance(estimate, float)
    return estimate


def delivered_id() -> str:
    return fixture_query()[1].document.document_id


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Fact [a-1, b-2].", ["a-1", "b-2"]),
        ("Fact [a-1; b-2].", ["a-1", "b-2"]),
        ("Fact [a-1][b-2].", ["a-1", "b-2"]),
        ("Values [1, 2, 3] and [see the docs, page 2].", []),
        ("Empty [] and [a-1, ].", []),
    ],
)
def test_citation_lists_are_parsed(answer: str, expected: list[str]) -> None:
    assert citation_identifiers(answer) == expected


@pytest.mark.parametrize("template", ["Fact [{id}].", "Fact [{id}, {id}].", "list[int] [{id}]."])
def test_approved_cited_answers_succeed(template: str) -> None:
    answer = template.format(id=delivered_id())
    row = answered([call("search_documents", query="q"), reply(answer)])
    assert score(row) == 1
    assert score(row, "citation_support") == 1


def test_citation_scoring_still_needs_delivered_evidence_and_reviewer_support() -> None:
    search = call("search_documents", query="q")
    unknown = answered([search, reply("Fact [invented].")])
    assert unknown["unknown_citation_ids"] == ["invented"]
    assert score(unknown) == 0 and score(unknown, "citation_support") == 0
    rejected = answered([search, reply(f"Fact [{delivered_id()}].")], citation_support=False)
    assert score(rejected) == 0 and score(rejected, "citation_support") == 0


def test_recovered_tool_error_does_not_fail_the_answer() -> None:
    final = reply(f"Fact [{delivered_id()}].")
    bad, good = call("search_documents", query=7), call("search_documents", query="q")
    recovered = answered([bad, good, final])
    assert [r["status"] for r in recovered["tool_results"]] == ["error", "success"]
    assert score(recovered) == 1
    assert score(answered([bad, final])) == 0


def test_untranslated_connection_error_becomes_a_failed_row() -> None:
    query, result = fixture_query()
    responses = iter([call("search_documents", query="q")])

    def generate(request: ModelRequest) -> ModelResponse:
        response = next(responses, None)
        if response is None:
            raise RemoteDisconnected("closed")
        return response

    row = run_query(
        query,
        FrozenRetriever([result]),
        Counter(),
        SimpleNamespace(generate=generate),
        model_id="fixture",
    )
    assert row["outcome"] == "failed" and row["error_message"] == "RemoteDisconnected: closed"
    assert row["model_iterations"] == 2 and row["tool_call_count"] == 1
    assert row["stages"]["selected"]["all_required"]


def test_app_setup_uses_the_apps_prompt_tools_and_search_defaults() -> None:
    query, _ = fixture_query()
    results = [candidate(identity=f"c{i}", start=i * 100, end=i * 100 + 10) for i in range(5)]
    gateway = _SequenceGateway(
        [
            call("calculator", expression="1 + 1"),
            call("search_documents", query="q"),
            reply("Answer"),
        ]
    )
    settings = ApplicationSettings()
    row = run_query(
        query,
        FrozenRetriever(results),
        None,
        gateway,
        model_id="fixture",
        app_settings=settings,
    )
    request = gateway.requests[0]
    assert request.messages[0].content == APP_SYSTEM_PROMPT
    assert {tool.name for tool in request.tools} == {"calculator", "search_documents"}
    assert request.max_output_tokens == settings.max_output_tokens
    assert [r["status"] for r in row["tool_results"]] == ["success", "success"]
    assert dict(row["tool_results"][1]["output"])["result_count"] == 3
    assert runner.searched_successfully(row)


def test_calculator_alone_is_not_a_search() -> None:
    query, result = fixture_query()
    row = run_query(
        query,
        FrozenRetriever([result]),
        None,
        _SequenceGateway([call("calculator", expression="1 + 1"), reply("2")]),
        model_id="fixture",
        app_settings=ApplicationSettings(),
    )
    assert row["tool_call_count"] == 1 and not runner.searched_successfully(row)


def test_truncated_passage_is_citable_but_not_credited_as_complete_evidence() -> None:
    query, _ = fixture_query()
    text = "x" * 2500
    long = candidate(text=text, start=0, end=len(text))
    row = run_query(
        query,
        FrozenRetriever([long]),
        None,
        _SequenceGateway(
            [call("search_documents", query="q"), reply(f"Fact [{long.document.document_id}].")]
        ),
        model_id="fixture",
        app_settings=ApplicationSettings(),
    )
    assert row["stages"]["retrieved"]["all_required"]
    assert not row["stages"]["selected"]["all_required"]
    assert not row["unknown_citation_ids"]


def test_provider_controls_are_sent_only_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(OllamaModelGateway, "_execute_chat_request", lambda self, payload: {})
    unset = EvaluationOllamaGateway(counter=None, context_tokens=None, seed=None)
    unset._execute_chat_request({"options": {"num_predict": 5}})
    assert unset.payloads[0]["payload"]["options"] == {"num_predict": 5}
    assert unset.payloads[0]["serialized_payload_proxy_tokens"] is None
    explicit = EvaluationOllamaGateway(counter=None, context_tokens=9, seed=0, num_thread=4)
    explicit._execute_chat_request({})
    assert explicit.payloads[0]["payload"]["options"] == {
        "num_ctx": 9,
        "seed": 0,
        "num_thread": 4,
    }
    with pytest.raises(ValueError, match="Thread count"):
        EvaluationOllamaGateway(counter=None, context_tokens=None, seed=None, num_thread=0)


Generate = Callable[[ModelRequest], ModelResponse]


class Cli:
    """The real command line with only indexing and the Ollama server replaced."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, output: Path) -> None:
        self.monkeypatch, self.output = monkeypatch, output
        for name in [name for name in os.environ if name.startswith("CONTEXT_ENGINE_")]:
            monkeypatch.delenv(name)
        self.path = ["--path", "dense"]
        self.asked: list[str] = []
        self.gateways: list[EvaluationOllamaGateway] = []
        self.server_up = True
        self.behaviour: Generate = lambda request: reply("Answer")

        @contextmanager
        def pipeline(*args: Any, **kwargs: Any) -> Iterator[tuple[Any, Any]]:
            yield {"dense": FrozenRetriever([])}, {"backend": "fixture"}

        def identity(url: str, model_id: str) -> dict[str, Any]:
            if not self.server_up:
                raise ConnectionRefusedError("server down")
            return {"model": {"name": model_id, "digest": "d"}}

        def generate(gateway: EvaluationOllamaGateway, request: ModelRequest) -> ModelResponse:
            self.gateways.append(gateway)
            self.asked.append(request.messages[-1].content or "")
            return self.behaviour(request)

        monkeypatch.setattr(runner, "indexed_pipeline", pipeline)
        monkeypatch.setattr(runner, "ollama_identity", identity)
        monkeypatch.setattr(EvaluationOllamaGateway, "generate", generate)

    def run(self, *extra: str) -> dict[str, Any]:
        arguments = ["runner", "--setup", "app", "--model-id", "llama3.2:1b", *self.path]
        arguments += ["--embedding-reference", "local", "--output", str(self.output)]
        arguments += ["--query-ids", "json-dumps", "json-load", "json-JSONDecoder", *extra]
        self.monkeypatch.setattr("sys.argv", arguments)
        runner.main()
        return self.saved()

    def saved(self) -> dict[str, Any]:
        return read_artifact(self.output)


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Cli:
    return Cli(monkeypatch, tmp_path / "answers.json")


def test_one_dropped_connection_does_not_end_the_run(cli: Cli) -> None:
    def drop_second(request: ModelRequest) -> ModelResponse:
        if len(cli.asked) == 2:
            raise RemoteDisconnected("closed")
        return reply("Answer")

    cli.behaviour = drop_second
    output = cli.run()
    assert output["run_status"] == "completed" and not output["failures"]
    assert [q["outcome"] for q in output["queries"]] == ["responded", "failed", "responded"]


def test_dead_server_stops_the_run_and_resume_finishes_it(cli: Cli) -> None:
    def die_on_second(request: ModelRequest) -> ModelResponse:
        if len(cli.asked) == 2:
            cli.server_up = False
            raise RemoteDisconnected("closed")
        return reply("First answer")

    cli.behaviour = die_on_second
    with pytest.raises(SystemExit):
        cli.run()
    stopped = cli.saved()
    assert stopped["run_status"] == "failed" and len(stopped["queries"]) == 1
    assert stopped["interrupted_query"]["query_id"] == "json-load"

    cli.asked.clear()
    cli.server_up, cli.behaviour = True, lambda request: reply("Later answer")
    output = cli.run("--resume")
    assert len(cli.asked) == 2
    assert output["run_status"] == "completed" and "interrupted_query" not in output
    assert [q["query_id"] for q in output["queries"]] == output["planned_query_ids"]
    assert output["queries"][0] == stopped["queries"][0]
    assert not output["failures"]
    assert output["earlier_failures"][0]["error_type"] == "ConnectionRefusedError"


def test_resume_refuses_a_different_or_finished_run_without_touching_it(cli: Cli) -> None:
    with pytest.raises(SystemExit, match="does not exist"):
        cli.run("--resume")

    def interrupt(request: ModelRequest) -> ModelResponse:
        raise KeyboardInterrupt

    cli.behaviour = interrupt
    with pytest.raises(SystemExit):
        cli.run()
    before = cli.output.read_bytes()
    assert cli.saved()["run_status"] == "interrupted"
    with pytest.raises(SystemExit, match="answering_configuration differs"):
        cli.run("--resume", "--num-thread", "3")
    assert cli.output.read_bytes() == before

    cli.behaviour = lambda request: reply("Answer")
    cli.run("--resume")
    before = cli.output.read_bytes()
    with pytest.raises(SystemExit, match="already complete"):
        cli.run("--resume")
    assert cli.output.read_bytes() == before


def test_app_setup_defaults_to_the_apps_own_search() -> None:
    assert runner.default_path(None) == "dense"
    assert runner.default_path(ApplicationSettings()) == "reranked"
    assert runner.default_path(ApplicationSettings(reranking_enabled=False)) == "hybrid"
    dense = ApplicationSettings(retrieval_strategy="dense", reranking_enabled=False)
    assert runner.default_path(dense) == "dense"


def test_app_setup_follows_the_apps_environment(
    cli: Cli, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli.path = []
    monkeypatch.setenv("CONTEXT_ENGINE_RETRIEVAL_STRATEGY", "dense")
    monkeypatch.setenv("CONTEXT_ENGINE_RERANKING_ENABLED", "false")
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_MODEL", "other-model")
    configuration = cli.run()["answering_configuration"]
    assert configuration["retrieval_path"] == "dense"
    assert configuration["model"]["name"] == "llama3.2:1b"
    monkeypatch.setenv("CONTEXT_ENGINE_RETRIEVAL_STRATEGY", "typo")
    with pytest.raises(SystemExit):
        cli.run()
    assert "etrieval" in capsys.readouterr().err


def test_timeout_and_threads_are_configurable_and_recorded(cli: Cli) -> None:
    configuration = cli.run()["answering_configuration"]
    assert configuration["setup"] == "app" and configuration["system_prompt"] == APP_SYSTEM_PROMPT
    assert configuration["num_thread"] is None
    assert configuration["timeout_seconds"] == ApplicationSettings().ollama_timeout_seconds
    configuration = cli.run("--timeout-seconds", "600", "--num-thread", "8")[
        "answering_configuration"
    ]
    assert configuration["timeout_seconds"] == 600 and configuration["num_thread"] == 8
    assert cli.gateways[-1]._config.timeout_seconds == 600
    assert cli.gateways[-1].overrides == {"num_thread": 8}


def test_app_setup_rejects_benchmark_only_options(
    cli: Cli, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        cli.run("--budget", "2048")
    assert "--budget" in capsys.readouterr().err
    assert not cli.output.exists()


def test_evidence_replay_ignores_calculator_results(cli: Cli, tmp_path: Path) -> None:
    from benchmarks.replay_answer_evidence import replay
    from benchmarks.technical_dataset import DEFAULT_TECHNICAL_DATASET

    responses = iter([call("calculator", expression="1 + 1")])
    cli.behaviour = lambda request: next(responses, reply("2"))
    assert json.dumps(cli.run()["queries"][0]["tool_results"]).count("calculator")
    assert (
        replay(cli.output, DEFAULT_TECHNICAL_DATASET)["queries"][0]["stages"]["selected"]["recall"]
        == 0
    )


def test_replay_keeps_rows_without_model_requests_and_refreshes_answerability(cli: Cli) -> None:
    from benchmarks.evaluation_artifacts import write_artifact
    from benchmarks.replay_answer_evidence import replay
    from benchmarks.technical_dataset import DEFAULT_TECHNICAL_DATASET

    output = cli.run()
    row = output["queries"][0]
    row.update(interactions=[], outcome="failed", expected_answerable=False)
    write_artifact(cli.output, output)
    replayed = replay(cli.output, DEFAULT_TECHNICAL_DATASET)["queries"][0]
    assert replayed["outcome"] == "failed" and replayed["expected_answerable"]
    row["query"] = "Another question?"
    write_artifact(cli.output, output)
    with pytest.raises(ValueError, match="Changed question"):
        replay(cli.output, DEFAULT_TECHNICAL_DATASET)
