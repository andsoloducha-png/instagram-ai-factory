"""Tests for deterministic research scoring and recommendation."""

from instagram_ai_factory.models import ResearchIdea, ResearchRawScores, ResearchScores
from instagram_ai_factory.research_generator import generate_template_research
from instagram_ai_factory.research_scoring import (
    calculate_total_score,
    score_weights,
    select_recommended_idea,
)
from instagram_ai_factory.research_validation import validate_research_input


def test_template_generates_five_valid_ranked_ideas(
    research_data: dict[str, object],
) -> None:
    """Template research should satisfy the complete public result contract."""
    research_input = validate_research_input(research_data)

    first = generate_template_research(research_input)
    second = generate_template_research(research_input)

    assert len(first.ideas) == 5
    assert len({idea.idea_id for idea in first.ideas}) == 5
    assert [idea.idea_id for idea in first.ideas] == [
        idea.idea_id for idea in second.ideas
    ]
    recommended = [idea for idea in first.ideas if idea.recommended]
    assert len(recommended) == 1
    assert first.recommended_idea_id == recommended[0].idea_id
    assert all(idea.supporting_signal_ids for idea in first.ideas)


def test_total_score_is_application_calculated(
    research_data: dict[str, object],
) -> None:
    """Each template total should equal the deterministic scoring function."""
    research_input = validate_research_input(research_data)
    result = generate_template_research(research_input)

    for idea in result.ideas:
        raw_scores = ResearchRawScores(
            trend_fit=idea.scores.trend_fit,
            product_fit=idea.scores.product_fit,
            hook_strength=idea.scores.hook_strength,
            production_ease=idea.scores.production_ease,
            platform_fit_instagram=idea.scores.platform_fit_instagram,
            platform_fit_tiktok=idea.scores.platform_fit_tiktok,
            compliance_safety=idea.scores.compliance_safety,
        )
        assert idea.scores.total_score == calculate_total_score(
            raw_scores, research_input.platforms
        )


def test_platform_selection_changes_normalized_weights() -> None:
    """One selected platform should receive the full platform allocation."""
    both = score_weights(("instagram", "tiktok"))
    instagram_only = score_weights(("instagram",))
    tiktok_only = score_weights(("tiktok",))

    assert round(sum(both.values()), 10) == 100
    assert round(sum(instagram_only.values()), 10) == 100
    assert instagram_only["platform_fit_instagram"] > both["platform_fit_instagram"]
    assert instagram_only["platform_fit_tiktok"] == 0
    assert tiktok_only["platform_fit_instagram"] == 0
    assert tiktok_only["platform_fit_tiktok"] > both["platform_fit_tiktok"]


def make_ranked_idea(
    idea_id: str,
    *,
    total: int,
    product: int,
    compliance: int,
) -> ResearchIdea:
    """Build an idea focused on ranking tie-break fields."""
    return ResearchIdea(
        idea_id=idea_id,
        title="Title",
        concept="Concept",
        hook="Hook",
        content_angle="educational",
        supporting_signal_ids=("signal-one",),
        scores=ResearchScores(
            trend_fit=50,
            product_fit=product,
            hook_strength=50,
            production_ease=50,
            platform_fit_instagram=50,
            platform_fit_tiktok=50,
            compliance_safety=compliance,
            total_score=total,
        ),
        rationale="Rationale",
        recommended=False,
    )


def test_ranking_uses_documented_tie_break_order() -> None:
    """Ranking should use total, product, compliance and finally stable ID."""
    ideas = (
        make_ranked_idea("idea-z", total=90, product=80, compliance=90),
        make_ranked_idea("idea-c", total=90, product=85, compliance=90),
        make_ranked_idea("idea-b", total=90, product=85, compliance=95),
        make_ranked_idea("idea-a", total=90, product=85, compliance=95),
    )

    assert select_recommended_idea(ideas).idea_id == "idea-a"
