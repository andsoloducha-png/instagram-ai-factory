"""Build a deterministic render plan from video and materialized asset plans."""

import hashlib
import json
import tempfile
from pathlib import Path, PurePosixPath
from typing import cast

from instagram_ai_factory.asset_errors import AssetValidationError
from instagram_ai_factory.asset_pipeline import load_campaign_video_plan
from instagram_ai_factory.asset_validation import validate_asset_manifest
from instagram_ai_factory.models import (
    AssetManifest,
    AssetSceneResult,
    FitMode,
    RenderPlan,
    RenderPlanSummary,
    RenderScene,
    RenderSourceMediaType,
    TrimMode,
    VideoPlan,
    VideoScene,
)
from instagram_ai_factory.render_errors import (
    RenderAssetIntegrityError,
    RenderAssetMismatchError,
    RenderPlanExistsError,
    RenderPlanValidationError,
)
from instagram_ai_factory.render_validation import (
    RENDER_ASPECT_RATIO,
    RENDER_BACKGROUND_COLOR,
    RENDER_FORMAT,
    RENDER_FPS,
    RENDER_HEIGHT,
    RENDER_PLAN_VERSION,
    RENDER_WIDTH,
    render_plan_to_dict,
    validate_render_plan,
)

RENDER_PLAN_FILENAME = "render_plan.json"


def _load_json_object(path: Path, context: str) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise RenderPlanValidationError(
            f"Could not read campaign {context}."
        ) from error
    except json.JSONDecodeError as error:
        raise RenderPlanValidationError(
            f"Campaign {context} is not valid JSON."
        ) from error
    if not isinstance(data, dict):
        raise RenderPlanValidationError(
            f"Campaign {context} must be a JSON object."
        )
    return cast(dict[str, object], data)


def _load_inputs(
    campaign_dir: Path,
) -> tuple[Path, str, VideoPlan, AssetManifest]:
    try:
        campaign_path, campaign_id, _, _, video_plan, _ = load_campaign_video_plan(
            campaign_dir
        )
        manifest = validate_asset_manifest(
            _load_json_object(campaign_path / "asset_manifest.json", "asset manifest")
        )
    except AssetValidationError as error:
        raise RenderPlanValidationError(
            "Campaign video or asset plan is invalid."
        ) from error
    if manifest.campaign_id != campaign_id:
        raise RenderAssetMismatchError(
            "Campaign ID differs between metadata and asset manifest."
        )
    if manifest.created_for_video_plan_format != video_plan.format:
        raise RenderAssetMismatchError(
            "Video-plan and asset-manifest formats do not match."
        )
    video_numbers = [scene.scene_number for scene in video_plan.scenes]
    asset_numbers = [scene.scene_number for scene in manifest.scenes]
    if asset_numbers != video_numbers:
        raise RenderAssetMismatchError(
            "Every video scene must have exactly one matching asset result."
        )
    return campaign_path, campaign_id, video_plan, manifest


def _digest_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(64 * 1024), b""):
                size += len(chunk)
                digest.update(chunk)
    except OSError as error:
        raise RenderAssetIntegrityError(
            "A selected render asset could not be read."
        ) from error
    return digest.hexdigest(), size


def _verified_source_path(
    campaign_path: Path,
    asset_scene: AssetSceneResult,
) -> tuple[str, str]:
    selection = asset_scene.selected_asset
    if selection is None or asset_scene.local_path is None:
        raise RenderAssetMismatchError(
            "A ready asset scene requires a selection and local path."
        )
    relative = PurePosixPath(asset_scene.local_path)
    if relative.name != selection.local_filename:
        raise RenderAssetMismatchError(
            "Selected asset filename differs from its local path."
        )
    try:
        campaign_root = campaign_path.resolve(strict=True)
        source = campaign_root.joinpath(*relative.parts).resolve(strict=True)
    except OSError as error:
        raise RenderAssetIntegrityError(
            "A selected render asset file does not exist."
        ) from error
    if not source.is_relative_to(campaign_root) or not source.is_file():
        raise RenderAssetIntegrityError(
            "A selected render asset must stay inside the campaign directory."
        )
    digest, size = _digest_file(source)
    if size <= 0:
        raise RenderAssetIntegrityError("A selected render asset file is empty.")
    if size != selection.file_size_bytes:
        raise RenderAssetIntegrityError(
            "A selected render asset file size does not match its manifest."
        )
    if digest != selection.sha256:
        raise RenderAssetIntegrityError(
            "A selected render asset SHA-256 does not match its manifest."
        )
    return relative.as_posix(), digest


def _media_modes(
    asset_scene: AssetSceneResult,
    scene_duration: int,
) -> tuple[RenderSourceMediaType, FitMode, TrimMode]:
    selection = asset_scene.selected_asset
    if selection is None:
        raise RenderAssetMismatchError("Ready asset scene has no selected asset.")
    media_type = selection.media_type
    if media_type == "video":
        source_duration = selection.original_duration_seconds
        if source_duration is None:
            raise RenderAssetMismatchError(
                "Selected video asset lacks its original duration."
            )
        trim_mode: TrimMode = (
            "trim" if source_duration >= scene_duration else "loop"
        )
        return "video", "cover", trim_mode
    if media_type == "image":
        return "image", "contain", "hold"
    return "generated_descriptor", "contain", "generated"


def _notes(
    media_type: RenderSourceMediaType,
    trim_mode: TrimMode,
    *,
    safe_zone: bool,
) -> tuple[str, ...]:
    if media_type == "video":
        notes = ["Scale and crop to 1080x1920 using cover."]
        notes.append(
            "Trim source to scene duration."
            if trim_mode == "trim"
            else "Loop source until scene duration is reached."
        )
    elif media_type == "image":
        notes = [
            "Display image for full scene duration.",
            "Preserve full product visibility using contain.",
        ]
    elif media_type == "generated_descriptor":
        notes = ["Generate text animation from descriptor during rendering."]
    else:
        notes = ["Scene cannot be rendered until an asset is available."]
    if safe_zone:
        notes.append(
            "Keep important text and product inside platform safe zones."
        )
    return tuple(notes)


