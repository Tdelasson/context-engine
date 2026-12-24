import io
import json
from http.client import HTTPMessage
from urllib.error import HTTPError, URLError

import pytest

from context_engine.models import (
    ModelFinishReason,
    ModelGatewayExecutionError,
    ModelGatewayRequestError,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelRole,
    ModelToolCall,
    ModelToolDefinition,
    ModelToolResult,
    ModelUsage,
    OllamaModelGateway,
    normalize_messages,
    normalize_model_tools,
)
from context_engine.models.tool_serialization import render_tool_output


class _FakeHTTPResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None

    def read(self) -> bytes:
        return self._payload


def test_ollama_gateway_translates_request_and_success_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_request_payload: dict[str, object] = {}
    captured_url: str = ""
    captured_timeout: float = 0.0

    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        nonlocal captured_request_payload, captured_url, captured_timeout
        data = getattr(request, "data")
        full_url = getattr(request, "full_url")
        captured_request_payload = json.loads(data.decode("utf-8"))
        captured_url = full_url
        captured_timeout = timeout
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "message": {"content": "Ollama says hello"},
                    "done_reason": "stop",
                    "prompt_eval_count": 11,
                    "eval_count": 5,
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)

    gateway = OllamaModelGateway(
        base_url="http://localhost:11434/",
        model_name="llama3.2:latest",
        timeout_seconds=12.5,
    )
    request = ModelRequest(
        model_id="runtime-selected-model",
        messages=normalize_messages(
            [
                ModelMessage(role=ModelRole.SYSTEM, content="Be concise."),
                ModelMessage(role=ModelRole.USER, content="Say hello."),
            ]
        ),
        max_output_tokens=64,
        temperature=0.2,
    )

    response = gateway.generate(request)

    assert captured_url == "http://localhost:11434/api/chat"
    assert captured_timeout == 12.5
    assert captured_request_payload == {
        "model": "llama3.2:latest",
        "messages": [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Say hello."},
        ],
        "stream": False,
        "options": {"num_predict": 64, "temperature": 0.2},
    }
    assert response == ModelResponse(
        model_id="runtime-selected-model",
        output_text="Ollama says hello",
        finish_reason=ModelFinishReason.STOP,
        usage=ModelUsage(input_tokens=11, output_tokens=5),
    )


def test_ollama_gateway_uses_request_model_when_default_model_not_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_request_payload: dict[str, object] = {}

    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del timeout
        data = getattr(request, "data")
        captured_request_payload.update(json.loads(data.decode("utf-8")))
        return _FakeHTTPResponse(
            json.dumps({"message": {"content": "partial"}, "done_reason": "length"}).encode("utf-8")
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)

    gateway = OllamaModelGateway(base_url="http://localhost:11434")
    response = gateway.generate(
        ModelRequest(
            model_id="phi4-mini",
            messages=(ModelMessage(role=ModelRole.USER, content="Summarize this."),),
        )
    )

    assert captured_request_payload["model"] == "phi4-mini"
    assert response.finish_reason is ModelFinishReason.LENGTH


def test_ollama_gateway_translates_provider_independent_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_request_payload: dict[str, object] = {}

    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del timeout
        data = getattr(request, "data")
        captured_request_payload.update(json.loads(data.decode("utf-8")))
        return _FakeHTTPResponse(
            json.dumps({"message": {"content": "tool-ready"}, "done_reason": "stop"}).encode(
                "utf-8"
            )
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()
    gateway.generate(
        ModelRequest(
            model_id="llama3.2",
            messages=(ModelMessage(role=ModelRole.USER, content="Use add."),),
            tools=normalize_model_tools(
                [
                    ModelToolDefinition(
                        name="add",
                        description="Add two integers.",
                        input_schema={
                            "type": "object",
                            "properties": {
                                "a": {"type": "integer"},
                                "b": {"type": "integer"},
                            },
                            "required": ["a", "b"],
                            "additionalProperties": False,
                        },
                    )
                ]
            ),
        )
    )

    assert captured_request_payload["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "add",
                "description": "Add two integers.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "a": {"type": "integer"},
                        "b": {"type": "integer"},
                    },
                    "required": ["a", "b"],
                    "additionalProperties": False,
                },
            },
        }
    ]


