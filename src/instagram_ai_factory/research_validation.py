"""Strict local validation for trend research inputs and model output."""

import hashlib
import json
from pathlib import Path
from typing import cast

from instagram_ai_factory.models import (
    ContentAngle,
    Platform,
    ResearchIdeaCandidate,
    ResearchRawScores,
    ResearchResult,
    TrendResearchInput,
    TrendSignal,
    TrendSource,
)

PLATFORMS = frozenset({"instagram", "tiktok"})
TREND_SOURCES = frozenset({"instagram", "tiktok", "google_trends", "manual"})
CONTENT_ANGLES = frozenset(
    {
        "educational",
        "problem_solution",
        "storytelling",
        "comparison",
        "myth_busting",
    }
)
INPUT_REQUIRED_FIELDS = frozenset(
    {
        "niche",
        "audience",
        "audience_problem",
        "product_name",
        "product_description",
        "platforms",
        "trend_signals",
    }
)
INPUT_ALLOWED_FIELDS = INPUT_REQUIRED_FIELDS | {"market"}
SIGNAL_FIELDS = frozenset(
    {
        "source",
        "topic",
        "description",
        "freshness_score",
        "momentum_score",
        "evidence",
    }
)
CANDIDATE_FIELDS = frozenset(
    {
        "title",
        "concept",
        "hook",
        "content_angle",
        "supporting_signal_ids",
        "scores",
        "rationale",
    }
)
RAW_SCORE_FIELDS = frozenset(
    {
        "trend_fit",
        "product_fit",
        "hook_strength",
        "production_ease",
        "platform_fit_instagram",
        "platform_fit_tiktok",
        "compliance_safety",
    }
)


class ResearchValidationError(ValueError):
    """Raised when research data does not satisfy its public contract."""


def _require_exact_fields(
    data: dict[object, object],
    expected: frozenset[str],
    *,
    context: str,
) -> None:
    provided = set(data)
    missing = sorted(expected - provided)
    unexpected = sorted(str(field) for field in provided - expected)
    if missing:
        raise ResearchValidationError(
            f"{context} is missing required fields: {', '.join(missing)}."
        )
    if unexpected:
        raise ResearchValidationError(
            f"{context} contains unexpected fields: {', '.join(unexpected)}."
        )


