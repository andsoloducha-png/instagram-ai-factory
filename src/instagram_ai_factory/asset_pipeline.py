"""Materialize video-plan assets into one atomic campaign package update."""

import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from typing import cast

import httpx

from instagram_ai_factory.asset_errors import (
    AssetDownloadError,
    AssetPackageExistsError,
    AssetProviderError,
    AssetSearchError,
    AssetValidationError,
    MissingProductAssetError,
)
from instagram_ai_factory.asset_provider import (
    PRODUCT_IMAGE_EXTENSIONS,
    copy_validated_file,
    create_http_client,
    download_pexels_video,
    local_product_candidates,
    require_pexels_api_key,
    search_pexels_videos,
    select_candidate,
    select_local_product_candidate,
    selection_from_file,
)
from instagram_ai_factory.asset_validation import (
    ASSET_MANIFEST_VERSION,
    asset_manifest_to_dict,
    validate_asset_manifest,
)
from instagram_ai_factory.generator import AFFILIATE_DISCLOSURE
from instagram_ai_factory.models import (
    AssetCandidate,
    AssetManifest,
    AssetManifestSummary,
    AssetProviderName,
    AssetSceneResult,
    AssetSelection,
    AssetStatus,
    Platform,
    VideoPlan,
    VideoScene,
)
from instagram_ai_factory.video_plan import (
    VideoPlanValidationError,
    validate_video_plan,
)

FIXTURE_STOCK_FILENAME = "stock-video.mp4"
ATTRIBUTION_FILENAME = "ATTRIBUTION.md"


def _load_json_object(path: Path, context: str) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise AssetValidationError(f"Could not read campaign {context}.") from error
    except json.JSONDecodeError as error:
        raise AssetValidationError(f"Campaign {context} is not valid JSON.") from error
    if not isinstance(data, dict):
        raise AssetValidationError(f"Campaign {context} must be a JSON object.")
    return cast(dict[str, object], data)


def load_campaign_video_plan(
    campaign_dir: Path,
) -> tuple[Path, str, str, str, VideoPlan, dict[str, object]]:
    """Load and revalidate persisted campaign metadata and video plan."""
    try:
        campaign_path = campaign_dir.resolve(strict=True)
    except OSError as error:
        raise AssetValidationError("Campaign directory does not exist.") from error
    if not campaign_path.is_dir():
        raise AssetValidationError("Campaign path must be a directory.")
    metadata = _load_json_object(campaign_path / "metadata.json", "metadata")
    raw_plan = _load_json_object(campaign_path / "video_plan.json", "video plan")
    campaign_id = metadata.get("campaign_id")
    product_name = metadata.get("product_name")
    affiliate_url = metadata.get("affiliate_url")
    target_platforms = metadata.get("target_platforms")
    if (
        not isinstance(campaign_id, str)
        or not campaign_id.strip()
        or not isinstance(product_name, str)
        or not product_name.strip()
        or not isinstance(affiliate_url, str)
        or not isinstance(target_platforms, list)
        or any(not isinstance(platform, str) for platform in target_platforms)
    ):
        raise AssetValidationError("Campaign metadata lacks required asset context.")
    full_voiceover = raw_plan.get("full_voiceover")
    if not isinstance(full_voiceover, str) or not full_voiceover.strip():
        raise AssetValidationError("Persisted video plan lacks full_voiceover.")
    untrusted_plan = dict(raw_plan)
    del untrusted_plan["full_voiceover"]
    try:
        plan = validate_video_plan(
            untrusted_plan,
            affiliate_url=affiliate_url,
            expected_platforms=cast(tuple[Platform, ...], tuple(target_platforms)),
        )
    except VideoPlanValidationError as error:
        raise AssetValidationError("Campaign video plan is invalid.") from error
    if full_voiceover != plan.full_voiceover:
        raise AssetValidationError(
            "Persisted full_voiceover does not match its scenes."
        )
    return (
        campaign_path,
        campaign_id.strip(),
        product_name.strip(),
        affiliate_url,
        plan,
        metadata,
    )


