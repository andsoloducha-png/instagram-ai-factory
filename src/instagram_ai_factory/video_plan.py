"""Strict video-production-plan validation and deterministic template output."""

import re
from dataclasses import fields
from typing import cast

from instagram_ai_factory.generator import (
    AFFILIATE_DISCLOSURE,
    sanitize_managed_caption_values,
)
from instagram_ai_factory.models import (
    AssetStrategy,
    ContentBrief,
    Platform,
    SelectedResearchIdea,
    TextPosition,
    Transition,
    VideoPlan,
    VideoScene,
)

VIDEO_FORMAT = "short_form_vertical"
VIDEO_ASPECT_RATIO = "9:16"
VIDEO_WIDTH = 1080
VIDEO_HEIGHT = 1920
VIDEO_LANGUAGE = "pl"
MIN_VIDEO_DURATION_SECONDS = 15
MAX_VIDEO_DURATION_SECONDS = 30
MIN_SCENES = 4
MAX_SCENES = 7
MIN_SCENE_DURATION_SECONDS = 2
MAX_SCENE_DURATION_SECONDS = 8
MAX_VOICEOVER_WORDS_PER_SECOND = 3
MAX_ON_SCREEN_TEXT_LENGTH = 80
MAX_ON_SCREEN_TEXT_WORDS = 12
MAX_ASSET_SEARCH_QUERY_LENGTH = 120
ASSET_STRATEGIES = {
    "stock_video",
    "product_image",
    "screen_recording",
    "generated_image",
    "text_animation",
}
TRANSITIONS = {"cut", "fade", "zoom", "slide"}
TEXT_POSITIONS = {"top", "center", "bottom"}
PLATFORMS = {"instagram", "tiktok"}
FULL_URL_PATTERN = re.compile(
    r"(?:[a-z][a-z0-9+.-]*://|www\.)\S+", re.IGNORECASE
)
TECHNICAL_AUDIENCE_PATTERN = re.compile(
    r"\b(?:research_id|idea_id|scoring|total_score|selected_idea_score)\b",
    re.IGNORECASE,
)
CTA_QUERY_PATTERN = re.compile(
    r"\b(?:kliknij|kup|zamów|sprawdź|link|click|buy|order|shop|cta)\b",
    re.IGNORECASE,
)
PRODUCT_IMAGE_RECORDED_MOTION_PATTERN = re.compile(
    r"\b(?:wpisuje|pisze|wskazuje|przewraca|otwiera|zamyka)\b"
    r"|\bprzesuwa\s+dłonią\b",
    re.IGNORECASE,
)


class VideoPlanValidationError(ValueError):
    """Raised when a video plan violates the local production contract."""


def _require_exact_keys(
    data: dict[str, object], expected: set[str], context: str
) -> None:
    actual = set(data)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        details = []
        if missing:
            details.append(f"missing: {', '.join(missing)}")
        if extra:
            details.append(f"additional: {', '.join(extra)}")
        raise VideoPlanValidationError(
            f"Invalid {context} fields ({'; '.join(details)})."
        )


