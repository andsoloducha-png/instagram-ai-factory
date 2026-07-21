"""End-to-end tests for the in-memory research-to-content pipeline."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from instagram_ai_factory.campaign import CampaignValidationError
from instagram_ai_factory.generator import AFFILIATE_DISCLOSURE, CAPTION_MAX_LENGTH
from instagram_ai_factory.main import main
from instagram_ai_factory.openai_generator import (
    CAMPAIGN_RESPONSE_FORMAT,
    PROMPT_VERSION,
    OpenAIContentGenerationError,
)
from instagram_ai_factory.openai_research_generator import RESEARCH_PROMPT_VERSION
from instagram_ai_factory.pipeline import run_campaign_pipeline
from instagram_ai_factory.research_validation import validate_research_input


def write_inputs(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> tuple[Path, Path]:
    """Write matching campaign input files."""
    brief_path = tmp_path / "brief.json"
    research_path = tmp_path / "research.json"
    brief_path.write_text(json.dumps(brief_data), encoding="utf-8")
    research_path.write_text(json.dumps(research_data), encoding="utf-8")
    return research_path, brief_path


def openai_research_response(signal_id: str) -> str:
    """Return five valid mocked research candidates."""
    angles = (
        "educational",
        "problem_solution",
        "storytelling",
        "comparison",
        "myth_busting",
    )
    ideas = [
        {
            "title": f"Mock idea {index}",
            "concept": f"Mock concept {index}",
            "hook": f"Mock hook {index}",
            "content_angle": angle,
            "supporting_signal_ids": [signal_id],
            "scores": {
                "trend_fit": 80 + index,
                "product_fit": 85,
                "hook_strength": 82,
                "production_ease": 88,
                "platform_fit_instagram": 84,
                "platform_fit_tiktok": 81,
                "compliance_safety": 95,
            },
            "rationale": (
                "Obserwacja z danych: ręcznie dostarczony sygnał. "
                "Wniosek modelu: interpretacja pasuje do produktu."
            ),
        }
        for index, angle in enumerate(angles)
    ]
    return json.dumps({"ideas": ideas}, ensure_ascii=False)


def content_response() -> str:
    """Return a valid mocked content response."""
    return json.dumps(
        {
            "idea": "Developed selected idea.",
            "script": "Developed selected hook and content angle.",
            "caption": "A concise caption based on the selected idea.",
            "video_plan": valid_video_plan_data(),
        }
    )


def valid_video_plan_data() -> dict[str, object]:
    """Return a valid 20-second raw plan as the mocked model would."""
    scenes = []
    for number in range(1, 6):
        scenes.append(
            {
                "scene_number": number,
                "start_seconds": (number - 1) * 4,
                "duration_seconds": 4,
                "visual_description": "Faceless vertical desk scene.",
                "visual_action": "Hands move one object.",
                "asset_strategy": "stock_video",
                "asset_search_query": f"hands organize desk scene {number}",
                "voiceover": f"Krótki tekst sceny numer {number}.",
                "on_screen_text": f"Scena {number}",
                "transition": "cut",
                "text_position": "center",
                "safe_zone": True,
            }
        )
    return {
        "format": "short_form_vertical",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "duration_seconds": 20,
        "platforms": ["instagram", "tiktok"],
        "language": "pl",
        "scenes": scenes,
        "production_notes": ["Keep product and text in the safe zone."],
    }


@pytest.mark.parametrize(
    ("research_generator", "content_generator"),
    [
        ("template", "template"),
        ("openai", "openai"),
        ("template", "openai"),
        ("openai", "template"),
    ],
)
def test_campaign_pipeline_supports_all_generator_combinations(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    research_generator: str,
    content_generator: str,
) -> None:
    """All four generator combinations should produce one six-file package."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    research_input = validate_research_input(research_data)
    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_research_generator.request_openai_research",
        lambda model_input: openai_research_response(
            research_input.trend_signals[0].signal_id
        ),
    )
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input, **kwargs: content_response(),
    )

    package_path = run_campaign_pipeline(
        research_path,
        brief_path,
        tmp_path / "output",
        research_generator_name=research_generator,
        content_generator_name=content_generator,
    )
    metadata = json.loads(
        (package_path / "metadata.json").read_text(encoding="utf-8")
    )

    assert {path.name for path in package_path.iterdir()} == {
        "research.json",
        "idea.md",
        "script.md",
        "caption.md",
        "video_plan.json",
        "metadata.json",
    }
    assert metadata["research_generation_method"] == (
        "openai" if research_generator == "openai" else "deterministic_template"
    )
    assert metadata["content_generation_method"] == (
        "openai" if content_generator == "openai" else "deterministic_template"
    )


