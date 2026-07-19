"""Data models used by the content package pipeline."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ContentBrief:
    """Validated input for deterministic content generation."""

    niche: str
    product_name: str
    product_description: str
    audience: str
    audience_problem: str
    content_goal: str
    call_to_action: str
    affiliate_url: str


@dataclass(frozen=True, slots=True)
class ContentPackage:
    """Generated content ready to be written to disk."""

    content_id: str
    idea: str
    script: str
    caption: str
    metadata: dict[str, str]
