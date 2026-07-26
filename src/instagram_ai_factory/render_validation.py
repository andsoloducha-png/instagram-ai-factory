"""Strict validation for the deterministic render-plan contract."""

import re
from dataclasses import asdict, fields
from pathlib import PurePosixPath
from typing import cast

from instagram_ai_factory.models import (
    AssetStrategy,
    FitMode,
    RenderPlan,
    RenderPlanSummary,
    RenderScene,
    RenderSourceMediaType,
    RenderSourceStatus,
    TextPosition,
    Transition,
    TrimMode,
)
from instagram_ai_factory.render_errors import RenderPlanValidationError

RENDER_PLAN_VERSION = "1.0"
RENDER_FORMAT = "short_form_vertical"
RENDER_WIDTH = 1080
RENDER_HEIGHT = 1920
RENDER_ASPECT_RATIO = "9:16"
RENDER_FPS = 30
RENDER_BACKGROUND_COLOR = "#000000"
SOURCE_STATUSES = {"ready", "not_renderable"}
SOURCE_MEDIA_TYPES = {"video", "image", "generated_descriptor", "none"}
FIT_MODES = {"cover", "contain"}
TRIM_MODES = {"trim", "loop", "hold", "generated", "none"}
ASSET_STRATEGIES = {
    "stock_video",
    "product_image",
    "screen_recording",
    "generated_image",
    "text_animation",
}
TEXT_POSITIONS = {"top", "center", "bottom"}
TRANSITIONS = {"cut", "fade", "zoom", "slide"}
SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")


def _exact_keys(data: dict[str, object], expected: set[str], context: str) -> None:
    if set(data) == expected:
        return
    missing = sorted(expected - set(data))
    additional = sorted(set(data) - expected)
    details = []
    if missing:
        details.append(f"missing: {', '.join(missing)}")
    if additional:
        details.append(f"additional: {', '.join(additional)}")
    raise RenderPlanValidationError(
        f"Invalid {context} fields ({'; '.join(details)})."
    )


