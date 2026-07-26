"""Offline tests for the deterministic render-plan contract and builder."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from instagram_ai_factory.asset_pipeline import prepare_assets
from instagram_ai_factory.main import main
from instagram_ai_factory.pipeline import run_campaign_pipeline
from instagram_ai_factory.render_errors import (
    RenderAssetIntegrityError,
    RenderAssetMismatchError,
    RenderPlanExistsError,
    RenderPlanValidationError,
)
from instagram_ai_factory.render_plan import build_render_plan
from instagram_ai_factory.render_validation import (
    RENDER_PLAN_VERSION,
    validate_render_plan,
)

FIXTURE_ROOT = Path("tests/fixtures").resolve()
PRODUCT_ASSETS = FIXTURE_ROOT / "product-assets" / "planer-skupienia"


def create_asset_campaign(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> Path:
    """Create a complete campaign with fixture assets and no network access."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    brief_path = tmp_path / "brief.json"
    research_path = tmp_path / "research.json"
    brief_path.write_text(json.dumps(brief_data), encoding="utf-8")
    research_path.write_text(json.dumps(research_data), encoding="utf-8")
    campaign_path = run_campaign_pipeline(
        research_path,
        brief_path,
        tmp_path / "output",
    )
    prepare_assets(
        campaign_path,
        provider="fixture",
        product_assets=PRODUCT_ASSETS,
        fixture_root=FIXTURE_ROOT,
    )
    return campaign_path


def load_json(path: Path) -> dict[str, object]:
    """Load one object-shaped JSON fixture."""
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def write_json(path: Path, data: dict[str, object]) -> None:
    """Write stable JSON while intentionally mutating a test campaign."""
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def update_manifest_summary(manifest: dict[str, object]) -> None:
    """Keep a deliberately mutated manifest internally valid for a test."""
    scenes = manifest["scenes"]
    assert isinstance(scenes, list)
    statuses = [scene["status"] for scene in scenes]
    ready = statuses.count("ready")
    manifest["summary"] = {
        "total_scenes": len(scenes),
        "ready_scenes": ready,
        "deferred_scenes": statuses.count("deferred"),
        "missing_scenes": statuses.count("missing"),
        "failed_scenes": statuses.count("failed"),
        "all_required_ready": ready == len(scenes),
    }


def set_manifest_scene_status(
    campaign_path: Path,
    status: str,
    *,
    scene_index: int = 0,
) -> None:
    """Change one scene to a valid non-ready asset-manifest state."""
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    scenes = manifest["scenes"]
    assert isinstance(scenes, list)
    scene = scenes[scene_index]
    scene["status"] = status
    scene["selected_asset"] = None
    scene["local_path"] = None
    if status == "deferred":
        scene["deferred_reason"] = "Deferred for an offline render-plan test."
        scene["error_code"] = None
        scene["error_message"] = None
    else:
        scene["deferred_reason"] = None
        scene["error_code"] = f"test_{status}"
        scene["error_message"] = f"Asset is {status} in this test."
    update_manifest_summary(manifest)
    write_json(manifest_path, manifest)