def test_ollama_gateway_translates_assistant_tool_call_and_tool_result_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_request_payload: dict[str, object] = {}

    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del timeout
        data = getattr(request, "data")
        captured_request_payload.update(json.loads(data.decode("utf-8")))
        return _FakeHTTPResponse(
            json.dumps({"message": {"content": "done"}, "done_reason": "stop"}).encode("utf-8")
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()
    gateway.generate(
        ModelRequest(
            model_id="llama3.2",
            messages=(
                ModelMessage(role=ModelRole.SYSTEM, content="Use tools."),
                ModelMessage(role=ModelRole.USER, content="What is 2+3?"),
                ModelMessage(
                    role=ModelRole.ASSISTANT,
                    tool_call=ModelToolCall.from_mapping(
                        tool_name="add",
                        arguments={"a": 2, "b": 3},
                        tool_call_id="call-1",
                    ),
                ),
                ModelMessage(
                    role=ModelRole.TOOL,
                    tool_result=ModelToolResult.success(
                        tool_name="add",
                        output={"value": 5},
                        tool_call_id="call-1",
                    ),
                ),
            ),
        )
    )

    assert captured_request_payload["messages"] == [
        {"role": "system", "content": "Use tools."},
        {"role": "user", "content": "What is 2+3?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "add", "arguments": {"a": 2, "b": 3}, "id": "call-1"}}
            ],
        },
        {
            "role": "tool",
            "content": json.dumps(
                {
                    "output": {"value": 5},
                    "status": "success",
                    "tool_call_id": "call-1",
                    "tool_name": "add",
                },
                sort_keys=True,
            ),
            "name": "add",
        },
    ]


def test_ollama_gateway_translates_tool_call_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "add",
                                    "arguments": {"b": 3, "a": 2},
                                }
                            }
                        ],
                    },
                    "done_reason": "stop",
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()

    response = gateway.generate(
        ModelRequest(
            model_id="llama3.2",
            messages=(ModelMessage(role=ModelRole.USER, content="What is 2+3?"),),
        )
    )

    assert response.model_id == "llama3.2"
    assert response.output_text == ""
    assert response.finish_reason is ModelFinishReason.STOP
    assert response.tool_call is not None
    assert response.tool_call.tool_name == "add"
    assert response.tool_call.tool_call_id is None
    assert response.tool_call.arguments_as_mapping() == {"a": 2, "b": 3}


def test_ollama_gateway_keeps_every_tool_call_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = [{"function": {"name": n, "arguments": {"a": i}}} for i, n in enumerate("xyz")]
    payload = {"message": {"content": "", "tool_calls": calls}, "done_reason": "stop"}
    monkeypatch.setattr(OllamaModelGateway, "_execute_chat_request", lambda self, sent: payload)
    request = ModelRequest("m", messages=(ModelMessage(role=ModelRole.USER, content="q"),))

    response = OllamaModelGateway().generate(request)

    assert response.tool_call is not None
    names = [call.tool_name for call in (response.tool_call, *response.further_tool_calls)]
    assert names == ["x", "y", "z"]


def test_ollama_gateway_rejects_empty_message_requests() -> None:
    gateway = OllamaModelGateway()
    request = ModelRequest(model_id="llama3.2", messages=())

    with pytest.raises(ModelGatewayRequestError, match="at least one message"):
        gateway.generate(request)