def test_campaign_package_keeps_research_content_and_metadata_consistent(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """The persisted package should share one recommendation across all artifacts."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)

    package_path = run_campaign_pipeline(
        research_path, brief_path, tmp_path / "output"
    )
    research = json.loads(
        (package_path / "research.json").read_text(encoding="utf-8")
    )
    metadata = json.loads(
        (package_path / "metadata.json").read_text(encoding="utf-8")
    )
    recommended = next(
        idea for idea in research["ideas"] if idea["recommended"] is True
    )
    idea_text = (package_path / "idea.md").read_text(encoding="utf-8")
    script_text = (package_path / "script.md").read_text(encoding="utf-8")
    caption = (package_path / "caption.md").read_text(encoding="utf-8")
    video_plan = json.loads(
        (package_path / "video_plan.json").read_text(encoding="utf-8")
    )

    assert research["recommended_idea_id"] == metadata["recommended_idea_id"]
    assert recommended["idea_id"] == metadata["recommended_idea_id"]
    assert recommended["scores"]["total_score"] == metadata["selected_idea_score"]
    assert recommended["concept"] in idea_text
    assert recommended["hook"] in script_text
    assert recommended["content_angle"] in script_text
    assert metadata["campaign_id"] == package_path.name
    assert metadata["research_id"].startswith("research-")
    assert metadata["research_generation_method"] == "deterministic_template"
    assert metadata["content_generation_method"] == "deterministic_template"
    assert metadata["research_prompt_version"] is None
    assert metadata["content_prompt_version"] is None
    assert metadata["selected_content_angle"] == recommended["content_angle"]
    assert metadata["target_platforms"] == research["platforms"]
    assert video_plan["platforms"] == research["platforms"]
    assert metadata["video_plan_format"] == video_plan["format"]
    assert metadata["video_aspect_ratio"] == video_plan["aspect_ratio"]
    assert metadata["video_duration_seconds"] == video_plan["duration_seconds"]
    assert metadata["video_scene_count"] == len(video_plan["scenes"])
    assert metadata["video_language"] == video_plan["language"]
    assert metadata["video_width"] == video_plan["width"]
    assert metadata["video_height"] == video_plan["height"]
    assert "full_voiceover" not in metadata
    assert "scenes" not in metadata
    assert "rationale" not in metadata
    assert caption.startswith(f"{AFFILIATE_DISCLOSURE}\n\n")
    assert caption.count(AFFILIATE_DISCLOSURE) == 1
    assert caption.count(brief_data["affiliate_url"]) == 1
    assert len(caption) <= CAPTION_MAX_LENGTH
    serialized_plan = json.dumps(video_plan, ensure_ascii=False)
    assert brief_data["affiliate_url"] not in serialized_plan
    assert AFFILIATE_DISCLOSURE.casefold() not in serialized_plan.casefold()


def test_template_campaign_creates_deterministic_five_scene_video_plan(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """Template output should be a deterministic 5x4-second faceless plan."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)

    first_path = run_campaign_pipeline(
        research_path, brief_path, tmp_path / "first"
    )
    second_path = run_campaign_pipeline(
        research_path, brief_path, tmp_path / "second"
    )
    first_raw = (first_path / "video_plan.json").read_text(encoding="utf-8")
    second_raw = (second_path / "video_plan.json").read_text(encoding="utf-8")
    plan = json.loads(first_raw)

    assert first_raw == second_raw
    assert len(plan["scenes"]) == 5
    assert plan["duration_seconds"] == 20
    assert [scene["duration_seconds"] for scene in plan["scenes"]] == [4] * 5
    assert plan["full_voiceover"] == " ".join(
        scene["voiceover"] for scene in plan["scenes"]
    )


def test_selected_hook_and_angle_reach_openai_without_managed_values(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAI content input should receive safe selected research context."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    captured_content_input: list[dict[str, str]] = []
    captured_options: list[dict[str, object]] = []

    def capture_content(
        model_input: list[dict[str, str]], **kwargs: object
    ) -> str:
        captured_content_input.extend(model_input)
        captured_options.append(kwargs)
        return content_response()

    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        capture_content,
    )

    package_path = run_campaign_pipeline(
        research_path,
        brief_path,
        tmp_path / "output",
        content_generator_name="openai",
    )
    research = json.loads(
        (package_path / "research.json").read_text(encoding="utf-8")
    )
    recommended = next(idea for idea in research["ideas"] if idea["recommended"])
    payload = json.loads(captured_content_input[1]["content"])
    selected_payload = payload["selected_research_idea"]
    serialized_input = json.dumps(captured_content_input, ensure_ascii=False)

    assert set(selected_payload) == {
        "research_id",
        "recommended_idea_id",
        "title",
        "concept",
        "hook",
        "content_angle",
        "rationale",
        "supporting_signal_ids",
        "total_score",
    }
    assert selected_payload["hook"] == recommended["hook"]
    assert selected_payload["content_angle"] == recommended["content_angle"]
    assert brief_data["affiliate_url"] not in serialized_input
    assert AFFILIATE_DISCLOSURE not in serialized_input
    assert len(captured_options) == 1
    assert captured_options[0]["response_format"] == CAMPAIGN_RESPONSE_FORMAT
    schema = CAMPAIGN_RESPONSE_FORMAT["schema"]
    assert "video_plan" in schema["required"]
    assert "full_voiceover" not in schema["properties"]["video_plan"][
        "properties"
    ]


def test_managed_values_never_reach_either_openai_call(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """URL and exact disclosure should be removed from both model inputs."""
    affiliate_url = brief_data["affiliate_url"]
    contaminated_description = (
        f"Before {affiliate_url} after {AFFILIATE_DISCLOSURE}"
    )
    brief_data["product_description"] = contaminated_description
    research_data["product_description"] = contaminated_description
    research_data["trend_signals"][0]["description"] = (
        f"Signal {affiliate_url} {AFFILIATE_DISCLOSURE} after"
    )
    original_research = deepcopy(research_data)
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    research_input = validate_research_input(research_data)
    research_calls: list[dict[str, str]] = []
    content_calls: list[dict[str, str]] = []

    def capture_research(model_input: list[dict[str, str]]) -> str:
        research_calls.extend(model_input)
        return openai_research_response(research_input.trend_signals[0].signal_id)

    def capture_content(
        model_input: list[dict[str, str]], **kwargs: object
    ) -> str:
        content_calls.extend(model_input)
        return content_response()

    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_research_generator.request_openai_research",
        capture_research,
    )
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        capture_content,
    )

    run_campaign_pipeline(
        research_path,
        brief_path,
        tmp_path / "output",
        research_generator_name="openai",
        content_generator_name="openai",
    )

    for calls in (research_calls, content_calls):
        serialized = json.dumps(calls, ensure_ascii=False)
        assert affiliate_url not in serialized
        assert AFFILIATE_DISCLOSURE not in serialized
    assert research_data == original_research