def _fixture_stock_candidate(scene: VideoScene) -> AssetCandidate:
    return AssetCandidate(
        provider="fixture",
        provider_asset_id="fixture-stock-portrait",
        media_type="video",
        width=1080,
        height=1920,
        duration_seconds=30.0,
        source_page_url=None,
        download_url=None,
        author_name="Offline test fixture",
        author_url=None,
        license_name="Repository test fixture",
        license_url=None,
        suitability_score=100,
        suitability_reasons=(
            "portrait orientation",
            "exact 1080x1920",
            "duration covers the scene",
            f"fixture for query: {scene.asset_search_query}",
        ),
    )


def _ready_result(
    scene: VideoScene,
    *,
    candidates: tuple[AssetCandidate, ...],
    selection: AssetSelection,
) -> AssetSceneResult:
    local_path = (
        Path("assets") / f"scene-{scene.scene_number:02d}" / selection.local_filename
    ).as_posix()
    return AssetSceneResult(
        scene_number=scene.scene_number,
        requested_strategy=scene.asset_strategy,
        search_query=scene.asset_search_query,
        status="ready",
        selected_asset=selection,
        candidates=candidates,
        local_path=local_path,
        deferred_reason=None,
        error_code=None,
        error_message=None,
    )


def _not_ready_result(
    scene: VideoScene,
    *,
    status: str,
    candidates: tuple[AssetCandidate, ...] = (),
    deferred_reason: str | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> AssetSceneResult:
    return AssetSceneResult(
        scene_number=scene.scene_number,
        requested_strategy=scene.asset_strategy,
        search_query=scene.asset_search_query,
        status=cast(AssetStatus, status),
        selected_asset=None,
        candidates=candidates,
        local_path=None,
        deferred_reason=deferred_reason,
        error_code=error_code,
        error_message=error_message,
    )


def _materialize_fixture_stock(
    scene: VideoScene,
    *,
    scene_dir: Path,
    fixture_root: Path,
) -> AssetSceneResult:
    candidate = _fixture_stock_candidate(scene)
    destination = scene_dir / "selected.mp4"
    sha256, size = copy_validated_file(
        fixture_root / FIXTURE_STOCK_FILENAME,
        destination,
        allowed_extensions={".mp4"},
    )
    selection = selection_from_file(
        candidate,
        local_filename=destination.name,
        sha256=sha256,
        file_size_bytes=size,
    )
    return _ready_result(
        scene,
        candidates=(candidate,),
        selection=selection,
    )


def _materialize_pexels_stock(
    scene: VideoScene,
    *,
    scene_dir: Path,
    client: httpx.Client,
    api_key: str,
    max_candidates: int,
    used_provider_asset_ids: frozenset[str],
) -> AssetSceneResult:
    try:
        candidates = search_pexels_videos(
            client,
            api_key=api_key,
            query=scene.asset_search_query,
            scene_duration=scene.duration_seconds,
            max_candidates=max_candidates,
        )
    except AssetSearchError:
        return _not_ready_result(
            scene,
            status="failed",
            error_code="stock_search_failed",
            error_message="Pexels stock search failed.",
        )
    candidate = select_candidate(
        candidates,
        used_provider_asset_ids=used_provider_asset_ids,
    )
    if candidate is None:
        return _not_ready_result(
            scene,
            status="missing",
            candidates=candidates,
            error_code="stock_not_found",
            error_message="No suitable stock video candidate was found.",
        )
    if candidate.download_url is None:
        return _not_ready_result(
            scene,
            status="failed",
            candidates=candidates,
            error_code="stock_download_unavailable",
            error_message="Selected stock video has no safe download URL.",
        )
    destination = scene_dir / "selected.mp4"
    try:
        sha256, size = download_pexels_video(
            client,
            download_url=candidate.download_url,
            destination=destination,
        )
    except AssetDownloadError:
        return _not_ready_result(
            scene,
            status="failed",
            candidates=candidates,
            error_code="stock_download_failed",
            error_message="Selected stock video could not be downloaded safely.",
        )
    selection = selection_from_file(
        candidate,
        local_filename=destination.name,
        sha256=sha256,
        file_size_bytes=size,
    )
    return _ready_result(
        scene,
        candidates=candidates,
        selection=selection,
    )


def _materialize_product_image(
    scene: VideoScene,
    *,
    scene_dir: Path,
    product_assets: Path | None,
    product_name: str,
) -> AssetSceneResult:
    candidate_pairs = local_product_candidates(
        product_assets,
        product_name=product_name,
    )
    candidates = tuple(candidate for candidate, _ in candidate_pairs)
    selected = select_local_product_candidate(candidate_pairs)
    if selected is None:
        return _not_ready_result(
            scene,
            status="missing",
            candidates=candidates,
            error_code="product_asset_missing",
            error_message="No valid local product image was found.",
        )
    candidate, source = selected
    suffix = source.suffix.casefold()
    if suffix == ".jpeg":
        suffix = ".jpg"
    destination = scene_dir / f"selected{suffix}"
    sha256, size = copy_validated_file(
        source,
        destination,
        allowed_extensions=PRODUCT_IMAGE_EXTENSIONS,
    )
    selection = selection_from_file(
        candidate,
        local_filename=destination.name,
        sha256=sha256,
        file_size_bytes=size,
    )
    return _ready_result(
        scene,
        candidates=candidates,
        selection=selection,
    )


def _materialize_text_animation(
    scene: VideoScene,
    *,
    scene_dir: Path,
    plan: VideoPlan,
) -> AssetSceneResult:
    descriptor = {
        "scene_number": scene.scene_number,
        "duration_seconds": scene.duration_seconds,
        "text": scene.on_screen_text,
        "text_position": scene.text_position,
        "transition": scene.transition,
        "width": plan.width,
        "height": plan.height,
        "safe_zone": scene.safe_zone,
    }
    serialized = json.dumps(
        descriptor,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"
    destination = scene_dir / "text_animation.json"
    encoded = serialized.encode("utf-8")
    destination.write_bytes(encoded)
    candidate = AssetCandidate(
        provider="fixture",
        provider_asset_id=f"text-animation-scene-{scene.scene_number:02d}",
        media_type="generated_descriptor",
        width=plan.width,
        height=plan.height,
        duration_seconds=float(scene.duration_seconds),
        source_page_url=None,
        download_url=None,
        author_name=None,
        author_url=None,
        license_name="Application-generated descriptor",
        license_url=None,
        suitability_score=100,
        suitability_reasons=("renderer-owned text animation descriptor",),
    )
    selection = selection_from_file(
        candidate,
        local_filename=destination.name,
        sha256=hashlib.sha256(encoded).hexdigest(),
        file_size_bytes=len(encoded),
    )
    return _ready_result(
        scene,
        candidates=(candidate,),
        selection=selection,
    )


def _materialize_scene(
    scene: VideoScene,
    *,
    assets_root: Path,
    plan: VideoPlan,
    provider: AssetProviderName,
    product_assets: Path | None,
    product_name: str,
    fixture_root: Path,
    client: httpx.Client | None,
    api_key: str | None,
    max_candidates: int,
    used_stock_asset_ids: frozenset[str],
) -> AssetSceneResult:
    scene_dir = assets_root / f"scene-{scene.scene_number:02d}"
    scene_dir.mkdir(parents=True)
    if scene.asset_strategy == "stock_video":
        if provider == "fixture":
            return _materialize_fixture_stock(
                scene,
                scene_dir=scene_dir,
                fixture_root=fixture_root,
            )
        if client is None or api_key is None:
            raise AssetProviderError("Pexels client is not configured.")
        return _materialize_pexels_stock(
            scene,
            scene_dir=scene_dir,
            client=client,
            api_key=api_key,
            max_candidates=max_candidates,
            used_provider_asset_ids=used_stock_asset_ids,
        )
    if scene.asset_strategy == "product_image":
        return _materialize_product_image(
            scene,
            scene_dir=scene_dir,
            product_assets=product_assets,
            product_name=product_name,
        )
    if scene.asset_strategy == "text_animation":
        return _materialize_text_animation(scene, scene_dir=scene_dir, plan=plan)
    deferred_reason = (
        "AI image generation is not available in the asset pipeline MVP."
        if scene.asset_strategy == "generated_image"
        else "Automatic screen recording is not available in the asset pipeline MVP."
    )
    return _not_ready_result(
        scene,
        status="deferred",
        deferred_reason=deferred_reason,
    )


def _summary(scenes: tuple[AssetSceneResult, ...]) -> AssetManifestSummary:
    ready = sum(scene.status == "ready" for scene in scenes)
    deferred = sum(scene.status == "deferred" for scene in scenes)
    missing = sum(scene.status == "missing" for scene in scenes)
    failed = sum(scene.status == "failed" for scene in scenes)
    return AssetManifestSummary(
        total_scenes=len(scenes),
        ready_scenes=ready,
        deferred_scenes=deferred,
        missing_scenes=missing,
        failed_scenes=failed,
        all_required_ready=ready == len(scenes),
    )


def _attribution(manifest: AssetManifest) -> str:
    lines = [
        "# Asset attribution",
        "",
        "Selected materials for this campaign:",
        "",
    ]
    for scene in manifest.scenes:
        selection = scene.selected_asset
        if selection is None:
            continue
        if selection.provider == "pexels":
            author = selection.author_name or "Unknown creator"
            source = selection.source_page_url or "https://www.pexels.com"
            lines.append(
                f"- Scene {scene.scene_number}: {author} — {source} — Pexels License."
            )
        elif selection.provider == "local":
            lines.append(
                f"- Scene {scene.scene_number}: product image supplied locally "
                "by the user."
            )
        else:
            lines.append(
                f"- Scene {scene.scene_number}: offline repository fixture or "
                "application-generated descriptor."
            )
    lines.extend(
        [
            "",
            "Stock footage does not imply that any depicted person uses, endorses,",
            "or achieved results from the advertised product.",
            "",
            "Pexels: https://www.pexels.com",
        ]
    )
    return "\n".join(lines) + "\n"


def _metadata_with_assets(
    metadata: dict[str, object], manifest: AssetManifest
) -> dict[str, object]:
    summary = manifest.summary
    return {
        **metadata,
        "asset_provider": manifest.provider,
        "asset_manifest_version": manifest.manifest_version,
        "asset_total_scenes": summary.total_scenes,
        "asset_ready_scenes": summary.ready_scenes,
        "asset_deferred_scenes": summary.deferred_scenes,
        "asset_missing_scenes": summary.missing_scenes,
        "asset_failed_scenes": summary.failed_scenes,
        "assets_complete": summary.all_required_ready,
    }


def _replace_campaign_atomically(original: Path, staged: Path) -> None:
    backup = Path(
        tempfile.mkdtemp(prefix=f".{original.name}-asset-backup-", dir=original.parent)
    )
    backup.rmdir()
    original.replace(backup)
    try:
        staged.replace(original)
    except OSError:
        backup.replace(original)
        raise
    shutil.rmtree(backup)


def prepare_assets(
    campaign_dir: Path,
    *,
    provider: AssetProviderName = "fixture",
    product_assets: Path | None = None,
    overwrite: bool = False,
    require_all_assets: bool = False,
    max_candidates: int = 5,
    http_client: httpx.Client | None = None,
    fixture_root: Path = Path("tests/fixtures"),
) -> Path:
    """Prepare, validate and atomically persist one campaign asset package."""
    if provider not in ("fixture", "pexels"):
        raise AssetValidationError("Unsupported asset provider.")
    if not 1 <= max_candidates <= 20:
        raise AssetValidationError("max_candidates must be from 1 to 20.")
    (
        campaign_path,
        campaign_id,
        product_name,
        affiliate_url,
        plan,
        metadata,
    ) = load_campaign_video_plan(campaign_dir)
    if (
        (campaign_path / "asset_manifest.json").exists()
        or (campaign_path / "assets").exists()
    ) and not overwrite:
        raise AssetPackageExistsError(
            "Asset package already exists. Use --overwrite to replace it."
        )
    api_key = require_pexels_api_key() if provider == "pexels" else None
    owns_client = provider == "pexels" and http_client is None
    client = http_client
    if owns_client:
        client = create_http_client()

    staged = Path(
        tempfile.mkdtemp(prefix=f".{campaign_id}-assets-", dir=campaign_path.parent)
    )
    try:
        shutil.copytree(campaign_path, staged, dirs_exist_ok=True)
        staged_assets = staged / "assets"
        if staged_assets.exists():
            shutil.rmtree(staged_assets)
        staged_assets.mkdir()
        staged_manifest = staged / "asset_manifest.json"
        staged_manifest.unlink(missing_ok=True)

        scene_results_list: list[AssetSceneResult] = []
        used_stock_asset_ids: set[str] = set()
        for scene in plan.scenes:
            scene_result = _materialize_scene(
                scene,
                assets_root=staged_assets,
                plan=plan,
                provider=provider,
                product_assets=product_assets,
                product_name=product_name,
                fixture_root=fixture_root,
                client=client,
                api_key=api_key,
                max_candidates=max_candidates,
                used_stock_asset_ids=frozenset(used_stock_asset_ids),
            )
            scene_results_list.append(scene_result)
            selection = scene_result.selected_asset
            if (
                scene.asset_strategy == "stock_video"
                and selection is not None
                and selection.provider == "pexels"
            ):
                used_stock_asset_ids.add(selection.provider_asset_id)
        scene_results = tuple(scene_results_list)
        summary = _summary(scene_results)
        if require_all_assets and not summary.all_required_ready:
            if any(scene.status == "missing" for scene in scene_results):
                raise MissingProductAssetError(
                    "Required local or stock assets are missing."
                )
            raise AssetValidationError(
                "Deferred or failed scenes prevent a complete asset package."
            )
        manifest = AssetManifest(
            manifest_version=ASSET_MANIFEST_VERSION,
            campaign_id=campaign_id,
            provider=provider,
            created_for_video_plan_format=plan.format,
            scenes=scene_results,
            summary=summary,
        )
        manifest_data = asset_manifest_to_dict(manifest)
        validate_asset_manifest(manifest_data)
        serialized_manifest = json.dumps(
            manifest_data,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        ) + "\n"
        if affiliate_url in serialized_manifest or (
            AFFILIATE_DISCLOSURE.casefold() in serialized_manifest.casefold()
        ):
            raise AssetValidationError(
                "Asset manifest contains application-managed affiliate values."
            )
        staged_manifest.write_text(serialized_manifest, encoding="utf-8")
        (staged_assets / ATTRIBUTION_FILENAME).write_text(
            _attribution(manifest), encoding="utf-8"
        )
        updated_metadata = _metadata_with_assets(metadata, manifest)
        (staged / "metadata.json").write_text(
            json.dumps(
                updated_metadata,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        _replace_campaign_atomically(campaign_path, staged)
        return campaign_path / "asset_manifest.json"
    except BaseException:
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)
        raise
    finally:
        if owns_client and client is not None:
            client.close()
