"""End-to-end offline tests for atomic campaign asset materialization."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import httpx
import pytest

from instagram_ai_factory.asset_errors import (
    AssetPackageExistsError,
    AssetValidationError,
    MissingPexelsApiKeyError,
    MissingProductAssetError,
)
from instagram_ai_factory.asset_pipeline import prepare_assets
from instagram_ai_factory.asset_validation import (
    ASSET_MANIFEST_VERSION,
    validate_asset_manifest,
)
from instagram_ai_factory.generator import AFFILIATE_DISCLOSURE
from instagram_ai_factory.main import main
from instagram_ai_factory.pipeline import run_campaign_pipeline

FIXTURE_ROOT = Path("tests/fixtures").resolve()
PRODUCT_ASSETS = FIXTURE_ROOT / "product-assets" / "planer-skupienia"
PEXELS_DOWNLOAD_URL = "https://videos.pexels.com/video-files/123/selected.mp4"


def create_campaign(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> Path:
    """Create a real template/template campaign as asset-pipeline input."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    brief_path = tmp_path / "brief.json"
    research_path = tmp_path / "research.json"
    brief_path.write_text(json.dumps(brief_data), encoding="utf-8")
    research_path.write_text(json.dumps(research_data), encoding="utf-8")
    return run_campaign_pipeline(
        research_path,
        brief_path,
        tmp_path / "output",
    )


def load_manifest(campaign_path: Path) -> dict[str, object]:
    """Read the persisted JSON manifest."""
    return json.loads(
        (campaign_path / "asset_manifest.json").read_text(encoding="utf-8")
    )


def asset_tree(campaign_path: Path) -> dict[str, bytes]:
    """Capture relative asset files for overwrite-safety assertions."""
    return {
        path.relative_to(campaign_path).as_posix(): path.read_bytes()
        for path in (campaign_path / "assets").rglob("*")
        if path.is_file()
    }


def mocked_pexels_payload() -> dict[str, object]:
    """Return one safe portrait stock candidate for integration tests."""
    return {
        "videos": [
            {
                "id": 123,
                "width": 1080,
                "height": 1920,
                "url": "https://www.pexels.com/video/123/",
                "duration": 20,
                "user": {
                    "id": 7,
                    "name": "Fixture Author",
                    "url": "https://www.pexels.com/@fixture-author",
                },
                "video_files": [
                    {
                        "id": 11,
                        "quality": "hd",
                        "file_type": "video/mp4",
                        "width": 1080,
                        "height": 1920,
                        "link": PEXELS_DOWNLOAD_URL,
                    }
                ],
            }
        ]
    }


def test_fixture_provider_materializes_complete_campaign(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Fixture stock, local products and text descriptors should all be ready."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    unchanged_files = {
        name: (campaign_path / name).read_bytes()
        for name in (
            "research.json",
            "idea.md",
            "script.md",
            "caption.md",
            "video_plan.json",
        )
    }

    manifest_path = prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    manifest_data = load_manifest(campaign_path)
    manifest = validate_asset_manifest(manifest_data)

    assert manifest_path == campaign_path.resolve() / "asset_manifest.json"
    assert manifest.manifest_version == "1.0"
    assert manifest.provider == "fixture"
    assert len(manifest.scenes) == 5
    assert [scene.scene_number for scene in manifest.scenes] == [1, 2, 3, 4, 5]
    assert manifest.summary.ready_scenes == 5
    assert manifest.summary.all_required_ready is True
    assert {scene.status for scene in manifest.scenes} == {"ready"}
    assert (campaign_path / "assets" / "ATTRIBUTION.md").is_file()
    for name, content in unchanged_files.items():
        assert (campaign_path / name).read_bytes() == content