def test_builds_complete_render_plan_from_fixture_assets(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """The normal fixture campaign should become a complete renderer contract."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)

    result_path = build_render_plan(campaign_path)
    data = load_json(result_path)
    plan = validate_render_plan(data)

    assert result_path == campaign_path.resolve() / "render_plan.json"
    assert plan.render_plan_version == "1.0"
    assert plan.format == "short_form_vertical"
    assert (plan.width, plan.height, plan.aspect_ratio) == (1080, 1920, "9:16")
    assert plan.fps == 30
    assert plan.background_color == "#000000"
    assert len(plan.scenes) == 5
    assert [scene.scene_number for scene in plan.scenes] == [1, 2, 3, 4, 5]
    assert [scene.start_seconds for scene in plan.scenes] == [0, 4, 8, 12, 16]
    assert [scene.end_seconds for scene in plan.scenes] == [4, 8, 12, 16, 20]
    assert plan.summary.total_scenes == 5
    assert plan.summary.renderable_scenes == 5
    assert plan.summary.not_renderable_scenes == 0
    assert plan.summary.all_scenes_renderable is True
    assert plan.summary.total_duration_seconds == 20


def test_ready_sources_are_relative_nonempty_and_match_sha256(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Every ready source should point to the verified campaign-local file."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    plan = validate_render_plan(load_json(build_render_plan(campaign_path)))

    for scene in plan.scenes:
        assert scene.source_status == "ready"
        assert scene.source_path is not None
        assert scene.source_sha256 is not None
        assert not Path(scene.source_path).is_absolute()
        assert ".." not in Path(scene.source_path).parts
        source = campaign_path / Path(scene.source_path)
        assert source.is_file()
        assert source.stat().st_size > 0
        assert hashlib.sha256(source.read_bytes()).hexdigest() == scene.source_sha256


def test_fit_trim_and_notes_follow_media_types(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Fixture video, descriptor and image scenes use fixed renderer rules."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    plan = validate_render_plan(load_json(build_render_plan(campaign_path)))

    assert [scene.source_media_type for scene in plan.scenes] == [
        "video",
        "video",
        "generated_descriptor",
        "image",
        "image",
    ]
    assert [scene.fit_mode for scene in plan.scenes] == [
        "cover",
        "cover",
        "contain",
        "contain",
        "contain",
    ]
    assert [scene.trim_mode for scene in plan.scenes] == [
        "trim",
        "trim",
        "generated",
        "hold",
        "hold",
    ]
    assert "Trim source to scene duration." in plan.scenes[0].render_notes
    assert "Display image for full scene duration." in plan.scenes[3].render_notes
    assert "Generate text animation" in plan.scenes[2].render_notes[0]
    assert all("safe zones" in scene.render_notes[-1] for scene in plan.scenes)


def test_short_video_source_uses_loop(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """A source shorter than its scene should produce a loop instruction only."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["scenes"][0]["selected_asset"]["original_duration_seconds"] = 2.0
    write_json(manifest_path, manifest)

    plan = validate_render_plan(load_json(build_render_plan(campaign_path)))

    assert plan.scenes[0].trim_mode == "loop"
    assert "Loop source until scene duration is reached." in (
        plan.scenes[0].render_notes
    )


@pytest.mark.parametrize("status", ["deferred", "missing", "failed"])
def test_nonready_manifest_status_becomes_not_renderable(
    status: str,
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Every supported non-ready asset status maps to the same render state."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    set_manifest_scene_status(campaign_path, status)

    plan = validate_render_plan(
        load_json(
            build_render_plan(campaign_path, require_all_assets=False)
        )
    )
    scene = plan.scenes[0]

    assert scene.source_status == "not_renderable"
    assert scene.source_media_type == "none"
    assert scene.source_path is None
    assert scene.source_sha256 is None
    assert scene.fit_mode == "contain"
    assert scene.trim_mode == "none"
    assert plan.summary.renderable_scenes == 4
    assert plan.summary.not_renderable_scenes == 1
    assert plan.summary.all_scenes_renderable is False


def test_require_all_assets_rejects_not_renderable_without_output(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Strict mode is the default and must not persist an incomplete plan."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    set_manifest_scene_status(campaign_path, "deferred")

    with pytest.raises(RenderAssetMismatchError, match="Every scene"):
        build_render_plan(campaign_path)

    assert not (campaign_path / "render_plan.json").exists()


def test_missing_manifest_scene_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """A video scene cannot silently disappear from the asset join."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["scenes"].pop()
    update_manifest_summary(manifest)
    write_json(manifest_path, manifest)

    with pytest.raises(RenderAssetMismatchError, match="exactly one"):
        build_render_plan(campaign_path)


def test_additional_manifest_scene_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """An asset result without a video scene cannot enter the render plan."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    extra = deepcopy(manifest["scenes"][-1])
    extra["scene_number"] = 6
    extra["local_path"] = "assets/scene-06/selected.png"
    manifest["scenes"].append(extra)
    update_manifest_summary(manifest)
    write_json(manifest_path, manifest)

    with pytest.raises(RenderAssetMismatchError, match="exactly one"):
        build_render_plan(campaign_path)


def test_campaign_id_mismatch_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Metadata remains authoritative for the campaign identity."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["campaign_id"] = "different-campaign"
    write_json(manifest_path, manifest)

    with pytest.raises(RenderAssetMismatchError, match="Campaign ID"):
        build_render_plan(campaign_path)


def test_manifest_format_mismatch_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Only a manifest explicitly targeting the video format is accepted."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["created_for_video_plan_format"] = "landscape"
    write_json(manifest_path, manifest)

    with pytest.raises(RenderPlanValidationError, match="invalid"):
        build_render_plan(campaign_path)


def test_asset_strategy_mismatch_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Joining by number also requires the requested strategy to match."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["scenes"][0]["requested_strategy"] = "product_image"
    write_json(manifest_path, manifest)

    with pytest.raises(RenderAssetMismatchError, match="strategy"):
        build_render_plan(campaign_path)


def selected_source_path(campaign_path: Path, scene_index: int = 0) -> Path:
    """Return one manifest-selected local source path."""
    manifest = load_json(campaign_path / "asset_manifest.json")
    relative = manifest["scenes"][scene_index]["local_path"]
    assert isinstance(relative, str)
    return campaign_path / Path(relative)


def test_missing_selected_file_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Ready means the selected file must still exist at build time."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    selected_source_path(campaign_path).unlink()

    with pytest.raises(RenderAssetIntegrityError, match="does not exist"):
        build_render_plan(campaign_path)


def test_empty_selected_file_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """An empty asset cannot be passed to a future renderer."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    selected_source_path(campaign_path).write_bytes(b"")

    with pytest.raises(RenderAssetIntegrityError, match="empty"):
        build_render_plan(campaign_path)


def test_wrong_selected_file_sha256_is_rejected(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Manifest identity must match actual file content."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["scenes"][0]["selected_asset"]["sha256"] = "0" * 64
    write_json(manifest_path, manifest)

    with pytest.raises(RenderAssetIntegrityError, match="SHA-256"):
        build_render_plan(campaign_path)


@pytest.mark.parametrize(
    "unsafe_path",
    ["C:/private/selected.mp4", "assets/scene-01/../../private.mp4"],
)
def test_unsafe_source_path_is_rejected(
    unsafe_path: str,
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Absolute and traversal paths must fail before filesystem access."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    manifest_path = campaign_path / "asset_manifest.json"
    manifest = load_json(manifest_path)
    manifest["scenes"][0]["local_path"] = unsafe_path
    write_json(manifest_path, manifest)

    with pytest.raises(RenderPlanValidationError):
        build_render_plan(campaign_path)


def test_symlink_outside_campaign_is_rejected_when_supported(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Resolving a selected source may never escape through a symlink."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    source = selected_source_path(campaign_path)
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(source.read_bytes())
    source.unlink()
    try:
        source.symlink_to(outside)
    except OSError:
        pytest.skip("File symlinks are unavailable on this platform.")

    with pytest.raises(RenderAssetIntegrityError, match="inside"):
        build_render_plan(campaign_path)


def valid_render_plan_data(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> dict[str, object]:
    """Build and load one valid plan for independent contract mutation tests."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    return load_json(build_render_plan(campaign_path))


def test_render_validation_rejects_noncontiguous_timing(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Scene starts cannot create timeline gaps."""
    data = valid_render_plan_data(tmp_path, brief_data, research_data)
    data["scenes"][1]["start_seconds"] = 5
    data["scenes"][1]["end_seconds"] = 9

    with pytest.raises(RenderPlanValidationError, match="contiguous"):
        validate_render_plan(data)


def test_render_validation_rejects_wrong_end_seconds(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Each end must be exactly derived from its start and duration."""
    data = valid_render_plan_data(tmp_path, brief_data, research_data)
    data["scenes"][0]["end_seconds"] = 5

    with pytest.raises(RenderPlanValidationError, match="end_seconds"):
        validate_render_plan(data)


def test_render_validation_rejects_inconsistent_summary(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Summary fields must be derived from scenes and plan duration."""
    data = valid_render_plan_data(tmp_path, brief_data, research_data)
    data["summary"]["renderable_scenes"] = 4

    with pytest.raises(RenderPlanValidationError, match="summary"):
        validate_render_plan(data)


def test_render_validation_rejects_additional_fields_and_bad_enum(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """The persisted renderer contract is closed and enum values are strict."""
    data = valid_render_plan_data(tmp_path, brief_data, research_data)
    additional = deepcopy(data)
    additional["debug"] = True
    with pytest.raises(RenderPlanValidationError, match="additional"):
        validate_render_plan(additional)

    invalid_enum = deepcopy(data)
    invalid_enum["scenes"][0]["fit_mode"] = "stretch"
    with pytest.raises(RenderPlanValidationError, match="fit_mode"):
        validate_render_plan(invalid_enum)


def test_existing_plan_requires_overwrite_and_overwrite_replaces_it(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """The plan is immutable by default and replaceable only explicitly."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    plan_path = build_render_plan(campaign_path)
    plan_path.write_text("local edit", encoding="utf-8")

    with pytest.raises(RenderPlanExistsError, match="already exists"):
        build_render_plan(campaign_path)
    assert plan_path.read_text(encoding="utf-8") == "local edit"

    build_render_plan(campaign_path, overwrite=True)
    assert validate_render_plan(load_json(plan_path)).summary.all_scenes_renderable
    assert not list(campaign_path.glob(".render-plan-*.json"))


def test_failed_overwrite_preserves_previous_render_plan(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Integrity failure occurs before the previous valid plan is replaced."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    plan_path = build_render_plan(campaign_path)
    previous = plan_path.read_bytes()
    selected_source_path(campaign_path).write_bytes(b"tampered")

    with pytest.raises(RenderAssetIntegrityError):
        build_render_plan(campaign_path, overwrite=True)

    assert plan_path.read_bytes() == previous
    assert not list(campaign_path.glob(".render-plan-*.json"))


def test_build_does_not_modify_source_contracts_or_metadata(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """render_plan is a purely derived additional campaign artifact."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    protected = {
        path.relative_to(campaign_path).as_posix(): path.read_bytes()
        for path in campaign_path.rglob("*")
        if path.is_file()
    }

    build_render_plan(campaign_path)

    for relative, content in protected.items():
        assert (campaign_path / relative).read_bytes() == content


def test_render_plan_json_has_stable_order_and_final_newline(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Serialized output is deterministic and keeps the documented field order."""
    first_campaign = create_asset_campaign(
        tmp_path / "first", brief_data, research_data
    )
    second_campaign = create_asset_campaign(
        tmp_path / "second", brief_data, research_data
    )
    first = build_render_plan(first_campaign).read_bytes()
    second = build_render_plan(second_campaign).read_bytes()

    assert first == second
    assert first.endswith(b"\n")
    assert first.index(b'"render_plan_version"') < first.index(b'"campaign_id"')
    assert first.index(b'"scenes"') < first.index(b'"summary"')


def test_build_render_plan_cli_and_controlled_overwrite_error(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI prints the result and handles a known conflict without traceback."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    arguments = ["build-render-plan", "--campaign-dir", str(campaign_path)]

    assert main(arguments) == 0
    first = capsys.readouterr()
    assert Path(first.out.strip()) == campaign_path / "render_plan.json"
    assert first.err == ""

    assert main(arguments) == 1
    second = capsys.readouterr()
    assert second.out == ""
    assert "already exists" in second.err
    assert "Traceback" not in second.err

    assert main([*arguments, "--overwrite"]) == 0
    overwritten = capsys.readouterr()
    assert overwritten.err == ""


def test_cli_defaults_to_require_all_and_supports_explicit_relaxed_mode(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Boolean CLI policy is strict by default and explicitly reversible."""
    campaign_path = create_asset_campaign(tmp_path, brief_data, research_data)
    set_manifest_scene_status(campaign_path, "missing")
    arguments = ["build-render-plan", "--campaign-dir", str(campaign_path)]

    assert main(arguments) == 1
    strict = capsys.readouterr()
    assert "Every scene" in strict.err
    assert "Traceback" not in strict.err
    assert not (campaign_path / "render_plan.json").exists()

    assert main([*arguments, "--no-require-all-assets"]) == 0
    relaxed = capsys.readouterr()
    assert relaxed.err == ""
    plan = validate_render_plan(
        load_json(campaign_path / "render_plan.json")
    )
    assert plan.summary.not_renderable_scenes == 1


def test_render_plan_version_constant() -> None:
    """The initial renderer contract version is explicit and stable."""
    assert RENDER_PLAN_VERSION == "1.0"