@pytest.mark.parametrize(
    "field_name",
    [
        "product_name",
        "product_description",
        "niche",
        "audience",
        "audience_problem",
    ],
)
def test_pipeline_stops_before_generators_for_inconsistent_inputs(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
) -> None:
    """A mismatch should not call generators or create a partial directory."""
    research_data[field_name] = "Different value"
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)

    def unexpected_generator(*args: object, **kwargs: object) -> None:
        pytest.fail("Generator must not be called for inconsistent inputs.")

    monkeypatch.setattr(
        "instagram_ai_factory.pipeline.generate_research", unexpected_generator
    )

    with pytest.raises(CampaignValidationError, match=field_name):
        run_campaign_pipeline(research_path, brief_path, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_content_error_leaves_no_partial_campaign(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed second stage should not persist research on its own."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)

    def fail_content(*args: object, **kwargs: object) -> None:
        raise OpenAIContentGenerationError("Mocked content failure.")

    monkeypatch.setattr(
        "instagram_ai_factory.pipeline.generate_content_package", fail_content
    )

    with pytest.raises(OpenAIContentGenerationError, match="Mocked content failure"):
        run_campaign_pipeline(research_path, brief_path, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_invalid_openai_video_plan_leaves_no_partial_campaign(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A locally rejected plan should be discarded before any filesystem write."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    response = json.loads(content_response())
    response["video_plan"]["scenes"][1]["start_seconds"] = 9
    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input, **kwargs: json.dumps(response),
    )
    output_root = tmp_path / "output"

    with pytest.raises(OpenAIContentGenerationError, match="video production plan"):
        run_campaign_pipeline(
            research_path,
            brief_path,
            output_root,
            content_generator_name="openai",
        )

    assert not output_root.exists()


def test_invalid_video_plan_does_not_replace_existing_campaign(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An invalid overwrite attempt should preserve the complete prior package."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    output_root = tmp_path / "output"
    package_path = run_campaign_pipeline(research_path, brief_path, output_root)
    original_files = {
        path.name: path.read_text(encoding="utf-8") for path in package_path.iterdir()
    }
    response = json.loads(content_response())
    response["video_plan"]["duration_seconds"] = 21
    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input, **kwargs: json.dumps(response),
    )

    with pytest.raises(OpenAIContentGenerationError, match="video production plan"):
        run_campaign_pipeline(
            research_path,
            brief_path,
            output_root,
            content_generator_name="openai",
            overwrite=True,
        )

    assert {
        path.name: path.read_text(encoding="utf-8") for path in package_path.iterdir()
    } == original_files
    assert not any(path.name.startswith(".") for path in output_root.iterdir())


def test_campaign_overwrite_is_explicit_and_replaces_all_files(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
) -> None:
    """An existing campaign should survive until explicit replacement is ready."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    output_root = tmp_path / "output"
    package_path = run_campaign_pipeline(research_path, brief_path, output_root)
    idea_path = package_path / "idea.md"
    idea_path.write_text("local edit", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        run_campaign_pipeline(research_path, brief_path, output_root)
    assert idea_path.read_text(encoding="utf-8") == "local edit"

    overwritten_path = run_campaign_pipeline(
        research_path, brief_path, output_root, overwrite=True
    )
    assert overwritten_path == package_path
    assert idea_path.read_text(encoding="utf-8") != "local edit"
    assert {path.name for path in overwritten_path.iterdir()} == {
        "research.json",
        "idea.md",
        "script.md",
        "caption.md",
        "video_plan.json",
        "metadata.json",
    }


def test_create_content_cli_runs_template_pipeline(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The new CLI command should print the single campaign package path."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    monkeypatch.chdir(tmp_path)

    exit_code = main(
        [
            "create-content",
            "--research-input",
            str(research_path),
            "--brief-input",
            str(brief_path),
            "--research-generator",
            "template",
            "--content-generator",
            "template",
        ]
    )
    result = capsys.readouterr()
    package_path = Path(result.out.strip())

    assert exit_code == 0
    assert result.err == ""
    assert package_path.parent == Path("data/output")
    assert (tmp_path / package_path / "research.json").is_file()
    assert (tmp_path / package_path / "video_plan.json").is_file()


def test_create_content_cli_reports_input_mismatch_without_traceback(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI should expose the mismatched field as a controlled user error."""
    research_data["product_name"] = "Different product"
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    monkeypatch.chdir(tmp_path)

    exit_code = main(
        [
            "create-content",
            "--research-input",
            str(research_path),
            "--brief-input",
            str(brief_path),
            "--research-generator",
            "template",
            "--content-generator",
            "template",
        ]
    )
    result = capsys.readouterr()

    assert exit_code == 1
    assert result.out == ""
    assert "product_name" in result.err
    assert "Traceback" not in result.err
    assert not (tmp_path / "data/output").exists()


def test_openai_campaign_metadata_contains_both_prompt_versions(
    tmp_path: Path,
    brief_data: dict[str, str],
    research_data: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAI/OpenAI metadata should expose both independent prompt versions."""
    research_path, brief_path = write_inputs(tmp_path, brief_data, research_data)
    research_input = validate_research_input(research_data)
    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_research_generator.request_openai_research",
        lambda model_input: openai_research_response(
            research_input.trend_signals[0].signal_id
        ),
    )
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input, **kwargs: content_response(),
    )

    package_path = run_campaign_pipeline(
        research_path,
        brief_path,
        tmp_path / "output",
        research_generator_name="openai",
        content_generator_name="openai",
    )
    metadata = json.loads(
        (package_path / "metadata.json").read_text(encoding="utf-8")
    )

    assert PROMPT_VERSION == "4.0"
    assert RESEARCH_PROMPT_VERSION == "1.0"
    assert metadata["content_prompt_version"] == "4.0"
    assert metadata["research_prompt_version"] == "1.0"
