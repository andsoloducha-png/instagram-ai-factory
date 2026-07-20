"""Tests for OpenAI research generation without network calls."""

import json
import sys
from types import SimpleNamespace

import pytest
from openai import OpenAIError

from instagram_ai_factory.openai_generator import OPENAI_MODEL
from instagram_ai_factory.openai_research_generator import (
    RESEARCH_MAX_OUTPUT_TOKENS,
    RESEARCH_PROMPT_VERSION,
    RESEARCH_RESPONSE_FORMAT,
    RESEARCH_SYSTEM_PROMPT,
    OpenAIResearchGenerationError,
    build_research_model_input,
    generate_openai_research,
    request_openai_research,
)
from instagram_ai_factory.research_validation import validate_research_input


def valid_openai_research(signal_id: str) -> str:
    """Return five valid raw candidates as structured JSON text."""
    ideas = []
    angles = (
        "educational",
        "problem_solution",
        "storytelling",
        "comparison",
        "myth_busting",
    )
    for index, angle in enumerate(angles):
        ideas.append(
            {
                "title": f"Idea {index}",
                "concept": f"Concept {index}",
                "hook": f"Hook {index}",
                "content_angle": angle,
                "supporting_signal_ids": [signal_id],
                "scores": {
                    "trend_fit": 80 + index,
                    "product_fit": 85,
                    "hook_strength": 82,
                    "production_ease": 88,
                    "platform_fit_instagram": 84,
                    "platform_fit_tiktok": 81,
                    "compliance_safety": 95,
                },
                "rationale": (
                    "Obserwacja z danych: ręcznie dostarczony sygnał. "
                    "Wniosek modelu: interpretacja pasuje do produktu."
                ),
            }
        )
    return json.dumps({"ideas": ideas}, ensure_ascii=False)


def test_openai_mock_generates_exactly_five_ranked_ideas(
    research_data: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mocked response should map to the complete research contract."""
    research_input = validate_research_input(research_data)
    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_research_generator.request_openai_research",
        lambda model_input: valid_openai_research(
            research_input.trend_signals[0].signal_id
        ),
    )

    result = generate_openai_research(research_input)

    assert len(result.ideas) == 5
    assert sum(idea.recommended for idea in result.ideas) == 1
    assert result.generation_method == "openai"
    assert result.prompt_version == "1.0"
    assert RESEARCH_PROMPT_VERSION == "1.0"


def test_openai_research_requires_api_key(
    research_data: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing key should fail before an SDK request is attempted."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(OpenAIResearchGenerationError, match="not set"):
        generate_openai_research(validate_research_input(research_data))


def test_research_prompt_prohibits_invented_evidence_and_unsafe_claims() -> None:
    """The research prompt should encode evidence and compliance boundaries."""
    assert "Nie wymyślaj" in RESEARCH_SYSTEM_PROMPT
    assert "dowodów" in RESEARCH_SYSTEM_PROMPT
    assert "Obserwacja z danych:" in RESEARCH_SYSTEM_PROMPT
    assert "Wniosek modelu:" in RESEARCH_SYSTEM_PROMPT
    assert "Nie licz total_score" in RESEARCH_SYSTEM_PROMPT
    assert "compliance_safety" in RESEARCH_SYSTEM_PROMPT


def test_research_prompt_prevents_unsupported_first_person_claims() -> None:
    """Prompt should forbid unconfirmed first-person experiences and results."""
    normalized_prompt = " ".join(RESEARCH_SYSTEM_PROMPT.split())
    required_fragments = (
        "Nie pisz w pierwszej osobie",
        "doświadczeniu autora",
        "użyciu produktu",
        "osiągniętych rezultatach",
        "jeśli dane wejściowe nie potwierdzają ich jawnie",
        "ja używam",
        "u mnie zadziałało",
        "mój dzień",
        "przetestowałem",
        "neutralne pytania, scenki i narracja hipotetyczna",
    )

    for fragment in required_fragments:
        assert fragment in normalized_prompt


def test_openai_research_request_uses_public_structured_outputs(
    research_data: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mocked SDK call should receive model, schema, input and token limit."""
    research_input = validate_research_input(research_data)
    captured: dict[str, object] = {}

    class FakeResponses:
        def create(self, **parameters: object) -> SimpleNamespace:
            captured.update(parameters)
            return SimpleNamespace(
                output_text=valid_openai_research(
                    research_input.trend_signals[0].signal_id
                )
            )

    class FakeOpenAI:
        def __init__(self) -> None:
            self.responses = FakeResponses()

    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(OpenAI=FakeOpenAI, OpenAIError=OpenAIError),
    )
    model_input = build_research_model_input(research_input)

    response = request_openai_research(model_input)

    assert response == valid_openai_research(research_input.trend_signals[0].signal_id)
    assert captured["model"] == OPENAI_MODEL
    assert captured["input"] == model_input
    assert captured["text"] == {"format": RESEARCH_RESPONSE_FORMAT}
    assert captured["max_output_tokens"] == RESEARCH_MAX_OUTPUT_TOKENS
    schema_text = json.dumps(RESEARCH_RESPONSE_FORMAT)
    assert '"additionalProperties": false' in schema_text
    assert "total_score" not in schema_text
    assert "recommended" not in schema_text


def test_openai_research_converts_only_official_sdk_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Official failures are safe while programming errors remain visible."""
    class ApiFailureResponses:
        def create(self, **parameters: object) -> None:
            raise OpenAIError("provider details")

    class ApiFailureClient:
        def __init__(self) -> None:
            self.responses = ApiFailureResponses()

    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(OpenAI=ApiFailureClient, OpenAIError=OpenAIError),
    )
    with pytest.raises(OpenAIResearchGenerationError, match="request failed") as error:
        request_openai_research([])
    assert "provider details" not in str(error.value)

    class ProgrammingFailureResponses:
        def create(self, **parameters: object) -> None:
            raise RuntimeError("programming defect")

    class ProgrammingFailureClient:
        def __init__(self) -> None:
            self.responses = ProgrammingFailureResponses()

    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(OpenAI=ProgrammingFailureClient, OpenAIError=OpenAIError),
    )
    with pytest.raises(RuntimeError, match="programming defect"):
        request_openai_research([])
