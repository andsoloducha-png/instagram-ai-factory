"""Deterministic scoring and ranking for research ideas."""

from instagram_ai_factory.models import (
    Platform,
    ResearchIdea,
    ResearchRawScores,
)

BASE_SCORE_WEIGHTS = {
    "trend_fit": 25.0,
    "product_fit": 25.0,
    "hook_strength": 15.0,
    "production_ease": 10.0,
    "compliance_safety": 15.0,
}


def score_weights(platforms: tuple[Platform, ...]) -> dict[str, float]:
    """Return requested relative weights normalized to exactly 100 percent."""
    if not platforms or not set(platforms) <= {"instagram", "tiktok"}:
        raise ValueError("At least one supported platform is required for scoring.")

    raw_weights = {
        **BASE_SCORE_WEIGHTS,
        "platform_fit_instagram": 10.0 if "instagram" in platforms else 0.0,
        "platform_fit_tiktok": 10.0 if "tiktok" in platforms else 0.0,
    }
    if len(platforms) == 1:
        selected_key = f"platform_fit_{platforms[0]}"
        raw_weights[selected_key] = 20.0

    raw_total = sum(raw_weights.values())
    return {name: weight * 100.0 / raw_total for name, weight in raw_weights.items()}


def calculate_total_score(
    scores: ResearchRawScores,
    platforms: tuple[Platform, ...],
) -> int:
    """Calculate a conventional half-up rounded total from score components."""
    weights = score_weights(platforms)
    weighted_total = sum(
        getattr(scores, name) * weight for name, weight in weights.items()
    ) / 100.0
    return int(weighted_total + 0.5)


def select_recommended_idea(ideas: tuple[ResearchIdea, ...]) -> ResearchIdea:
    """Select one idea using the documented deterministic tie-break order."""
    if not ideas:
        raise ValueError("At least one research idea is required for ranking.")
    return min(
        ideas,
        key=lambda idea: (
            -idea.scores.total_score,
            -idea.scores.product_fit,
            -idea.scores.compliance_safety,
            idea.idea_id,
        ),
    )
