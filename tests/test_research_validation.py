"""Tests for strict trend research validation."""

from copy import deepcopy

import pytest

from instagram_ai_factory.research_validation import (
    ResearchValidationError,
    validate_research_candidates,
    validate_research_input,
)


def candidate_data(signal_id: str) -> dict[str, object]:
    """Return one valid raw research candidate."""
    return {
        "title": "A useful idea",
        "concept": "Explain one observed behavior.",
        "hook": "What changes when the list gets shorter?",
        "content_angle": "educational",
        "supporting_signal_ids": [signal_id],
        "scores": {
            "trend_fit": 80,
            "product_fit": 85,
            "hook_strength": 75,
            "production_ease": 90,
            "platform_fit_instagram": 82,
            "platform_fit_tiktok": 78,
            "compliance_safety": 95,
        },
        "rationale": (
            "Obserwacja z danych: testowa obserwacja. "
            "Wniosek modelu: pomysł pasuje do briefu."
        ),
    }


def five_candidates(signal_id: str) -> dict[str, object]:
    """Return a complete response with five distinct candidates."""
    ideas = []
    for index in range(5):
        idea = candidate_data(signal_id)
        idea["title"] = f"Idea {index}"
        ideas.append(idea)
    return {"ideas": ideas}


def test_research_input_requires_signals(research_data: dict[str, object]) -> None:
    """An empty signal list should be rejected."""
    research_data["trend_signals"] = []

    with pytest.raises(ResearchValidationError, match="non-empty list"):
        validate_research_input(research_data)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [("platforms", []), ("platforms", ["youtube"]), ("niche", 42)],
)
def test_research_input_rejects_invalid_types_and_platforms(
    research_data: dict[str, object], field_name: str, value: object
) -> None:
    """Input types and the platform enum should be enforced locally."""
    research_data[field_name] = value

    with pytest.raises(ResearchValidationError):
        validate_research_input(research_data)


def test_research_input_rejects_additional_fields(
    research_data: dict[str, object],
) -> None:
    """Unknown input fields should fail the strict contract."""
    research_data["debug"] = True

    with pytest.raises(ResearchValidationError, match="unexpected fields"):
        validate_research_input(research_data)


def test_candidate_rejects_unknown_signal_id(
    research_data: dict[str, object],
) -> None:
    """Every candidate must refer to an analyzed signal."""
    research_input = validate_research_input(research_data)
    response = five_candidates("signal-unknown")

    with pytest.raises(ResearchValidationError, match="unknown signal IDs"):
        validate_research_candidates(
            response,
            signal_ids={signal.signal_id for signal in research_input.trend_signals},
        )


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda idea: idea.__setitem__("debug", True), "unexpected fields"),
        (lambda idea: idea.__setitem__("title", 42), "non-empty string"),
        (
            lambda idea: idea["scores"].__setitem__("trend_fit", 101),
            "integer from 0 to 100",
        ),
        (
            lambda idea: idea.__setitem__("content_angle", "viral_magic"),
            "not supported",
        ),
        (
            lambda idea: idea["scores"].__setitem__("total_score", 99),
            "unexpected fields",
        ),
    ],
)
def test_candidate_contract_rejects_invalid_model_fields(
    research_data: dict[str, object],
    mutation: object,
    message: str,
) -> None:
    """Model candidates should reject extras, bad types, ranges and enums."""
    research_input = validate_research_input(research_data)
    signal_id = research_input.trend_signals[0].signal_id
    response = five_candidates(signal_id)
    idea = response["ideas"][0]
    mutation(idea)

    with pytest.raises(ResearchValidationError, match=message):
        validate_research_candidates(response, signal_ids={signal_id})


def test_validation_does_not_mutate_input(research_data: dict[str, object]) -> None:
    """Validation should preserve the caller's decoded JSON object."""
    original = deepcopy(research_data)

    validate_research_input(research_data)

    assert research_data == original