def test_ollama_gateway_wraps_http_errors_with_gateway_execution_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del request, timeout
        raise HTTPError(
            url="http://localhost:11434/api/chat",
            code=503,
            msg="Service Unavailable",
            hdrs=HTTPMessage(),
            fp=io.BytesIO(b'{"error":"service unavailable"}'),
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()

    with pytest.raises(ModelGatewayExecutionError, match="HTTP status 503"):
        gateway.generate(
            ModelRequest(
                model_id="llama3.2",
                messages=(ModelMessage(role=ModelRole.USER, content="hello"),),
            )
        )


@pytest.mark.parametrize(
    "provider_exception",
    [URLError("connection refused"), TimeoutError("timed out")],
)
def test_ollama_gateway_wraps_connection_and_timeout_failures(
    monkeypatch: pytest.MonkeyPatch,
    provider_exception: Exception,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del request, timeout
        raise provider_exception

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()

    with pytest.raises(ModelGatewayExecutionError, match="connection or timeout"):
        gateway.generate(
            ModelRequest(
                model_id="llama3.2",
                messages=(ModelMessage(role=ModelRole.USER, content="hello"),),
            )
        )


@pytest.mark.parametrize(
    ("response_payload", "expected_error_message"),
    [
        (b"not-json", "not valid JSON"),
        (json.dumps({"message": "bad-shape"}).encode("utf-8"), "message object"),
        (json.dumps({"message": {"content": 123}}).encode("utf-8"), "must be a string"),
        (
            json.dumps({"message": {"content": "ok"}, "prompt_eval_count": "invalid"}).encode(
                "utf-8"
            ),
            "prompt_eval_count",
        ),
        (
            json.dumps({"message": {"content": "", "tool_calls": {}}}).encode("utf-8"),
            "tool_calls must be a list",
        ),
        (
            json.dumps({"message": {"content": "", "tool_calls": []}}).encode("utf-8"),
            "must contain a tool call",
        ),
        (
            json.dumps(
                {
                    "message": {
                        "content": "",
                        "tool_calls": [{"function": {"name": "", "arguments": {}}}],
                    }
                }
            ).encode("utf-8"),
            "function name must be a non-empty string",
        ),
        (
            json.dumps(
                {
                    "message": {
                        "content": "",
                        "tool_calls": [{"function": {"name": "add", "arguments": "["}}],
                    }
                }
            ).encode("utf-8"),
            "arguments string must be valid JSON object",
        ),
        (
            json.dumps(
                {
                    "message": {
                        "content": "",
                        "tool_calls": [{"function": {"name": "add", "arguments": {}, "id": 123}}],
                    }
                }
            ).encode("utf-8"),
            "tool call id must be a string",
        ),
    ],
)
def test_ollama_gateway_rejects_malformed_provider_responses(
    monkeypatch: pytest.MonkeyPatch,
    response_payload: bytes,
    expected_error_message: str,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(response_payload)

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()

    with pytest.raises(ModelGatewayExecutionError, match=expected_error_message):
        gateway.generate(
            ModelRequest(
                model_id="llama3.2",
                messages=(ModelMessage(role=ModelRole.USER, content="hello"),),
            )
        )


def test_ollama_gateway_maps_unknown_done_reason_to_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            json.dumps({"message": {"content": "cannot continue"}, "done_reason": "load"}).encode(
                "utf-8"
            )
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()

    response = gateway.generate(
        ModelRequest(
            model_id="llama3.2",
            messages=(ModelMessage(role=ModelRole.USER, content="hello"),),
        )
    )

    assert response.finish_reason is ModelFinishReason.OTHER


def test_ollama_gateway_rejects_tool_output_that_the_shared_renderer_cannot_render(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        raise AssertionError("an unrenderable tool output must not be sent")

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    gateway = OllamaModelGateway()

    with pytest.raises(ModelGatewayRequestError, match="tool output"):
        gateway.generate(
            ModelRequest(
                model_id="llama3.2",
                messages=(
                    ModelMessage(role=ModelRole.USER, content="Measure it."),
                    ModelMessage(
                        role=ModelRole.TOOL,
                        tool_result=ModelToolResult.success(
                            tool_name="measure",
                            output={"value": float("nan")},
                            tool_call_id="call-1",
                        ),
                    ),
                ),
            )
        )


def test_ollama_gateway_sends_tool_output_as_the_exact_bytes_evidence_selection_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[dict[str, object]] = []

    def fake_urlopen(request: object, timeout: float) -> _FakeHTTPResponse:
        del timeout
        sent_messages.extend(json.loads(getattr(request, "data").decode("utf-8"))["messages"])
        return _FakeHTTPResponse(
            json.dumps({"message": {"content": "done"}, "done_reason": "stop"}).encode("utf-8")
        )

    monkeypatch.setattr("context_engine.models.ollama.urlopen", fake_urlopen)
    output = {"results": [{"content": "Café ünïcode", "score": 0.5}], "query": "q"}
    OllamaModelGateway().generate(
        ModelRequest(
            model_id="llama3.2",
            messages=(
                ModelMessage(role=ModelRole.USER, content="Search."),
                ModelMessage(
                    role=ModelRole.TOOL,
                    tool_result=ModelToolResult.success(
                        tool_name="search_documents", output=output, tool_call_id="call-1"
                    ),
                ),
            ),
        )
    )

    content = sent_messages[-1]["content"]
    assert isinstance(content, str)
    assert content.startswith('{"output": ' + render_tool_output(output) + ', "status": ')