def _render_scene(
    campaign_path: Path,
    video_scene: VideoScene,
    asset_scene: AssetSceneResult,
) -> RenderScene:
    if asset_scene.requested_strategy != video_scene.asset_strategy:
        raise RenderAssetMismatchError(
            "Asset strategy differs between video plan and asset manifest."
        )
    end_seconds = video_scene.start_seconds + video_scene.duration_seconds
    if asset_scene.status != "ready":
        media_type: RenderSourceMediaType = "none"
        return RenderScene(
            scene_number=video_scene.scene_number,
            start_seconds=video_scene.start_seconds,
            duration_seconds=video_scene.duration_seconds,
            end_seconds=end_seconds,
            source_status="not_renderable",
            source_media_type=media_type,
            source_path=None,
            source_sha256=None,
            asset_strategy=video_scene.asset_strategy,
            fit_mode="contain",
            trim_mode="none",
            on_screen_text=video_scene.on_screen_text,
            text_position=video_scene.text_position,
            transition=video_scene.transition,
            safe_zone=video_scene.safe_zone,
            voiceover=video_scene.voiceover,
            render_notes=_notes(media_type, "none", safe_zone=video_scene.safe_zone),
        )
    source_path, source_sha256 = _verified_source_path(campaign_path, asset_scene)
    media_type, fit_mode, trim_mode = _media_modes(
        asset_scene,
        video_scene.duration_seconds,
    )
    return RenderScene(
        scene_number=video_scene.scene_number,
        start_seconds=video_scene.start_seconds,
        duration_seconds=video_scene.duration_seconds,
        end_seconds=end_seconds,
        source_status="ready",
        source_media_type=media_type,
        source_path=source_path,
        source_sha256=source_sha256,
        asset_strategy=video_scene.asset_strategy,
        fit_mode=fit_mode,
        trim_mode=trim_mode,
        on_screen_text=video_scene.on_screen_text,
        text_position=video_scene.text_position,
        transition=video_scene.transition,
        safe_zone=video_scene.safe_zone,
        voiceover=video_scene.voiceover,
        render_notes=_notes(media_type, trim_mode, safe_zone=video_scene.safe_zone),
    )


def _build_plan(
    campaign_path: Path,
    campaign_id: str,
    video_plan: VideoPlan,
    manifest: AssetManifest,
) -> RenderPlan:
    scenes = tuple(
        _render_scene(campaign_path, video_scene, asset_scene)
        for video_scene, asset_scene in zip(
            video_plan.scenes,
            manifest.scenes,
            strict=True,
        )
    )
    renderable = sum(scene.source_status == "ready" for scene in scenes)
    summary = RenderPlanSummary(
        total_scenes=len(scenes),
        renderable_scenes=renderable,
        not_renderable_scenes=len(scenes) - renderable,
        all_scenes_renderable=renderable == len(scenes),
        total_duration_seconds=video_plan.duration_seconds,
    )
    plan = RenderPlan(
        render_plan_version=RENDER_PLAN_VERSION,
        campaign_id=campaign_id,
        format=RENDER_FORMAT,
        width=RENDER_WIDTH,
        height=RENDER_HEIGHT,
        aspect_ratio=RENDER_ASPECT_RATIO,
        duration_seconds=video_plan.duration_seconds,
        fps=RENDER_FPS,
        background_color=RENDER_BACKGROUND_COLOR,
        scenes=scenes,
        summary=summary,
    )
    return validate_render_plan(render_plan_to_dict(plan))


def _write_render_plan(
    campaign_path: Path,
    plan: RenderPlan,
    *,
    overwrite: bool,
) -> Path:
    destination = campaign_path / RENDER_PLAN_FILENAME
    if destination.exists() and not overwrite:
        raise RenderPlanExistsError(
            "render_plan.json already exists. Use --overwrite to replace it."
        )
    serialized = json.dumps(
        render_plan_to_dict(plan),
        ensure_ascii=False,
        indent=2,
    ) + "\n"
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            delete=False,
            dir=campaign_path,
            prefix=".render-plan-",
            suffix=".json",
        ) as temporary:
            temporary.write(serialized)
            temporary_path = Path(temporary.name)
        if destination.exists() and not overwrite:
            raise RenderPlanExistsError(
                "render_plan.json already exists. Use --overwrite to replace it."
            )
        temporary_path.replace(destination)
        temporary_path = None
        return destination
    except OSError as error:
        raise RenderPlanValidationError(
            "Could not write render_plan.json atomically."
        ) from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def build_render_plan(
    campaign_dir: Path,
    *,
    overwrite: bool = False,
    require_all_assets: bool = True,
) -> Path:
    """Join validated campaign inputs and atomically persist render_plan.json."""
    destination = campaign_dir / RENDER_PLAN_FILENAME
    if destination.exists() and not overwrite:
        raise RenderPlanExistsError(
            "render_plan.json already exists. Use --overwrite to replace it."
        )
    campaign_path, campaign_id, video_plan, manifest = _load_inputs(campaign_dir)
    plan = _build_plan(campaign_path, campaign_id, video_plan, manifest)
    if require_all_assets and not plan.summary.all_scenes_renderable:
        raise RenderAssetMismatchError(
            "Every scene must have a ready asset when --require-all-assets is enabled."
        )
    return _write_render_plan(campaign_path, plan, overwrite=overwrite)
