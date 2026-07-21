"""Data models used by the content and research pipelines."""

from dataclasses import dataclass
from typing import Literal

Platform = Literal["instagram", "tiktok"]
TrendSource = Literal["instagram", "tiktok", "google_trends", "manual"]
ContentAngle = Literal[
    "educational",
    "problem_solution",
    "storytelling",
    "comparison",
    "myth_busting",
]
AssetStrategy = Literal[
    "stock_video",
    "product_image",
    "screen_recording",
    "generated_image",
    "text_animation",
]
Transition = Literal["cut", "fade", "zoom", "slide"]
TextPosition = Literal["top", "center", "bottom"]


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
class VideoScene:
    """One validated, contiguous scene in a vertical short-form video."""

    scene_number: int
    start_seconds: int
    duration_seconds: int
    visual_description: str
    visual_action: str
    asset_strategy: AssetStrategy
    asset_search_query: str
    voiceover: str
    on_screen_text: str
    transition: Transition
    text_position: TextPosition
    safe_zone: bool


@dataclass(frozen=True, slots=True)
class VideoPlan:
    """Validated production contract for a future vertical-video renderer."""

    format: Literal["short_form_vertical"]
    aspect_ratio: Literal["9:16"]
    width: Literal[1080]
    height: Literal[1920]
    duration_seconds: int
    platforms: tuple[Platform, ...]
    language: Literal["pl"]
    scenes: tuple[VideoScene, ...]
    full_voiceover: str
    production_notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ContentPackage:
    """Generated content ready to be written to disk."""

    content_id: str
    idea: str
    script: str
    caption: str
    metadata: dict[str, object]
    video_plan: VideoPlan | None = None


@dataclass(frozen=True, slots=True)
class TrendSignal:
    """One manually supplied trend observation with a stable identifier."""

    signal_id: str
    source: TrendSource
    topic: str
    description: str
    freshness_score: int
    momentum_score: int
    evidence: str


@dataclass(frozen=True, slots=True)
class TrendResearchInput:
    """Validated product context and manually supplied trend signals."""

    niche: str
    audience: str
    audience_problem: str
    product_name: str
    product_description: str
    market: str
    platforms: tuple[Platform, ...]
    trend_signals: tuple[TrendSignal, ...]


@dataclass(frozen=True, slots=True)
class ResearchRawScores:
    """Score components produced before application-owned aggregation."""

    trend_fit: int
    product_fit: int
    hook_strength: int
    production_ease: int
    platform_fit_instagram: int
    platform_fit_tiktok: int
    compliance_safety: int


@dataclass(frozen=True, slots=True)
class ResearchIdeaCandidate:
    """Candidate idea before deterministic ID, total and recommendation."""

    title: str
    concept: str
    hook: str
    content_angle: ContentAngle
    supporting_signal_ids: tuple[str, ...]
    scores: ResearchRawScores
    rationale: str


@dataclass(frozen=True, slots=True)
class ResearchScores:
    """Complete research score, including the application-calculated total."""

    trend_fit: int
    product_fit: int
    hook_strength: int
    production_ease: int
    platform_fit_instagram: int
    platform_fit_tiktok: int
    compliance_safety: int
    total_score: int


@dataclass(frozen=True, slots=True)
class ResearchIdea:
    """Validated and ranked short-form content idea."""

    idea_id: str
    title: str
    concept: str
    hook: str
    content_angle: ContentAngle
    supporting_signal_ids: tuple[str, ...]
    scores: ResearchScores
    rationale: str
    recommended: bool


@dataclass(frozen=True, slots=True)
class ResearchResult:
    """Research artifact ready to be persisted as JSON."""

    market: str
    platforms: tuple[Platform, ...]
    analyzed_signals: tuple[TrendSignal, ...]
    ideas: tuple[ResearchIdea, ...]
    recommended_idea_id: str
    generation_method: str
    prompt_version: str | None = None


@dataclass(frozen=True, slots=True)
class SelectedResearchIdea:
    """Recommended research context passed explicitly to content generation."""

    research_id: str
    recommended_idea_id: str
    title: str
    concept: str
    hook: str
    content_angle: ContentAngle
    rationale: str
    supporting_signal_ids: tuple[str, ...]
    total_score: int


@dataclass(frozen=True, slots=True)
class CampaignPackage:
    """One in-memory research result and its generated content package."""

    campaign_id: str
    research: ResearchResult
    content: ContentPackage
