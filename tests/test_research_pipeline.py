"""Tests for research persistence and CLI behavior."""

import json
from pathlib import Path

import pytest

from instagram_ai_factory.main import main
from instagram_ai_factory.pipeline import run_research_pipeline
from instagram_ai_factory.research_validation import validate_research_input


def write_research(path: Path, research_data: dict[str, object]) -> None:
    """Write a research input used by pipeline and CLI tests."""
    path.write_text(json.dumps(research_data), encoding="utf-8")


def openai_research_response(signal_id: str) -> str:
    """Return a valid mocked five-idea response for the CLI boundary."""
    angles = (
        "educational",
        "problem_solution",
        "storytelling",
        "comparison",
        "myth_busting",
    )
    ideas = [
        {
            "title": f"Idea {index}",
            "concept": f"Concept {index}",
            "hook": f"Hook {index}",
            "content_angle": angle,
            "supporting_signal_ids": [signal_id],
            "scores": {
                "trend_fit": 80,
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


def test_research_pipeline_writes_deterministic_json(
    tmp_path: Path, research_data: dict[str, object]
) -> None:
    """A template run should write only the documented research artifact."""
    input_path = tmp_path / "research-input.json"
    write_research(input_path, research_data)

    result_path = run_research_pipeline(input_path, tmp_path / "output")
    data = json.loads((result_path / "research.json").read_text(encoding="utf-8"))

    assert {path.name for path in result_path.iterdir()} == {"research.json"}
    assert data["market"] == "PL"
    assert data["platforms"] == ["instagram", "tiktok"]
    assert len(data["analyzed_signals"]) == 2
    assert len(data["ideas"]) == 5
    assert sum(idea["recommended"] for idea in data["ideas"]) == 1
    assert data["recommended_idea_id"] in {
        idea["idea_id"] for idea in data["ideas"]
    }
    assert data["generation_method"] == "deterministic_template"
    assert "prompt_version" not in data


def test_research_pipeline_requires_explicit_overwrite(
    tmp_path: Path, research_data: dict[str, object]
) -> None:
    """The same deterministic artifact should not be overwritten implicitly."""
    input_path = tmp_path / "research-input.json"
    output_root = tmp_path / "output"
    write_research(input_path, research_data)
    result_path = run_research_pipeline(input_path, output_root)
    research_json = result_path / "research.json"
    research_json.write_text("local edit", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        run_research_pipeline(input_path, output_root)
    assert research_json.read_text(encoding="utf-8") == "local edit"

    run_research_pipeline(input_path, output_root, overwrite=True)
    assert research_json.read_text(encoding="utf-8") != "local edit"


def test_research_cli_template_and_overwrite(
    tmp_path: Path,
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Template CLI should print its path and expose controlled overwrite errors."""
    input_path = tmp_path / "research-input.json"
    output_root = tmp_path / "output"
    write_research(input_path, research_data)
    arguments = [
        "research",
        "--input",
        str(input_path),
        "--output-dir",
        str(output_root),
        "--generator",
        "template",
    ]

    assert main(arguments) == 0
    first = capsys.readouterr()
    result_path = Path(first.out.strip())
    assert first.err == ""
    assert (result_path / "research.json").is_file()

    assert main(arguments) == 1
    second = capsys.readouterr()
    assert "already exists" in second.err
    assert "Traceback" not in second.err

    assert main([*arguments, "--overwrite"]) == 0
    overwrite = capsys.readouterr()
    assert overwrite.err == ""
    assert Path(overwrite.out.strip()) == result_path


def test_research_cli_openai_uses_mock_only(
    tmp_path: Path,
    research_data: dict[str, object],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAI CLI should be testable without any real network request."""
    input_path = tmp_path / "research-input.json"
    write_research(input_path, research_data)
    research_input = validate_research_input(research_data)
    monkeypatch.setenv("OPENAI_API_KEY", "configured-for-test")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_research_generator.request_openai_research",
        lambda model_input: openai_research_response(
            research_input.trend_signals[0].signal_id
        ),
    )

    exit_code = main(
        [
            "research",
            "--input",
            str(input_path),
            "--output-dir",
            str(tmp_path / "output"),
            "--generator",
            "openai",
        ]
    )
    result = capsys.readouterr()
    data = json.loads(
        (Path(result.out.strip()) / "research.json").read_text(encoding="utf-8")
    )

    assert exit_code == 0
    assert result.err == ""
    assert data["generation_method"] == "openai"
    assert data["prompt_version"] == "1.0"