def test_pexels_provider_is_fully_mocked_and_attributed(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real provider path should use mocked search and download boundaries."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    api_key = "secret-used-only-in-mocked-request"
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "api.pexels.com":
            assert request.headers["Authorization"] == api_key
            return httpx.Response(
                200,
                json=mocked_pexels_payload(),
                request=request,
            )
        assert str(request.url) == PEXELS_DOWNLOAD_URL
        assert "Authorization" not in request.headers
        return httpx.Response(
            200,
            headers={"Content-Type": "video/mp4"},
            content=b"mocked pexels mp4",
            request=request,
        )

    monkeypatch.setenv("PEXELS_API_KEY", api_key)
    with httpx.Client(
        transport=httpx.MockTransport(handler),
        follow_redirects=False,
    ) as client:
        prepare_assets(
            campaign_path,
            provider="pexels",
            product_assets=PRODUCT_ASSETS,
            http_client=client,
            fixture_root=FIXTURE_ROOT,
        )

    manifest_text = (campaign_path / "asset_manifest.json").read_text(
        encoding="utf-8"
    )
    manifest = validate_asset_manifest(json.loads(manifest_text))
    attribution = (campaign_path / "assets" / "ATTRIBUTION.md").read_text(
        encoding="utf-8"
    )
    metadata_text = (campaign_path / "metadata.json").read_text(encoding="utf-8")

    assert manifest.provider == "pexels"
    assert manifest.summary.ready_scenes == 5
    search_requests = [
        request for request in requests if request.url.host == "api.pexels.com"
    ]
    assert len(search_requests) == 2
    assert "Fixture Author" in attribution
    assert "https://www.pexels.com/video/123/" in attribution
    assert PEXELS_DOWNLOAD_URL not in attribution
    assert api_key not in manifest_text
    assert api_key not in attribution
    assert api_key not in metadata_text
    assert "download_url" not in metadata_text


def test_pexels_provider_diversifies_stock_scenes_with_close_alternative(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A later stock scene should use a close-scoring unused Pexels asset."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    payload = mocked_pexels_payload()
    alternative = deepcopy(payload["videos"][0])
    alternative["id"] = 124
    alternative["url"] = "https://www.pexels.com/video/124/"
    alternative["video_files"][0]["id"] = 21
    alternative["video_files"][0]["link"] = (
        "https://videos.pexels.com/video-files/124/selected.mp4"
    )
    payload["videos"].append(alternative)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.pexels.com":
            return httpx.Response(200, json=payload, request=request)
        return httpx.Response(
            200,
            headers={"Content-Type": "video/mp4"},
            content=str(request.url).encode(),
            request=request,
        )

    monkeypatch.setenv("PEXELS_API_KEY", "mock-key")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        prepare_assets(
            campaign_path,
            provider="pexels",
            product_assets=PRODUCT_ASSETS,
            http_client=client,
        )

    manifest = validate_asset_manifest(load_manifest(campaign_path))
    stock_ids = [
        scene.selected_asset.provider_asset_id
        for scene in manifest.scenes
        if scene.requested_strategy == "stock_video"
        and scene.selected_asset is not None
    ]

    assert stock_ids == ["123:11", "124:21"]


def test_pexels_provider_requires_environment_key_before_writing(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing Pexels credentials should be a controlled pre-write failure."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)

    with pytest.raises(MissingPexelsApiKeyError, match="not set"):
        prepare_assets(
            campaign_path,
            provider="pexels",
            product_assets=PRODUCT_ASSETS,
        )

    assert not (campaign_path / "assets").exists()
    assert not (campaign_path / "asset_manifest.json").exists()


def test_mocked_pexels_failure_is_recorded_without_strict_mode(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A provider failure should remain auditable when completeness is optional."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, request=request)

    monkeypatch.setenv("PEXELS_API_KEY", "mock-key")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        prepare_assets(
            campaign_path,
            provider="pexels",
            product_assets=PRODUCT_ASSETS,
            http_client=client,
        )
    manifest = validate_asset_manifest(load_manifest(campaign_path))

    failed = [scene for scene in manifest.scenes if scene.status == "failed"]
    assert len(failed) == 2
    assert all(scene.error_code == "stock_search_failed" for scene in failed)
    assert manifest.summary.failed_scenes == 2


def test_fixture_manifest_is_deterministic_for_identical_campaigns(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """No timestamps or host paths should make the fixture manifest unstable."""
    first = create_campaign(tmp_path / "first", brief_data, research_data)
    second = create_campaign(tmp_path / "second", brief_data, research_data)
    for campaign in (first, second):
        prepare_assets(
            campaign,
            provider="fixture",
            product_assets=PRODUCT_ASSETS,
            fixture_root=FIXTURE_ROOT,
        )

    assert (first / "asset_manifest.json").read_bytes() == (
        second / "asset_manifest.json"
    ).read_bytes()


def test_stock_product_and_text_assets_use_expected_files_and_hashes(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Each supported strategy should persist a validated renderer input."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    manifest = validate_asset_manifest(load_manifest(campaign_path))
    strategies = {scene.requested_strategy: scene for scene in manifest.scenes}

    stock = strategies["stock_video"]
    product = strategies["product_image"]
    animation = strategies["text_animation"]
    assert stock.local_path is not None and stock.local_path.endswith("selected.mp4")
    assert product.local_path is not None
    assert product.local_path.endswith(
        ("selected.png", "selected.jpg", "selected.webp")
    )
    assert animation.local_path is not None
    assert animation.local_path.endswith("text_animation.json")
    assert product.selected_asset is not None
    assert product.selected_asset.provider == "local"
    assert all(
        scene.local_path is None or not Path(scene.local_path).is_absolute()
        for scene in manifest.scenes
    )
    for scene in manifest.scenes:
        if scene.selected_asset is None or scene.local_path is None:
            continue
        materialized = campaign_path / Path(scene.local_path)
        content = materialized.read_bytes()
        assert scene.selected_asset.sha256 == hashlib.sha256(content).hexdigest()
        assert scene.selected_asset.file_size_bytes == len(content)


def test_text_animation_descriptor_matches_video_plan(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Text animation remains a descriptor and does not render media."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    video_plan = json.loads(
        (campaign_path / "video_plan.json").read_text(encoding="utf-8")
    )
    text_scene = next(
        scene
        for scene in video_plan["scenes"]
        if scene["asset_strategy"] == "text_animation"
    )
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    descriptor_path = (
        campaign_path
        / "assets"
        / f"scene-{text_scene['scene_number']:02d}"
        / "text_animation.json"
    )
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))

    assert descriptor == {
        "scene_number": text_scene["scene_number"],
        "duration_seconds": text_scene["duration_seconds"],
        "text": text_scene["on_screen_text"],
        "text_position": text_scene["text_position"],
        "transition": text_scene["transition"],
        "width": video_plan["width"],
        "height": video_plan["height"],
        "safe_zone": True,
    }
    serialized = descriptor_path.read_text(encoding="utf-8")
    assert brief_data["affiliate_url"] not in serialized
    assert AFFILIATE_DISCLOSURE not in serialized


def test_generated_image_and_screen_recording_are_deferred(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Unsupported strategies should remain explicit without failing by default."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    video_path = campaign_path / "video_plan.json"
    plan = json.loads(video_path.read_text(encoding="utf-8"))
    plan["scenes"][0]["asset_strategy"] = "generated_image"
    plan["scenes"][1]["asset_strategy"] = "screen_recording"
    video_path.write_text(json.dumps(plan), encoding="utf-8")

    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    manifest = validate_asset_manifest(load_manifest(campaign_path))

    assert manifest.scenes[0].status == "deferred"
    assert manifest.scenes[1].status == "deferred"
    assert manifest.summary.deferred_scenes == 2
    assert manifest.summary.all_required_ready is False


def test_require_all_rejects_deferred_without_partial_outputs(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Strict mode should reject unsupported strategies before the atomic swap."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    video_path = campaign_path / "video_plan.json"
    plan = json.loads(video_path.read_text(encoding="utf-8"))
    plan["scenes"][0]["asset_strategy"] = "generated_image"
    video_path.write_text(json.dumps(plan), encoding="utf-8")

    with pytest.raises(AssetValidationError, match="Deferred"):
        prepare_assets(
            campaign_path,
            provider="fixture",
            product_assets=PRODUCT_ASSETS,
            fixture_root=FIXTURE_ROOT,
            require_all_assets=True,
        )

    assert not (campaign_path / "asset_manifest.json").exists()
    assert not (campaign_path / "assets").exists()
    assert not any(path.name.startswith(".") for path in campaign_path.parent.iterdir())


def test_missing_product_images_are_recorded_without_strict_mode(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Absent local product files should produce missing scene statuses."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)

    prepare_assets(
        campaign_path,
        provider="fixture",
        fixture_root=FIXTURE_ROOT,
    )
    manifest = validate_asset_manifest(load_manifest(campaign_path))

    missing = [scene for scene in manifest.scenes if scene.status == "missing"]
    assert len(missing) == 2
    assert all(scene.requested_strategy == "product_image" for scene in missing)
    assert manifest.summary.missing_scenes == 2


def test_require_all_rejects_missing_product_images(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Strict mode should convert missing local images into a controlled failure."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)

    with pytest.raises(MissingProductAssetError, match="missing"):
        prepare_assets(
            campaign_path,
            provider="fixture",
            fixture_root=FIXTURE_ROOT,
            require_all_assets=True,
        )

    assert not (campaign_path / "asset_manifest.json").exists()
    assert not (campaign_path / "assets").exists()


def test_existing_package_requires_overwrite_and_overwrite_replaces_all(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Existing asset outputs should survive until an explicit replacement is ready."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    options = {
        "provider": "fixture",
        "product_assets": PRODUCT_ASSETS,
        "fixture_root": FIXTURE_ROOT,
    }
    prepare_assets(campaign_path, **options)
    marker = campaign_path / "assets" / "local-edit.txt"
    marker.write_text("keep until swap", encoding="utf-8")

    with pytest.raises(AssetPackageExistsError, match="already exists"):
        prepare_assets(campaign_path, **options)
    assert marker.is_file()

    prepare_assets(campaign_path, overwrite=True, **options)
    assert not marker.exists()
    validated = validate_asset_manifest(load_manifest(campaign_path))
    assert validated.summary.ready_scenes == 5


def test_failed_overwrite_preserves_previous_package(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed overwrite should leave the original package byte-identical."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    original_manifest = (campaign_path / "asset_manifest.json").read_bytes()
    original_assets = asset_tree(campaign_path)

    def fail_scene(*args: object, **kwargs: object) -> None:
        raise AssetValidationError("Injected materialization failure.")

    monkeypatch.setattr(
        "instagram_ai_factory.asset_pipeline._materialize_scene", fail_scene
    )

    with pytest.raises(AssetValidationError, match="Injected"):
        prepare_assets(
            campaign_path,
            provider="fixture",
            product_assets=PRODUCT_ASSETS,
            fixture_root=FIXTURE_ROOT,
            overwrite=True,
        )

    assert (campaign_path / "asset_manifest.json").read_bytes() == original_manifest
    assert asset_tree(campaign_path) == original_assets
    assert not any(path.name.startswith(".") for path in campaign_path.parent.iterdir())


def test_attribution_and_metadata_are_safe_and_complete(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Attribution and metadata should contain summaries, not secrets or downloads."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    original_metadata = json.loads(
        (campaign_path / "metadata.json").read_text(encoding="utf-8")
    )
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    attribution = (campaign_path / "assets" / "ATTRIBUTION.md").read_text(
        encoding="utf-8"
    )
    metadata_text = (campaign_path / "metadata.json").read_text(encoding="utf-8")
    metadata = json.loads(metadata_text)

    for key, value in original_metadata.items():
        assert metadata[key] == value
    assert metadata["asset_provider"] == "fixture"
    assert metadata["asset_manifest_version"] == ASSET_MANIFEST_VERSION
    assert metadata["asset_total_scenes"] == 5
    assert metadata["asset_ready_scenes"] == 5
    assert metadata["asset_deferred_scenes"] == 0
    assert metadata["asset_missing_scenes"] == 0
    assert metadata["asset_failed_scenes"] == 0
    assert metadata["assets_complete"] is True
    assert "download_url" not in metadata_text
    assert "Authorization" not in attribution
    assert "PEXELS_API_KEY" not in attribution
    assert "does not imply" in attribution


def test_manifest_has_no_absolute_paths_or_managed_values(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """The portable manifest must not disclose host paths or affiliate values."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    serialized = (campaign_path / "asset_manifest.json").read_text(encoding="utf-8")

    assert str(tmp_path) not in serialized
    assert "\\" not in serialized
    assert brief_data["affiliate_url"] not in serialized
    assert AFFILIATE_DISCLOSURE not in serialized
    assert ".." not in serialized


def test_manifest_validation_rejects_additional_fields_and_traversal(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Strict validation should reject schema drift and escaped local paths."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    manifest = load_manifest(campaign_path)
    additional = deepcopy(manifest)
    additional["debug"] = True
    with pytest.raises(AssetValidationError, match="additional"):
        validate_asset_manifest(additional)

    traversal = deepcopy(manifest)
    traversal["scenes"][0]["local_path"] = "assets/scene-01/../../secret"
    with pytest.raises(AssetValidationError, match="stay inside"):
        validate_asset_manifest(traversal)


def test_manifest_validation_rejects_inconsistent_summary(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Summary counts must be derived from the scene statuses."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    manifest = load_manifest(campaign_path)
    manifest["summary"]["ready_scenes"] = 4

    with pytest.raises(AssetValidationError, match="inconsistent"):
        validate_asset_manifest(manifest)


def test_prepare_assets_cli_runs_offline_without_traceback(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The CLI should print the manifest path for a complete fixture package."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)

    exit_code = main(
        [
            "prepare-assets",
            "--campaign-dir",
            str(campaign_path),
            "--provider",
            "fixture",
            "--product-assets",
            str(PRODUCT_ASSETS),
        ]
    )
    result = capsys.readouterr()

    assert exit_code == 0
    assert result.err == ""
    assert Path(result.out.strip()) == campaign_path.resolve() / "asset_manifest.json"


def test_prepare_assets_cli_rejects_candidate_range_without_traceback(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invalid CLI limits should become controlled user-facing errors."""
    campaign_path = create_campaign(tmp_path, brief_data, research_data)

    exit_code = main(
        [
            "prepare-assets",
            "--campaign-dir",
            str(campaign_path),
            "--max-candidates",
            "21",
        ]
    )
    result = capsys.readouterr()

    assert exit_code == 1
    assert "from 1 to 20" in result.err
    assert "Traceback" not in result.err
    assert not (campaign_path / "asset_manifest.json").exists()
