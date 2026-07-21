"""Small, explicit contracts for connecting research to content generation."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, replace

from instagram_ai_factory.models import (
    CampaignPackage,
    ContentBrief,
    ContentPackage,
    ResearchResult,
    SelectedResearchIdea,
    TrendResearchInput,
)

SHARED_INPUT_FIELDS = (
    "product_name",
    "product_description",
    "niche",
    "audience",
    "audience_problem",
)


class CampaignValidationError(ValueError):
    """Raised when campaign inputs cannot be combined safely."""


def validate_campaign_inputs(
    brief: ContentBrief,
    research_input: TrendResearchInput,
) -> None:
    """Require exact trimmed equality for fields shared by both inputs."""
    mismatched_fields = [
        field_name
        for field_name in SHARED_INPUT_FIELDS
        if getattr(brief, field_name).strip()
        != getattr(research_input, field_name).strip()
    ]
    if mismatched_fields:
        raise CampaignValidationError(
            "Research and content inputs differ in fields: "
            f"{', '.join(mismatched_fields)}."
        )


def _safe_slug(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-") or "content"


def create_campaign_id(
    brief: ContentBrief,
    research_input: TrendResearchInput,
) -> str:
    """Create a stable campaign ID from both validated inputs, not generators."""
    canonical_inputs = json.dumps(
        {"brief": asdict(brief), "research_input": asdict(research_input)},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical_inputs.encode("utf-8")).hexdigest()[:12]
    slug = _safe_slug(brief.product_name)[:40].rstrip("-")
    return f"{slug}-campaign-{digest}"


def select_research_idea(
    result: ResearchResult,
    *,
    research_id: str,
) -> SelectedResearchIdea:
    """Map the one recommended result idea to the content-generator context."""
    try:
        idea = next(
            idea
            for idea in result.ideas
            if idea.idea_id == result.recommended_idea_id and idea.recommended
        )
    except StopIteration as error:
        raise CampaignValidationError(
            "Research result does not contain its recommended idea."
        ) from error

    return SelectedResearchIdea(
        research_id=research_id,
        recommended_idea_id=idea.idea_id,
        title=idea.title,
        concept=idea.concept,
        hook=idea.hook,
        content_angle=idea.content_angle,
        rationale=idea.rationale,
        supporting_signal_ids=idea.supporting_signal_ids,
        total_score=idea.scores.total_score,
    )


def build_campaign_package(
    *,
    campaign_id: str,
    research: ResearchResult,
    selected_idea: SelectedResearchIdea,
    content: ContentPackage,
) -> CampaignPackage:
    """Add auditable campaign metadata without copying the full rationale."""
    if content.video_plan is None:
        raise CampaignValidationError(
            "The create-content pipeline requires a validated video plan."
        )
    video_plan = content.video_plan
    metadata = {
        **content.metadata,
        "campaign_id": campaign_id,
        "research_id": selected_idea.research_id,
        "recommended_idea_id": selected_idea.recommended_idea_id,
        "research_generation_method": research.generation_method,
        "content_generation_method": content.metadata["generation_method"],
        "research_prompt_version": research.prompt_version,
        "content_prompt_version": content.metadata.get("prompt_version"),
        "selected_content_angle": selected_idea.content_angle,
        "selected_idea_score": selected_idea.total_score,
        "target_platforms": list(research.platforms),
        "video_plan_format": video_plan.format,
        "video_aspect_ratio": video_plan.aspect_ratio,
        "video_duration_seconds": video_plan.duration_seconds,
        "video_scene_count": len(video_plan.scenes),
        "video_language": video_plan.language,
        "video_width": video_plan.width,
        "video_height": video_plan.height,
    }
    return CampaignPackage(
        campaign_id=campaign_id,
        research=research,
        content=replace(content, metadata=metadata),
    )
