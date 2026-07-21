"""Strict validation for persisted asset manifests."""

import re
from dataclasses import asdict, fields
from pathlib import PurePosixPath
from typing import cast
from urllib.parse import urlsplit

from instagram_ai_factory.asset_errors import AssetValidationError
from instagram_ai_factory.models import (
    AssetCandidate,
    AssetCandidateProvider,
    AssetManifest,
    AssetManifestSummary,
    AssetMediaType,
    AssetProviderName,
    AssetSceneResult,
    AssetSelection,
    AssetStatus,
    AssetStrategy,
)

ASSET_MANIFEST_VERSION = "1.0"
ASSET_PROVIDERS = {"fixture", "pexels"}
CANDIDATE_PROVIDERS = {"fixture", "pexels", "local"}
ASSET_STATUSES = {"ready", "deferred", "missing", "failed"}
MEDIA_TYPES = {"video", "image", "generated_descriptor"}
ASSET_STRATEGIES = {
    "stock_video",
    "product_image",
    "screen_recording",
    "generated_image",
    "text_animation",
}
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
    raise AssetValidationError(
        f"Invalid {context} fields ({'; '.join(details)})."
    )


def _string(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AssetValidationError(
            f"Asset field '{field_name}' must be a non-empty string."
        )
    return value.strip()


def _optional_string(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    return _string(value, field_name)


def _integer(value: object, field_name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise AssetValidationError(
            f"Asset field '{field_name}' must be an integer >= {minimum}."
        )
    return value


def _optional_positive_integer(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    return _integer(value, field_name, minimum=1)


def _optional_positive_number(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise AssetValidationError(
            f"Asset field '{field_name}' must be a positive number or null."
        )
    return float(value)


def _https_url(value: object, field_name: str) -> str | None:
    url = _optional_string(value, field_name)
    if url is None:
        return None
    if any(character.isspace() for character in url):
        raise AssetValidationError(f"Asset field '{field_name}' has an invalid URL.")
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        parsed.port
    except ValueError as error:
        raise AssetValidationError(
            f"Asset field '{field_name}' has an invalid URL."
        ) from error
    if parsed.scheme != "https" or not hostname or parsed.username or parsed.password:
        raise AssetValidationError(f"Asset field '{field_name}' must use HTTPS.")
    return url


def _relative_path(value: object, scene_number: int) -> str | None:
    path_value = _optional_string(value, "local_path")
    if path_value is None:
        return None
    if "\\" in path_value:
        raise AssetValidationError("Asset local_path must use forward slashes.")
    path = PurePosixPath(path_value)
    expected_parent = PurePosixPath("assets") / f"scene-{scene_number:02d}"
    if path.is_absolute() or ".." in path.parts or path.parent != expected_parent:
        raise AssetValidationError(
            "Asset local_path must stay inside its campaign scene directory."
        )
    return path.as_posix()


def _candidate(data: object) -> AssetCandidate:
    if not isinstance(data, dict):
        raise AssetValidationError("Every asset candidate must be an object.")
    candidate_data = cast(dict[str, object], data)
    _exact_keys(
        candidate_data,
        {field.name for field in fields(AssetCandidate)},
        "asset candidate",
    )
    provider = candidate_data["provider"]
    media_type = candidate_data["media_type"]
    if provider not in CANDIDATE_PROVIDERS:
        raise AssetValidationError("Unsupported asset candidate provider.")
    if media_type not in MEDIA_TYPES:
        raise AssetValidationError("Unsupported asset candidate media_type.")
    score = _integer(
        candidate_data["suitability_score"], "suitability_score", minimum=0
    )
    if score > 100:
        raise AssetValidationError("suitability_score must be from 0 to 100.")
    reasons_data = candidate_data["suitability_reasons"]
    if not isinstance(reasons_data, list) or not reasons_data:
        raise AssetValidationError(
            "suitability_reasons must be a non-empty list."
        )
    reasons = tuple(_string(reason, "suitability_reasons") for reason in reasons_data)
    return AssetCandidate(
        provider=cast(AssetCandidateProvider, provider),
        provider_asset_id=_string(
            candidate_data["provider_asset_id"], "provider_asset_id"
        ),
        media_type=cast(AssetMediaType, media_type),
        width=_optional_positive_integer(candidate_data["width"], "width"),
        height=_optional_positive_integer(candidate_data["height"], "height"),
        duration_seconds=_optional_positive_number(
            candidate_data["duration_seconds"], "duration_seconds"
        ),
        source_page_url=_https_url(
            candidate_data["source_page_url"], "source_page_url"
        ),
        download_url=_https_url(candidate_data["download_url"], "download_url"),
        author_name=_optional_string(candidate_data["author_name"], "author_name"),
        author_url=_https_url(candidate_data["author_url"], "author_url"),
        license_name=_string(candidate_data["license_name"], "license_name"),
        license_url=_https_url(candidate_data["license_url"], "license_url"),
        suitability_score=score,
        suitability_reasons=reasons,
    )


def _selection(data: object) -> AssetSelection | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise AssetValidationError("selected_asset must be an object or null.")
    selection_data = cast(dict[str, object], data)
    _exact_keys(
        selection_data,
        {field.name for field in fields(AssetSelection)},
        "asset selection",
    )
    provider = selection_data["provider"]
    media_type = selection_data["media_type"]
    if provider not in CANDIDATE_PROVIDERS:
        raise AssetValidationError("Unsupported selected asset provider.")
    if media_type not in MEDIA_TYPES:
        raise AssetValidationError("Unsupported selected asset media_type.")
    local_filename = _string(selection_data["local_filename"], "local_filename")
    if PurePosixPath(local_filename).name != local_filename or "\\" in local_filename:
        raise AssetValidationError("local_filename must not contain a path.")
    sha256 = _string(selection_data["sha256"], "sha256")
    if SHA256_PATTERN.fullmatch(sha256) is None:
        raise AssetValidationError("sha256 must be a lowercase SHA-256 digest.")
    return AssetSelection(
        provider=cast(AssetCandidateProvider, provider),
        provider_asset_id=_string(
            selection_data["provider_asset_id"], "provider_asset_id"
        ),
        media_type=cast(AssetMediaType, media_type),
        source_page_url=_https_url(
            selection_data["source_page_url"], "source_page_url"
        ),
        author_name=_optional_string(selection_data["author_name"], "author_name"),
        license_name=_string(selection_data["license_name"], "license_name"),
        original_width=_optional_positive_integer(
            selection_data["original_width"], "original_width"
        ),
        original_height=_optional_positive_integer(
            selection_data["original_height"], "original_height"
        ),
        original_duration_seconds=_optional_positive_number(
            selection_data["original_duration_seconds"],
            "original_duration_seconds",
        ),
        local_filename=local_filename,
        sha256=sha256,
        file_size_bytes=_integer(
            selection_data["file_size_bytes"], "file_size_bytes", minimum=1
        ),
    )


def _scene(data: object, expected_number: int) -> AssetSceneResult:
    if not isinstance(data, dict):
        raise AssetValidationError("Every asset scene result must be an object.")
    scene_data = cast(dict[str, object], data)
    _exact_keys(
        scene_data,
        {field.name for field in fields(AssetSceneResult)},
        "asset scene result",
    )
    scene_number = _integer(scene_data["scene_number"], "scene_number", minimum=1)
    if scene_number != expected_number:
        raise AssetValidationError("Asset scene numbers must be consecutive from 1.")
    strategy = scene_data["requested_strategy"]
    status = scene_data["status"]
    if strategy not in ASSET_STRATEGIES:
        raise AssetValidationError("Unsupported requested_strategy.")
    if status not in ASSET_STATUSES:
        raise AssetValidationError("Unsupported asset scene status.")
    candidates_data = scene_data["candidates"]
    if not isinstance(candidates_data, list):
        raise AssetValidationError("Asset candidates must be a list.")
    selection = _selection(scene_data["selected_asset"])
    local_path = _relative_path(scene_data["local_path"], scene_number)
    deferred_reason = _optional_string(
        scene_data["deferred_reason"], "deferred_reason"
    )
    if status == "ready" and (selection is None or local_path is None):
        raise AssetValidationError("Ready asset scenes require a selection and path.")
    if status != "ready" and (selection is not None or local_path is not None):
        raise AssetValidationError("Non-ready asset scenes cannot select a local file.")
    if status == "deferred" and deferred_reason is None:
        raise AssetValidationError("Deferred scenes require deferred_reason.")
    if status != "deferred" and deferred_reason is not None:
        raise AssetValidationError("Only deferred scenes may have deferred_reason.")
    error_code = _optional_string(scene_data["error_code"], "error_code")
    error_message = _optional_string(scene_data["error_message"], "error_message")
    if status in {"missing", "failed"} and (
        error_code is None or error_message is None
    ):
        raise AssetValidationError(
            "Missing and failed scenes require an error code and message."
        )
    if status in {"ready", "deferred"} and (
        error_code is not None or error_message is not None
    ):
        raise AssetValidationError(
            "Ready and deferred scenes cannot contain asset errors."
        )
    return AssetSceneResult(
        scene_number=scene_number,
        requested_strategy=cast(AssetStrategy, strategy),
        search_query=_string(scene_data["search_query"], "search_query"),
        status=cast(AssetStatus, status),
        selected_asset=selection,
        candidates=tuple(_candidate(candidate) for candidate in candidates_data),
        local_path=local_path,
        deferred_reason=deferred_reason,
        error_code=error_code,
        error_message=error_message,
    )


def _summary(
    data: object, scenes: tuple[AssetSceneResult, ...]
) -> AssetManifestSummary:
    if not isinstance(data, dict):
        raise AssetValidationError("Asset manifest summary must be an object.")
    summary_data = cast(dict[str, object], data)
    _exact_keys(
        summary_data,
        {field.name for field in fields(AssetManifestSummary)},
        "asset manifest summary",
    )
    values = {
        name: _integer(summary_data[name], name, minimum=0)
        for name in (
            "total_scenes",
            "ready_scenes",
            "deferred_scenes",
            "missing_scenes",
            "failed_scenes",
        )
    }
    all_ready = summary_data["all_required_ready"]
    if not isinstance(all_ready, bool):
        raise AssetValidationError("all_required_ready must be a boolean.")
    expected = {
        "total_scenes": len(scenes),
        "ready_scenes": sum(scene.status == "ready" for scene in scenes),
        "deferred_scenes": sum(scene.status == "deferred" for scene in scenes),
        "missing_scenes": sum(scene.status == "missing" for scene in scenes),
        "failed_scenes": sum(scene.status == "failed" for scene in scenes),
    }
    if values != expected or all_ready != (expected["ready_scenes"] == len(scenes)):
        raise AssetValidationError(
            "Asset manifest summary is inconsistent with scenes."
        )
    return AssetManifestSummary(**values, all_required_ready=all_ready)


def validate_asset_manifest(data: object) -> AssetManifest:
    """Validate a manifest independently from the code that generated it."""
    if not isinstance(data, dict):
        raise AssetValidationError("Asset manifest must be an object.")
    manifest_data = cast(dict[str, object], data)
    _exact_keys(
        manifest_data,
        {field.name for field in fields(AssetManifest)},
        "asset manifest",
    )
    if manifest_data["manifest_version"] != ASSET_MANIFEST_VERSION:
        raise AssetValidationError("Unsupported asset manifest version.")
    provider = manifest_data["provider"]
    if provider not in ASSET_PROVIDERS:
        raise AssetValidationError("Unsupported asset manifest provider.")
    if manifest_data["created_for_video_plan_format"] != "short_form_vertical":
        raise AssetValidationError("Asset manifest requires short_form_vertical.")
    scenes_data = manifest_data["scenes"]
    if not isinstance(scenes_data, list) or not scenes_data:
        raise AssetValidationError("Asset manifest scenes must be a non-empty list.")
    scenes = tuple(
        _scene(scene, expected_number)
        for expected_number, scene in enumerate(scenes_data, start=1)
    )
    summary = _summary(manifest_data["summary"], scenes)
    return AssetManifest(
        manifest_version=ASSET_MANIFEST_VERSION,
        campaign_id=_string(manifest_data["campaign_id"], "campaign_id"),
        provider=cast(AssetProviderName, provider),
        created_for_video_plan_format="short_form_vertical",
        scenes=scenes,
        summary=summary,
    )


def asset_manifest_to_dict(manifest: AssetManifest) -> dict[str, object]:
    """Return the stable JSON-ready representation of a validated manifest."""
    def json_ready(value: object) -> object:
        if isinstance(value, dict):
            return {key: json_ready(item) for key, item in value.items()}
        if isinstance(value, tuple):
            return [json_ready(item) for item in value]
        return value

    return cast(dict[str, object], json_ready(asdict(manifest)))
