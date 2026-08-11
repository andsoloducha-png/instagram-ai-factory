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
AssetProviderName = Literal["fixture", "pexels"]
AssetCandidateProvider = Literal["fixture", "pexels", "local"]
AssetStatus = Literal["ready", "deferred", "missing", "failed"]
AssetMediaType = Literal["video", "image", "generated_descriptor"]
RenderSourceStatus = Literal["ready", "not_renderable"]
RenderSourceMediaType = Literal["video", "image", "generated_descriptor", "none"]
FitMode = Literal["cover", "contain"]
TrimMode = Literal["trim", "loop", "hold", "generated", "none"]
FontSource = Literal["system", "user"]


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
class AssetCandidate:
    """One locally scored provider candidate before materialization."""

    provider: AssetCandidateProvider
    provider_asset_id: str
    media_type: AssetMediaType
    width: int | None
    height: int | None
    duration_seconds: float | None
    source_page_url: str | None
    download_url: str | None
    author_name: str | None
    author_url: str | None
    license_name: str
    license_url: str | None
    suitability_score: int
    suitability_reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AssetSelection:
    """Downloaded, copied or generated asset selected for one scene."""

    provider: AssetCandidateProvider
    provider_asset_id: str
    media_type: AssetMediaType
    source_page_url: str | None
    author_name: str | None
    license_name: str
    original_width: int | None
    original_height: int | None
    original_duration_seconds: float | None
    local_filename: str
    sha256: str
    file_size_bytes: int


@dataclass(frozen=True, slots=True)
class AssetSceneResult:
    """Materialization result for one VideoScene."""

    scene_number: int
    requested_strategy: AssetStrategy
    search_query: str
    status: AssetStatus
    selected_asset: AssetSelection | None
    candidates: tuple[AssetCandidate, ...]
    local_path: str | None
    deferred_reason: str | None
    error_code: str | None
    error_message: str | None


@dataclass(frozen=True, slots=True)
class AssetManifestSummary:
    """Deterministic counts for the complete asset manifest."""

    total_scenes: int
    ready_scenes: int
    deferred_scenes: int
    missing_scenes: int
    failed_scenes: int
    all_required_ready: bool


@dataclass(frozen=True, slots=True)
class AssetManifest:
    """Validated asset package contract for a future renderer."""

    manifest_version: str
    campaign_id: str
    provider: AssetProviderName
    created_for_video_plan_format: Literal["short_form_vertical"]
    scenes: tuple[AssetSceneResult, ...]
    summary: AssetManifestSummary


@dataclass(frozen=True, slots=True)
class RenderScene:
    """One deterministic renderer instruction derived from a scene and asset."""

    scene_number: int
    start_seconds: int
    duration_seconds: int
    end_seconds: int
    source_status: RenderSourceStatus
    source_media_type: RenderSourceMediaType
    source_path: str | None
    source_sha256: str | None
    asset_strategy: AssetStrategy
    fit_mode: FitMode
    trim_mode: TrimMode
    on_screen_text: str
    text_position: TextPosition
    transition: Transition
    safe_zone: bool
    voiceover: str
    render_notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RenderPlanSummary:
    """Counts and duration derived from render-scene instructions."""

    total_scenes: int
    renderable_scenes: int
    not_renderable_scenes: int
    all_scenes_renderable: bool
    total_duration_seconds: int


@dataclass(frozen=True, slots=True)
class RenderPlan:
    """Validated final contract before a future vertical-video renderer."""

    render_plan_version: Literal["1.0"]
    campaign_id: str
    format: Literal["short_form_vertical"]
    width: Literal[1080]
    height: Literal[1920]
    aspect_ratio: Literal["9:16"]
    duration_seconds: int
    fps: Literal[30]
    background_color: Literal["#000000"]
    scenes: tuple[RenderScene, ...]
    summary: RenderPlanSummary


@dataclass(frozen=True, slots=True)
class RenderReport:
    """Auditable description of one successfully validated video render."""

    renderer_version: str
    campaign_id: str
    status: Literal["success"]
    output_file: Literal["render/reel.mp4"]
    output_sha256: str
    output_file_size_bytes: int
    width: int
    height: int
    fps: float
    duration_seconds: float
    video_codec: str
    pixel_format: str
    audio_present: bool
    scene_count: int
    ffmpeg_version: str
    font_source: FontSource
    transition_duration_seconds: float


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
