"""Replies with several tool calls, and replies the runtime cannot use."""

from collections.abc import Sequence

from context_engine.agent import AgentRuntime, AgentRuntimeExecutionOutcome
from context_engine.agent.decision import (
    CUT_OFF_FEEDBACK,
    TEXT_TOOL_CALL_FEEDBACK,
    interpret_model_response,
)
from context_engine.agent.runtime import MAX_TOOL_CALLS_PER_REPLY
from context_engine.models import (
    ModelFinishReason,
    ModelRequest,
    ModelResponse,
    ModelRole,
    ModelToolCall,
)
from context_engine.tools import ToolNamePolicy, ToolPolicyDecision, ToolRegistry, ToolRuntime
from context_engine.tools.calculator.tool import Calculator


class _Gateway:
    def __init__(self, *responses: ModelResponse) -> None:
        self.responses = list(responses)
        self.requests: list[ModelRequest] = []

    def generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return self.responses.pop(0)


def _calls(expressions: Sequence[str]) -> ModelResponse:
    first, *further = [
        ModelToolCall.from_mapping("calculator", {"expression": e}) for e in expressions
    ]
    return ModelResponse(
        "m", "", ModelFinishReason.STOP, tool_call=first, further_tool_calls=tuple(further)
    )


def _run(
    gateway: _Gateway, policy: ToolNamePolicy | None = None
) -> tuple[AgentRuntime, AgentRuntimeExecutionOutcome, str | None]:
    registry = ToolRegistry()
    registry.register(Calculator())
    runtime = AgentRuntime(model_gateway=gateway, tool_runtime=ToolRuntime(registry, policy=policy))
    result = runtime.run(model_id="m", user_prompt="q", max_model_iterations=2)
    return runtime, result.outcome, result.error_message


def test_calls_run_in_order_and_one_error_does_not_stop_the_rest() -> None:
    gateway = _Gateway(
        _calls(["1 + 1", "statistics.mean", "2 * 3"]),
        ModelResponse("m", "done", ModelFinishReason.STOP),
    )
    runtime, outcome, _ = _run(gateway)
    assert outcome is AgentRuntimeExecutionOutcome.RESPONDED
    assert [r.status.value for r in runtime.tool_results] == ["success", "error", "success"]
    history = gateway.requests[1].messages
    assert [m.role for m in history] == [ModelRole.USER, *[ModelRole.ASSISTANT, ModelRole.TOOL] * 3]
    ids = [m.tool_call.tool_call_id for m in history if m.tool_call]
    assert ids == ["call-1", "call-2", "call-3"]
    assert ids == [m.tool_result.tool_call_id for m in history if m.tool_result]


def test_every_call_passes_the_policy() -> None:
    gateway = _Gateway(
        _calls(["1 + 1", "2 + 2"]), ModelResponse("m", "denied", ModelFinishReason.STOP)
    )
    policy = ToolNamePolicy.from_mapping({"calculator": ToolPolicyDecision.DENY})
    runtime, _, _ = _run(gateway, policy)
    traces = runtime.tool_execution_traces
    assert [t.policy_decision for t in traces] == [ToolPolicyDecision.DENY] * 2


def test_too_many_calls_run_none_of_them() -> None:
    runtime, outcome, error = _run(_Gateway(_calls(["1 + 1"] * (MAX_TOOL_CALLS_PER_REPLY + 1))))
    assert outcome is AgentRuntimeExecutionOutcome.FAILED
    assert error is not None and "at most 4" in error
    assert runtime.tool_results == ()


def test_a_reply_that_cannot_be_used_is_asked_again_with_the_reason() -> None:
    printed = '{"type":"function","name":"statistics.mean","parameters":{"a": [1, k": 2}}'
    nested = (
        '{"type":"function","function":{"name": "search_documents", "parameters": {"query": "x"}}'
    )
    copied = '{"type":"function","function":{"name":"search_documents","description":"Search."}}'
    for unusable, reason, feedback in (
        (printed, ModelFinishReason.STOP, TEXT_TOOL_CALL_FEEDBACK),
        (nested, ModelFinishReason.STOP, TEXT_TOOL_CALL_FEEDBACK),
        (copied, ModelFinishReason.STOP, TEXT_TOOL_CALL_FEEDBACK),
        ("A long answer that sto", ModelFinishReason.LENGTH, CUT_OFF_FEEDBACK),
    ):
        gateway = _Gateway(
            ModelResponse("m", unusable, reason), ModelResponse("m", "ok", ModelFinishReason.STOP)
        )
        runtime, outcome, _ = _run(gateway)
        assert outcome is AgentRuntimeExecutionOutcome.RESPONDED
        assert runtime.tool_results == ()
        assert [m.content for m in gateway.requests[1].messages] == ["q", feedback]


def test_ordinary_json_answers_are_kept() -> None:
    for answer in (
        '{"name": "Ada", "description": "An engineer."}',
        'Use {"name": "x", "parameters": {}} here.',
    ):
        response = ModelResponse("m", answer, ModelFinishReason.STOP)
        assert interpret_model_response(response).proposed_response == answer
