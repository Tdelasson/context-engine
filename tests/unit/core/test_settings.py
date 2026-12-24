import pytest

from context_engine.core.settings import ApplicationConfigurationError, ApplicationSettings


@pytest.mark.parametrize("value", [0.0, -1.0, float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("field", ["ollama_timeout_seconds", "qdrant_timeout_seconds"])
def test_timeouts_must_be_positive_and_finite(field: str, value: float) -> None:
    with pytest.raises(ApplicationConfigurationError, match=field):
        ApplicationSettings(**{field: value})  # type: ignore[arg-type]


def test_environment_overrides_model_and_upload_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_MODEL", "local-model")
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_MAX_UPLOADS", "2")
    monkeypatch.setenv("CONTEXT_ENGINE_EMBEDDING_MODEL", "local-embedding")
    monkeypatch.delenv("CONTEXT_ENGINE_EMBEDDING_MODEL_REFERENCE", raising=False)

    settings = ApplicationSettings.from_environment()

    assert settings.model_id == "local-model"
    assert settings.max_uploads == 2
    assert settings.embedding_model_reference == "local-embedding"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("CONTEXT_ENGINE_WORKBENCH_MAX_UPLOADS", "many"),
        ("CONTEXT_ENGINE_OLLAMA_TIMEOUT_SECONDS", "later"),
        ("CONTEXT_ENGINE_WORKBENCH_MODEL", " "),
    ],
)
def test_invalid_environment_is_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings.from_environment()


def test_pdf_limits_are_explicit_environment_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_MAX_PDF_BYTES", "5000")
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_MAX_PDF_PAGES", "7")
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_MAX_PDF_TEXT_CHARACTERS", "3000")
    settings = ApplicationSettings.from_environment()
    assert settings.max_pdf_upload_bytes == 5000
    assert settings.max_pdf_pages == 7
    assert settings.max_pdf_text_characters == 3000


@pytest.mark.parametrize(
    "field", ["max_pdf_upload_bytes", "max_pdf_pages", "max_pdf_text_characters"]
)
def test_invalid_pdf_limits_rejected(field: str) -> None:
    with pytest.raises(ApplicationConfigurationError, match=field):
        if field == "max_pdf_upload_bytes":
            ApplicationSettings(max_pdf_upload_bytes=0)
        elif field == "max_pdf_pages":
            ApplicationSettings(max_pdf_pages=0)
        else:
            ApplicationSettings(max_pdf_text_characters=0)


@pytest.mark.parametrize(
    ("limit", "overlap"), [(128, -1), (128, 128), (0, 0), (True, 0), (128, True)]
)
def test_invalid_chunk_settings_are_rejected(limit: int, overlap: int) -> None:
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings(chunk_max_input_tokens=limit, chunk_overlap_tokens=overlap)


def test_chunk_environment_settings_are_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_CHUNK_TOKENS", "96")
    monkeypatch.setenv("CONTEXT_ENGINE_WORKBENCH_CHUNK_OVERLAP_TOKENS", "0")
    settings = ApplicationSettings.from_environment()
    assert settings.chunk_max_input_tokens == 96 and settings.chunk_overlap_tokens == 0


def test_hybrid_with_reranking_is_the_default_and_dense_stays_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in ("CONTEXT_ENGINE_RETRIEVAL_STRATEGY", "CONTEXT_ENGINE_RERANKING_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    settings = ApplicationSettings.from_environment()
    assert (settings.retrieval_strategy, settings.reranking_enabled) == ("hybrid", True)
    monkeypatch.setenv("CONTEXT_ENGINE_RETRIEVAL_STRATEGY", "dense")
    monkeypatch.setenv("CONTEXT_ENGINE_RERANKING_ENABLED", "false")
    settings = ApplicationSettings.from_environment()
    assert (settings.retrieval_strategy, settings.reranking_enabled) == ("dense", False)


def test_lexical_strategy_is_application_controlled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTEXT_ENGINE_RETRIEVAL_STRATEGY", "lexical")
    monkeypatch.setenv("CONTEXT_ENGINE_LEXICAL_COLLECTION", "lexical-test")
    settings = ApplicationSettings.from_environment()
    assert settings.retrieval_strategy == "lexical"
    assert settings.lexical_collection_name == "lexical-test"
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings(retrieval_strategy="unsupported")


def test_hybrid_budgets_are_environment_owned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTEXT_ENGINE_RETRIEVAL_STRATEGY", "hybrid")
    monkeypatch.setenv("CONTEXT_ENGINE_HYBRID_DENSE_CANDIDATES", "12")
    monkeypatch.setenv("CONTEXT_ENGINE_HYBRID_LEXICAL_CANDIDATES", "18")
    monkeypatch.setenv("CONTEXT_ENGINE_HYBRID_FINAL_RESULTS", "10")
    monkeypatch.setenv("CONTEXT_ENGINE_RERANKING_CANDIDATES", "10")
    settings = ApplicationSettings.from_environment()
    assert (
        settings.hybrid_dense_candidates,
        settings.hybrid_lexical_candidates,
        settings.hybrid_final_results,
    ) == (12, 18, 10)
    monkeypatch.setenv("CONTEXT_ENGINE_HYBRID_SMOOTHING", "-1")
    with pytest.raises(ApplicationConfigurationError):
        ApplicationSettings.from_environment()