def _require_non_empty_string(value: object, *, context: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ResearchValidationError(f"{context} must be a non-empty string.")
    return value.strip()


def _require_score(value: object, *, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise ResearchValidationError(f"{context} must be an integer from 0 to 100.")
    return value


def _create_signal_id(signal_data: dict[str, object]) -> str:
    canonical = json.dumps(
        signal_data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"signal-{digest}"


def _validate_signal(data: object, *, index: int) -> TrendSignal:
    context = f"trend_signals[{index}]"
    if not isinstance(data, dict):
        raise ResearchValidationError(f"{context} must be a JSON object.")
    _require_exact_fields(data, SIGNAL_FIELDS, context=context)

    source = _require_non_empty_string(data["source"], context=f"{context}.source")
    if source not in TREND_SOURCES:
        raise ResearchValidationError(
            f"{context}.source must be one of: {', '.join(sorted(TREND_SOURCES))}."
        )

    normalized: dict[str, object] = {
        "source": source,
        "topic": _require_non_empty_string(
            data["topic"], context=f"{context}.topic"
        ),
        "description": _require_non_empty_string(
            data["description"], context=f"{context}.description"
        ),
        "freshness_score": _require_score(
            data["freshness_score"], context=f"{context}.freshness_score"
        ),
        "momentum_score": _require_score(
            data["momentum_score"], context=f"{context}.momentum_score"
        ),
        "evidence": _require_non_empty_string(
            data["evidence"], context=f"{context}.evidence"
        ),
    }
    return TrendSignal(
        signal_id=_create_signal_id(normalized),
        source=cast(TrendSource, source),
        topic=cast(str, normalized["topic"]),
        description=cast(str, normalized["description"]),
        freshness_score=cast(int, normalized["freshness_score"]),
        momentum_score=cast(int, normalized["momentum_score"]),
        evidence=cast(str, normalized["evidence"]),
    )


def validate_research_input(data: object) -> TrendResearchInput:
    """Validate decoded JSON and return a normalized research input."""
    if not isinstance(data, dict):
        raise ResearchValidationError("Research input must be a JSON object.")

    provided_fields = set(data)
    missing = sorted(INPUT_REQUIRED_FIELDS - provided_fields)
    unexpected = sorted(str(field) for field in provided_fields - INPUT_ALLOWED_FIELDS)
    if missing:
        raise ResearchValidationError(
            f"Research input is missing required fields: {', '.join(missing)}."
        )
    if unexpected:
        raise ResearchValidationError(
            f"Research input contains unexpected fields: {', '.join(unexpected)}."
        )

    text_values = {
        name: _require_non_empty_string(data[name], context=f"Field '{name}'")
        for name in (
            "niche",
            "audience",
            "audience_problem",
            "product_name",
            "product_description",
        )
    }
    market = _require_non_empty_string(data.get("market", "PL"), context="market")

    raw_platforms = data["platforms"]
    if not isinstance(raw_platforms, list) or not raw_platforms:
        raise ResearchValidationError("platforms must be a non-empty list.")
    if any(
        not isinstance(platform, str) or platform not in PLATFORMS
        for platform in raw_platforms
    ):
        raise ResearchValidationError(
            "platforms may contain only 'instagram' and 'tiktok'."
        )
    if len(set(raw_platforms)) != len(raw_platforms):
        raise ResearchValidationError("platforms must not contain duplicates.")

    raw_signals = data["trend_signals"]
    if not isinstance(raw_signals, list) or not raw_signals:
        raise ResearchValidationError("trend_signals must be a non-empty list.")
    signals = tuple(
        _validate_signal(signal, index=index)
        for index, signal in enumerate(raw_signals)
    )
    if len({signal.signal_id for signal in signals}) != len(signals):
        raise ResearchValidationError("trend_signals must not contain duplicates.")

    return TrendResearchInput(
        **text_values,
        market=market,
        platforms=cast(tuple[Platform, ...], tuple(raw_platforms)),
        trend_signals=signals,
    )


def load_research_input(path: Path) -> TrendResearchInput:
    """Load a UTF-8 research JSON file and validate its content."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        message = "Research input file must contain valid UTF-8 JSON."
        raise ResearchValidationError(message) from error
    return validate_research_input(data)


def validate_research_candidates(
    data: object,
    *,
    signal_ids: set[str],
) -> tuple[ResearchIdeaCandidate, ...]:
    """Validate exactly five raw idea candidates from a structured response."""
    if not isinstance(data, dict):
        raise ResearchValidationError("Research response must be a JSON object.")
    _require_exact_fields(data, frozenset({"ideas"}), context="Research response")
    raw_ideas = data["ideas"]
    if not isinstance(raw_ideas, list) or len(raw_ideas) != 5:
        raise ResearchValidationError("Research response must contain exactly 5 ideas.")

    candidates: list[ResearchIdeaCandidate] = []
    for index, raw_idea in enumerate(raw_ideas):
        context = f"ideas[{index}]"
        if not isinstance(raw_idea, dict):
            raise ResearchValidationError(f"{context} must be a JSON object.")
        _require_exact_fields(raw_idea, CANDIDATE_FIELDS, context=context)

        angle = _require_non_empty_string(
            raw_idea["content_angle"], context=f"{context}.content_angle"
        )
        if angle not in CONTENT_ANGLES:
            raise ResearchValidationError(
                f"{context}.content_angle is not supported."
            )

        supporting_ids = raw_idea["supporting_signal_ids"]
        if not isinstance(supporting_ids, list) or not supporting_ids:
            raise ResearchValidationError(
                f"{context}.supporting_signal_ids must be a non-empty list."
            )
        if any(not isinstance(signal_id, str) for signal_id in supporting_ids):
            raise ResearchValidationError(
                f"{context}.supporting_signal_ids must contain strings."
            )
        unknown_ids = sorted(set(supporting_ids) - signal_ids)
        if unknown_ids:
            raise ResearchValidationError(
                f"{context} refers to unknown signal IDs: {', '.join(unknown_ids)}."
            )
        if len(set(supporting_ids)) != len(supporting_ids):
            raise ResearchValidationError(
                f"{context}.supporting_signal_ids must not contain duplicates."
            )

        raw_scores = raw_idea["scores"]
        if not isinstance(raw_scores, dict):
            raise ResearchValidationError(f"{context}.scores must be a JSON object.")
        _require_exact_fields(raw_scores, RAW_SCORE_FIELDS, context=f"{context}.scores")
        scores = ResearchRawScores(
            **{
                name: _require_score(
                    raw_scores[name], context=f"{context}.scores.{name}"
                )
                for name in RAW_SCORE_FIELDS
            }
        )

        rationale = _require_non_empty_string(
            raw_idea["rationale"], context=f"{context}.rationale"
        )
        separates_observation = "Obserwacja z danych:" in rationale
        separates_inference = "Wniosek modelu:" in rationale
        if not separates_observation or not separates_inference:
            raise ResearchValidationError(
                f"{context}.rationale must separate 'Obserwacja z danych:' "
                "from 'Wniosek modelu:'."
            )

        candidates.append(
            ResearchIdeaCandidate(
                title=_require_non_empty_string(
                    raw_idea["title"], context=f"{context}.title"
                ),
                concept=_require_non_empty_string(
                    raw_idea["concept"], context=f"{context}.concept"
                ),
                hook=_require_non_empty_string(
                    raw_idea["hook"], context=f"{context}.hook"
                ),
                content_angle=cast(ContentAngle, angle),
                supporting_signal_ids=tuple(supporting_ids),
                scores=scores,
                rationale=rationale,
            )
        )
    return tuple(candidates)


def validate_research_result(result: ResearchResult) -> None:
    """Verify the final application-owned ranking and output contract."""
    from instagram_ai_factory.research_scoring import (
        calculate_total_score,
        select_recommended_idea,
    )

    if not result.platforms or not set(result.platforms) <= PLATFORMS:
        raise ResearchValidationError("Research result platforms are invalid.")
    if not result.analyzed_signals:
        raise ResearchValidationError("Research result must contain analyzed signals.")
    if len({signal.signal_id for signal in result.analyzed_signals}) != len(
        result.analyzed_signals
    ):
        raise ResearchValidationError("Analyzed signal IDs must be unique.")
    if result.generation_method not in {"deterministic_template", "openai"}:
        raise ResearchValidationError("Research generation_method is invalid.")
    if len(result.ideas) != 5:
        raise ResearchValidationError("Research result must contain exactly 5 ideas.")
    if len({idea.idea_id for idea in result.ideas}) != len(result.ideas):
        raise ResearchValidationError("Research idea IDs must be unique.")

    known_signal_ids = {signal.signal_id for signal in result.analyzed_signals}
    recommended = [idea for idea in result.ideas if idea.recommended]
    if len(recommended) != 1:
        raise ResearchValidationError(
            "Research result must contain exactly one recommended idea."
        )
    if recommended[0].idea_id != result.recommended_idea_id:
        raise ResearchValidationError(
            "recommended_idea_id must identify the recommended idea."
        )

    for idea in result.ideas:
        for field_name in ("idea_id", "title", "concept", "hook", "rationale"):
            _require_non_empty_string(
                getattr(idea, field_name), context=f"Research idea {field_name}"
            )
        if idea.content_angle not in CONTENT_ANGLES:
            raise ResearchValidationError("Research idea content_angle is invalid.")
        if not idea.supporting_signal_ids:
            raise ResearchValidationError("Each idea must reference a trend signal.")
        if not set(idea.supporting_signal_ids) <= known_signal_ids:
            raise ResearchValidationError("An idea refers to an unknown trend signal.")
        raw_scores = ResearchRawScores(
            **{
                field_name: _require_score(
                    getattr(idea.scores, field_name),
                    context=f"Research idea scores.{field_name}",
                )
                for field_name in RAW_SCORE_FIELDS
            }
        )
        _require_score(
            idea.scores.total_score, context="Research idea scores.total_score"
        )
        expected_total = calculate_total_score(raw_scores, result.platforms)
        if idea.scores.total_score != expected_total:
            raise ResearchValidationError(
                f"Idea '{idea.idea_id}' has an invalid application total_score."
            )

    expected_recommendation = select_recommended_idea(result.ideas)
    if result.recommended_idea_id != expected_recommendation.idea_id:
        raise ResearchValidationError(
            "Recommendation does not match the deterministic ranking."
        )
    if result.generation_method == "openai" and not result.prompt_version:
        raise ResearchValidationError("OpenAI research requires prompt_version.")
    if result.generation_method != "openai" and result.prompt_version is not None:
        raise ResearchValidationError(
            "prompt_version is only allowed for OpenAI research."
        )
