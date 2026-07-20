"""Tests for campaign identity, input consistency and selected context."""

from dataclasses import replace

import pytest

from instagram_ai_factory.campaign import (
    CampaignValidationError,
    create_campaign_id,
    select_research_idea,
    validate_campaign_inputs,
)
from instagram_ai_factory.generator import (
    AFFILIATE_DISCLOSURE,
    CAPTION_MAX_LENGTH,
    generate_content_package,
)
from instagram_ai_factory.models import ContentBrief
from instagram_ai_factory.research_generator import (
    create_research_id,
    generate_template_research,
)
from instagram_ai_factory.research_validation import validate_research_input


def test_campaign_id_is_stable_and_generator_independent(
    brief_data: dict[str, str], research_data: dict[str, object]
) -> None:
    """The same two validated inputs should always produce the same ID."""
    brief = ContentBrief(**brief_data)
    research_input = validate_research_input(research_data)

    first = create_campaign_id(brief, research_input)
    second = create_campaign_id(brief, research_input)

    assert first == second
    assert first.startswith("focus-planner-campaign-")


def test_campaign_id_changes_with_either_input(
    brief_data: dict[str, str], research_data: dict[str, object]
) -> None:
    """Meaningful brief or research changes should alter campaign identity."""
    brief = ContentBrief(**brief_data)
    research_input = validate_research_input(research_data)
    baseline = create_campaign_id(brief, research_input)

    changed_brief = replace(brief, content_goal="A different content goal.")
    research_data["trend_signals"][0]["momentum_score"] = 71
    changed_research = validate_research_input(research_data)

    assert create_campaign_id(changed_brief, research_input) != baseline
    assert create_campaign_id(brief, changed_research) != baseline


@pytest.mark.parametrize(
    "field_name",
    [
        "product_name",
        "product_description",
        "niche",
        "audience",
        "audience_problem",
    ],
)
def test_campaign_inputs_report_each_inconsistent_field(
    brief_data: dict[str, str],
    research_data: dict[str, object],
    field_name: str,
) -> None:
    """Shared fields should match exactly after external whitespace is removed."""
    research_data[field_name] = "Different value"

    with pytest.raises(CampaignValidationError, match=field_name):
        validate_campaign_inputs(
            ContentBrief(**brief_data), validate_research_input(research_data)
        )


def test_template_content_develops_selected_research_idea(
    brief_data: dict[str, str], research_data: dict[str, object]
) -> None:
    """Offline content should use the recommended concept, hook and angle."""
    brief = ContentBrief(**brief_data)
    research_input = validate_research_input(research_data)
    research = generate_template_research(research_input)
    selected = select_research_idea(
        research, research_id=create_research_id(research_input)
    )

    content = generate_content_package(
        brief, generator_name="template", selected_idea=selected
    )

    assert selected.concept in content.idea
    assert selected.hook in content.script
    assert selected.content_angle in content.script
    assert content.caption.startswith(f"{AFFILIATE_DISCLOSURE}\n\n")
    assert content.caption.count(AFFILIATE_DISCLOSURE) == 1
    assert content.caption.count(brief.affiliate_url) == 1
    assert content.caption.endswith(f"{brief.affiliate_url}\n")
    assert len(content.caption) <= CAPTION_MAX_LENGTH