def _string(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RenderPlanValidationError(
            f"Render field '{field_name}' must be a non-empty string."
        )
    return value.strip()


def _integer(value: object, field_name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise RenderPlanValidationError(
            f"Render field '{field_name}' must be an integer >= {minimum}."
        )
    return value


def _optional_source_path(value: object, scene_number: int) -> str | None:
    if value is None:
        return None
    path_value = _string(value, "source_path")
    if "\\" in path_value:
        raise RenderPlanValidationError("source_path must use forward slashes.")
    path = PurePosixPath(path_value)
    expected_parent = PurePosixPath("assets") / f"scene-{scene_number:02d}"
    if path.is_absolute() or ".." in path.parts or path.parent != expected_parent:
        raise RenderPlanValidationError(
            "source_path must stay inside its campaign scene directory."
        )
    return path.as_posix()


def _optional_sha256(value: object) -> str | None:
    if value is None:
        return None
    digest = _string(value, "source_sha256")
    if SHA256_PATTERN.fullmatch(digest) is None:
        raise RenderPlanValidationError(
            "source_sha256 must be a lowercase SHA-256 digest."
        )
    return digest


def _render_notes(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= 5:
        raise RenderPlanValidationError(
            "render_notes must contain from 1 to 5 strings."
        )
    return tuple(_string(note, "render_notes") for note in value)


def _validate_media_modes(
    *,
    status: object,
    media_type: object,
    source_path: str | None,
    source_sha256: str | None,
    fit_mode: object,
    trim_mode: object,
) -> None:
    if status == "not_renderable":
        if (
            media_type != "none"
            or source_path is not None
            or source_sha256 is not None
            or fit_mode != "contain"
            or trim_mode != "none"
        ):
            raise RenderPlanValidationError(
                "not_renderable scenes require none/contain/none source settings."
            )
        return
    if media_type == "none" or source_path is None or source_sha256 is None:
        raise RenderPlanValidationError(
            "Ready render scenes require a media source, path and SHA-256."
        )
    expected_fit = "cover" if media_type == "video" else "contain"
    if fit_mode != expected_fit:
        raise RenderPlanValidationError("fit_mode is inconsistent with media type.")
    allowed_trim = {
        "video": {"trim", "loop"},
        "image": {"hold"},
        "generated_descriptor": {"generated"},
    }
    if trim_mode not in allowed_trim[cast(str, media_type)]:
        raise RenderPlanValidationError("trim_mode is inconsistent with media type.")


def _scene(data: object, *, expected_number: int, expected_start: int) -> RenderScene:
    if not isinstance(data, dict):
        raise RenderPlanValidationError("Every render scene must be an object.")
    scene_data = cast(dict[str, object], data)
    _exact_keys(
        scene_data,
        {field.name for field in fields(RenderScene)},
        "render scene",
    )
    scene_number = _integer(scene_data["scene_number"], "scene_number", minimum=1)
    start_seconds = _integer(scene_data["start_seconds"], "start_seconds", minimum=0)
    duration_seconds = _integer(
        scene_data["duration_seconds"], "duration_seconds", minimum=1
    )
    end_seconds = _integer(scene_data["end_seconds"], "end_seconds", minimum=1)
    if scene_number != expected_number:
        raise RenderPlanValidationError(
            "Render scene numbers must be consecutive from 1."
        )
    if start_seconds != expected_start:
        raise RenderPlanValidationError(
            "Render scene timings must be contiguous from 0."
        )
    if end_seconds != start_seconds + duration_seconds:
        raise RenderPlanValidationError(
            "end_seconds must equal start_seconds + duration_seconds."
        )
    status = scene_data["source_status"]
    media_type = scene_data["source_media_type"]
    fit_mode = scene_data["fit_mode"]
    trim_mode = scene_data["trim_mode"]
    strategy = scene_data["asset_strategy"]
    text_position = scene_data["text_position"]
    transition = scene_data["transition"]
    if status not in SOURCE_STATUSES:
        raise RenderPlanValidationError("Unsupported source_status.")
    if media_type not in SOURCE_MEDIA_TYPES:
        raise RenderPlanValidationError("Unsupported source_media_type.")
    if fit_mode not in FIT_MODES:
        raise RenderPlanValidationError("Unsupported fit_mode.")
    if trim_mode not in TRIM_MODES:
        raise RenderPlanValidationError("Unsupported trim_mode.")
    if strategy not in ASSET_STRATEGIES:
        raise RenderPlanValidationError("Unsupported asset_strategy.")
    if text_position not in TEXT_POSITIONS:
        raise RenderPlanValidationError("Unsupported text_position.")
    if transition not in TRANSITIONS:
        raise RenderPlanValidationError("Unsupported transition.")
    if not isinstance(scene_data["safe_zone"], bool):
        raise RenderPlanValidationError("safe_zone must be a boolean.")
    source_path = _optional_source_path(scene_data["source_path"], scene_number)
    source_sha256 = _optional_sha256(scene_data["source_sha256"])
    _validate_media_modes(
        status=status,
        media_type=media_type,
        source_path=source_path,
        source_sha256=source_sha256,
        fit_mode=fit_mode,
        trim_mode=trim_mode,
    )
    return RenderScene(
        scene_number=scene_number,
        start_seconds=start_seconds,
        duration_seconds=duration_seconds,
        end_seconds=end_seconds,
        source_status=cast(RenderSourceStatus, status),
        source_media_type=cast(RenderSourceMediaType, media_type),
        source_path=source_path,
        source_sha256=source_sha256,
        asset_strategy=cast(AssetStrategy, strategy),
        fit_mode=cast(FitMode, fit_mode),
        trim_mode=cast(TrimMode, trim_mode),
        on_screen_text=_string(scene_data["on_screen_text"], "on_screen_text"),
        text_position=cast(TextPosition, text_position),
        transition=cast(Transition, transition),
        safe_zone=scene_data["safe_zone"],
        voiceover=_string(scene_data["voiceover"], "voiceover"),
        render_notes=_render_notes(scene_data["render_notes"]),
    )


def _summary(data: object, scenes: tuple[RenderScene, ...]) -> RenderPlanSummary:
    if not isinstance(data, dict):
        raise RenderPlanValidationError("Render plan summary must be an object.")
    summary_data = cast(dict[str, object], data)
    _exact_keys(
        summary_data,
        {field.name for field in fields(RenderPlanSummary)},
        "render plan summary",
    )
    values = {
        name: _integer(summary_data[name], name, minimum=0)
        for name in (
            "total_scenes",
            "renderable_scenes",
            "not_renderable_scenes",
            "total_duration_seconds",
        )
    }
    all_renderable = summary_data["all_scenes_renderable"]
    if not isinstance(all_renderable, bool):
        raise RenderPlanValidationError("all_scenes_renderable must be a boolean.")
    expected = {
        "total_scenes": len(scenes),
        "renderable_scenes": sum(scene.source_status == "ready" for scene in scenes),
        "not_renderable_scenes": sum(
            scene.source_status == "not_renderable" for scene in scenes
        ),
        "total_duration_seconds": sum(
            scene.duration_seconds for scene in scenes
        ),
    }
    if values != expected or all_renderable != (
        expected["renderable_scenes"] == len(scenes)
    ):
        raise RenderPlanValidationError(
            "Render plan summary is inconsistent with scenes."
        )
    return RenderPlanSummary(**values, all_scenes_renderable=all_renderable)


def validate_render_plan(data: object) -> RenderPlan:
    """Validate a complete render plan independently from its builder."""
    if not isinstance(data, dict):
        raise RenderPlanValidationError("Render plan must be an object.")
    plan_data = cast(dict[str, object], data)
    _exact_keys(
        plan_data,
        {field.name for field in fields(RenderPlan)},
        "render plan",
    )
    if plan_data["render_plan_version"] != RENDER_PLAN_VERSION:
        raise RenderPlanValidationError("Unsupported render plan version.")
    if plan_data["format"] != RENDER_FORMAT:
        raise RenderPlanValidationError("Render format must be short_form_vertical.")
    if plan_data["width"] != RENDER_WIDTH or plan_data["height"] != RENDER_HEIGHT:
        raise RenderPlanValidationError("Render resolution must be 1080x1920.")
    if plan_data["aspect_ratio"] != RENDER_ASPECT_RATIO:
        raise RenderPlanValidationError("Render aspect_ratio must be 9:16.")
    if plan_data["fps"] != RENDER_FPS:
        raise RenderPlanValidationError("Render fps must be 30.")
    if plan_data["background_color"] != RENDER_BACKGROUND_COLOR:
        raise RenderPlanValidationError("Render background_color must be #000000.")
    duration_seconds = _integer(
        plan_data["duration_seconds"], "duration_seconds", minimum=1
    )
    raw_scenes = plan_data["scenes"]
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise RenderPlanValidationError("Render plan scenes must be a non-empty list.")
    scenes: list[RenderScene] = []
    expected_start = 0
    for number, raw_scene in enumerate(raw_scenes, start=1):
        scene = _scene(
            raw_scene,
            expected_number=number,
            expected_start=expected_start,
        )
        scenes.append(scene)
        expected_start = scene.end_seconds
    if expected_start != duration_seconds:
        raise RenderPlanValidationError(
            "The last render scene must end at duration_seconds."
        )
    scene_tuple = tuple(scenes)
    summary = _summary(plan_data["summary"], scene_tuple)
    if summary.total_duration_seconds != duration_seconds:
        raise RenderPlanValidationError(
            "Summary duration must equal render plan duration_seconds."
        )
    return RenderPlan(
        render_plan_version="1.0",
        campaign_id=_string(plan_data["campaign_id"], "campaign_id"),
        format="short_form_vertical",
        width=1080,
        height=1920,
        aspect_ratio="9:16",
        duration_seconds=duration_seconds,
        fps=30,
        background_color="#000000",
        scenes=scene_tuple,
        summary=summary,
    )


def render_plan_to_dict(plan: RenderPlan) -> dict[str, object]:
    """Return a stable JSON-ready representation in dataclass field order."""
    def json_ready(value: object) -> object:
        if isinstance(value, dict):
            return {key: json_ready(item) for key, item in value.items()}
        if isinstance(value, tuple):
            return [json_ready(item) for item in value]
        return value

    return cast(dict[str, object], json_ready(asdict(plan)))