def _require_string(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise VideoPlanValidationError(
            f"Video plan field '{field_name}' must be a non-empty string."
        )
    return value.strip()


def _require_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise VideoPlanValidationError(
            f"Video plan field '{field_name}' must be an integer."
        )
    return value


def _all_text_values(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        texts: list[str] = []
        for nested in value.values():
            texts.extend(_all_text_values(nested))
        return texts
    if isinstance(value, list):
        texts = []
        for nested in value:
            texts.extend(_all_text_values(nested))
        return texts
    return []


def _validate_managed_values(data: dict[str, object], affiliate_url: str) -> None:
    for text in _all_text_values(data):
        if affiliate_url and affiliate_url in text:
            raise VideoPlanValidationError(
                "Video plan must not contain the affiliate URL."
            )
        if AFFILIATE_DISCLOSURE.casefold() in text.casefold():
            raise VideoPlanValidationError(
                "Video plan must not contain the affiliate disclosure."
            )


def _validate_scene(
    raw_scene: object,
    *,
    expected_number: int,
    expected_start: int,
    forbidden_identifiers: tuple[str, ...],
) -> VideoScene:
    if not isinstance(raw_scene, dict):
        raise VideoPlanValidationError("Each video scene must be an object.")
    scene_data = cast(dict[str, object], raw_scene)
    expected_fields = {field.name for field in fields(VideoScene)}
    _require_exact_keys(scene_data, expected_fields, "video scene")

    scene_number = _require_int(scene_data["scene_number"], "scene_number")
    start_seconds = _require_int(scene_data["start_seconds"], "start_seconds")
    duration_seconds = _require_int(
        scene_data["duration_seconds"], "scene.duration_seconds"
    )
    if scene_number != expected_number:
        raise VideoPlanValidationError("Scene numbers must be consecutive from 1.")
    if start_seconds != expected_start:
        raise VideoPlanValidationError("Scene start times must be contiguous from 0.")
    if not MIN_SCENE_DURATION_SECONDS <= duration_seconds <= MAX_SCENE_DURATION_SECONDS:
        raise VideoPlanValidationError("Each scene must last from 2 to 8 seconds.")

    visual_description = _require_string(
        scene_data["visual_description"], "visual_description"
    )
    visual_action = _require_string(scene_data["visual_action"], "visual_action")
    asset_search_query = _require_string(
        scene_data["asset_search_query"], "asset_search_query"
    )
    voiceover = _require_string(scene_data["voiceover"], "voiceover")
    on_screen_text = _require_string(
        scene_data["on_screen_text"], "on_screen_text"
    )

    asset_strategy = scene_data["asset_strategy"]
    if asset_strategy not in ASSET_STRATEGIES:
        raise VideoPlanValidationError("Unsupported asset_strategy.")
    if asset_strategy == "product_image" and (
        PRODUCT_IMAGE_RECORDED_MOTION_PATTERN.search(visual_action)
    ):
        raise VideoPlanValidationError(
            "product_image visual_action must describe a static-image treatment, "
            "not an action requiring recorded motion."
        )
    transition = scene_data["transition"]
    if transition not in TRANSITIONS:
        raise VideoPlanValidationError("Unsupported transition.")
    text_position = scene_data["text_position"]
    if text_position not in TEXT_POSITIONS:
        raise VideoPlanValidationError("Unsupported text_position.")
    if scene_data["safe_zone"] is not True:
        raise VideoPlanValidationError("Every scene must have safe_zone=true.")

    if len(voiceover.split()) > duration_seconds * MAX_VOICEOVER_WORDS_PER_SECOND:
        raise VideoPlanValidationError(
            "Scene voiceover exceeds the maximum of 3 words per second."
        )
    if len(on_screen_text) > MAX_ON_SCREEN_TEXT_LENGTH:
        raise VideoPlanValidationError("on_screen_text exceeds 80 characters.")
    if len(on_screen_text.split()) > MAX_ON_SCREEN_TEXT_WORDS:
        raise VideoPlanValidationError("on_screen_text exceeds 12 words.")
    if len(voiceover.split()) > MAX_ON_SCREEN_TEXT_WORDS and (
        voiceover.casefold() == on_screen_text.casefold()
    ):
        raise VideoPlanValidationError(
            "Long voiceover must not be copied as the complete on-screen text."
        )
    if len(asset_search_query) > MAX_ASSET_SEARCH_QUERY_LENGTH:
        raise VideoPlanValidationError("asset_search_query exceeds 120 characters.")
    if FULL_URL_PATTERN.search(asset_search_query) or "#" in asset_search_query:
        raise VideoPlanValidationError(
            "asset_search_query must not contain a URL or hashtag."
        )
    if CTA_QUERY_PATTERN.search(asset_search_query):
        raise VideoPlanValidationError(
            "asset_search_query must describe an image or action, not a CTA."
        )
    for field_name, text in (
        ("voiceover", voiceover),
        ("on_screen_text", on_screen_text),
        ("visual_description", visual_description),
    ):
        if FULL_URL_PATTERN.search(text):
            raise VideoPlanValidationError(
                f"Video scene field '{field_name}' must not contain a full URL."
            )
    for audience_text in (
        voiceover,
        on_screen_text,
        visual_description,
        visual_action,
    ):
        if TECHNICAL_AUDIENCE_PATTERN.search(audience_text):
            raise VideoPlanValidationError(
                "Audience-facing scene text must not expose technical research data."
            )
        if any(
            identifier and identifier.casefold() in audience_text.casefold()
            for identifier in forbidden_identifiers
        ):
            raise VideoPlanValidationError(
                "Audience-facing scene text must not expose research identifiers."
            )

    return VideoScene(
        scene_number=scene_number,
        start_seconds=start_seconds,
        duration_seconds=duration_seconds,
        visual_description=visual_description,
        visual_action=visual_action,
        asset_strategy=cast(AssetStrategy, asset_strategy),
        asset_search_query=asset_search_query,
        voiceover=voiceover,
        on_screen_text=on_screen_text,
        transition=cast(Transition, transition),
        text_position=cast(TextPosition, text_position),
        safe_zone=True,
    )


def validate_video_plan(
    data: object,
    *,
    affiliate_url: str,
    forbidden_identifiers: tuple[str, ...] = (),
    expected_platforms: tuple[Platform, ...] | None = None,
) -> VideoPlan:
    """Validate an untrusted plan and build application-owned full_voiceover."""
    if not isinstance(data, dict):
        raise VideoPlanValidationError("Video plan must be an object.")
    plan_data = cast(dict[str, object], data)
    expected_fields = {
        "format",
        "aspect_ratio",
        "width",
        "height",
        "duration_seconds",
        "platforms",
        "language",
        "scenes",
        "production_notes",
    }
    _require_exact_keys(plan_data, expected_fields, "video plan")
    _validate_managed_values(plan_data, affiliate_url)

    if plan_data["format"] != VIDEO_FORMAT:
        raise VideoPlanValidationError("Video format must be short_form_vertical.")
    if plan_data["aspect_ratio"] != VIDEO_ASPECT_RATIO:
        raise VideoPlanValidationError("Video aspect_ratio must be 9:16.")
    if plan_data["width"] != VIDEO_WIDTH or plan_data["height"] != VIDEO_HEIGHT:
        raise VideoPlanValidationError("Video resolution must be 1080x1920.")
    if plan_data["language"] != VIDEO_LANGUAGE:
        raise VideoPlanValidationError("Video language must be pl.")

    duration_seconds = _require_int(
        plan_data["duration_seconds"], "duration_seconds"
    )
    if not MIN_VIDEO_DURATION_SECONDS <= duration_seconds <= MAX_VIDEO_DURATION_SECONDS:
        raise VideoPlanValidationError("Video duration must be from 15 to 30 seconds.")

    raw_platforms = plan_data["platforms"]
    if not isinstance(raw_platforms, list) or not raw_platforms:
        raise VideoPlanValidationError("Video platforms must be a non-empty list.")
    if any(not isinstance(platform, str) for platform in raw_platforms):
        raise VideoPlanValidationError("Every video platform must be a string.")
    if (
        len(set(raw_platforms)) != len(raw_platforms)
        or not set(raw_platforms) <= PLATFORMS
    ):
        raise VideoPlanValidationError("Video plan contains unsupported platforms.")
    if expected_platforms is not None and tuple(raw_platforms) != expected_platforms:
        raise VideoPlanValidationError(
            "Video plan platforms must match the campaign target platforms."
        )

    raw_scenes = plan_data["scenes"]
    if not isinstance(raw_scenes, list) or not (
        MIN_SCENES <= len(raw_scenes) <= MAX_SCENES
    ):
        raise VideoPlanValidationError("Video plan must contain from 4 to 7 scenes.")
    scenes: list[VideoScene] = []
    expected_start = 0
    for index, raw_scene in enumerate(raw_scenes, start=1):
        scene = _validate_scene(
            raw_scene,
            expected_number=index,
            expected_start=expected_start,
            forbidden_identifiers=forbidden_identifiers,
        )
        scenes.append(scene)
        expected_start += scene.duration_seconds
    if expected_start != duration_seconds:
        raise VideoPlanValidationError(
            "Scene durations and end time must equal video duration_seconds."
        )

    raw_notes = plan_data["production_notes"]
    if not isinstance(raw_notes, list) or not 1 <= len(raw_notes) <= 10:
        raise VideoPlanValidationError(
            "production_notes must contain from 1 to 10 strings."
        )
    production_notes = tuple(
        _require_string(note, "production_notes") for note in raw_notes
    )
    full_voiceover = " ".join(scene.voiceover for scene in scenes)
    if not full_voiceover:
        raise VideoPlanValidationError("full_voiceover must not be empty.")

    return VideoPlan(
        format=VIDEO_FORMAT,
        aspect_ratio=VIDEO_ASPECT_RATIO,
        width=VIDEO_WIDTH,
        height=VIDEO_HEIGHT,
        duration_seconds=duration_seconds,
        platforms=cast(tuple[Platform, ...], tuple(raw_platforms)),
        language=VIDEO_LANGUAGE,
        scenes=tuple(scenes),
        full_voiceover=full_voiceover,
        production_notes=production_notes,
    )


def _short_text(text: str, maximum_words: int) -> str:
    sanitized = " ".join(text.split())
    shortened = " ".join(sanitized.split()[:maximum_words]).strip(" ,.;:-")
    return shortened[:MAX_ON_SCREEN_TEXT_LENGTH].rstrip() or "Zobacz"


def generate_template_video_plan(
    brief: ContentBrief,
    selected_idea: SelectedResearchIdea,
    platforms: tuple[Platform, ...],
) -> VideoPlan:
    """Build the deterministic five-scene, 20-second faceless plan."""
    clean = lambda value: sanitize_managed_caption_values(  # noqa: E731
        value, brief.affiliate_url
    )
    scene_texts = (
        (
            _short_text(clean(selected_idea.hook), 12),
            _short_text(clean(selected_idea.hook), 6),
            "Pionowy kadr bez twarzy: dłonie nad przepełnioną listą zadań.",
            "Dłoń zatrzymuje się nad kilkoma konkurującymi zadaniami.",
            "hands pause above a busy task list on a clean desk",
        ),
        (
            _short_text(clean(brief.audience_problem), 12),
            "Jeden konkretny problem",
            "Zbliżenie na długą listę obok laptopa bez prywatnych danych.",
            "Dłoń wskazuje nadmiar pozycji na liście.",
            "overloaded paper task list beside a laptop",
        ),
        (
            "Wybierz prosty sposób uporządkowania najważniejszych zadań.",
            "Proste rozwiązanie",
            "Prosta animacja tekstowa porządkuje wiele zadań do trzech pól.",
            "Elementy listy przesuwają się do trzech priorytetów.",
            "hands reduce a long task list to three priorities",
        ),
        (
            _short_text(clean(brief.product_description), 12),
            _short_text(clean(brief.product_name), 6),
            "Zdjęcie produktu na neutralnym biurku, bez obietnicy rezultatu.",
            "Powolne przybliżenie podkreśla produkt.",
            "product on desk with hands demonstrating one feature",
        ),
        (
            "Jeśli chcesz zobaczyć produkt, sprawdź link poniżej.",
            "Sprawdź link poniżej",
            "Produkt obok telefonu z neutralnym ekranem, bez pełnego adresu URL.",
            "Delikatny pan kończy się na produkcie w bezpiecznym obszarze.",
            "product beside a phone on a clean neutral desk",
        ),
    )
    strategies: tuple[AssetStrategy, ...] = (
        "stock_video",
        "stock_video",
        "text_animation",
        "product_image",
        "product_image",
    )
    transitions: tuple[Transition, ...] = ("cut", "cut", "slide", "zoom", "fade")
    positions: tuple[TextPosition, ...] = (
        "center",
        "top",
        "center",
        "bottom",
        "center",
    )
    scenes = []
    combined_scenes = zip(
        scene_texts, strategies, transitions, positions, strict=True
    )
    for index, (
        (voiceover, screen_text, visual_description, visual_action, query),
        strategy,
        transition,
        position,
    ) in enumerate(combined_scenes, start=1):
        scenes.append(
            {
                "scene_number": index,
                "start_seconds": (index - 1) * 4,
                "duration_seconds": 4,
                "visual_description": visual_description,
                "visual_action": visual_action,
                "asset_strategy": strategy,
                "asset_search_query": query,
                "voiceover": voiceover,
                "on_screen_text": screen_text,
                "transition": transition,
                "text_position": position,
                "safe_zone": True,
            }
        )
    raw_plan = {
        "format": VIDEO_FORMAT,
        "aspect_ratio": VIDEO_ASPECT_RATIO,
        "width": VIDEO_WIDTH,
        "height": VIDEO_HEIGHT,
        "duration_seconds": 20,
        "platforms": list(platforms),
        "language": VIDEO_LANGUAGE,
        "scenes": scenes,
        "production_notes": [
            "Materiał faceless: dłonie, produkt i proste ujęcia biurka.",
            "Nie pokazuj prywatnych danych na ekranach urządzeń.",
            "Zachowaj safe zone dla tekstu i produktu na obu platformach.",
        ],
    }
    return validate_video_plan(
        raw_plan,
        affiliate_url=brief.affiliate_url,
        forbidden_identifiers=(
            selected_idea.research_id,
            selected_idea.recommended_idea_id,
        ),
        expected_platforms=platforms,
    )
