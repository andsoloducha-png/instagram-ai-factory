"""Tests for the content package CLI."""

import json
from pathlib import Path

import pytest

from instagram_ai_factory.main import main
from instagram_ai_factory.openai_generator import OpenAIContentGenerationError


def write_brief(path: Path, brief_data: dict[str, str]) -> None:
    """Write a brief used by CLI tests."""
    path.write_text(json.dumps(brief_data), encoding="utf-8")


def test_generate_command_prints_created_package_path(
    tmp_path: Path,
    brief_data: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The generate command should write a package and print its path."""
    input_path = tmp_path / "brief.json"
    output_root = tmp_path / "output"
    write_brief(input_path, brief_data)

    arguments = [
        "generate",
        "--input",
        str(input_path),
        "--output-dir",
        str(output_root),
    ]

    first_exit_code = main(arguments)
    first_result = capsys.readouterr()
    package_path = Path(first_result.out.strip())

    assert first_exit_code == 0
    assert first_result.err == ""
    assert package_path.parent == output_root
    assert package_path.is_dir()

    caption_path = package_path / "caption.md"
    caption_path.write_text("local edit", encoding="utf-8")

    second_exit_code = main(arguments)
    second_result = capsys.readouterr()

    assert second_exit_code == 1
    assert second_result.out == ""
    assert "already exists" in second_result.err
    assert "Traceback" not in second_result.err
    assert caption_path.read_text(encoding="utf-8") == "local edit"

    overwrite_exit_code = main([*arguments, "--overwrite"])
    overwrite_result = capsys.readouterr()

    assert overwrite_exit_code == 0
    assert overwrite_result.err == ""
    assert Path(overwrite_result.out.strip()) == package_path
    assert caption_path.read_text(encoding="utf-8") != "local edit"


def test_generate_command_accepts_explicit_template_generator(
    tmp_path: Path,
    brief_data: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI should accept explicit selection of the template generator."""
    input_path = tmp_path / "brief.json"
    output_root = tmp_path / "output"
    write_brief(input_path, brief_data)

    exit_code = main(
        [
            "generate",
            "--input",
            str(input_path),
            "--output-dir",
            str(output_root),
            "--generator",
            "template",
        ]
    )
    result = capsys.readouterr()
    package_path = Path(result.out.strip())
    metadata = json.loads(
        (package_path / "metadata.json").read_text(encoding="utf-8")
    )

    assert exit_code == 0
    assert result.err == ""
    assert metadata["generation_method"] == "deterministic_template"


def test_generate_command_accepts_openai_generator(
    tmp_path: Path,
    brief_data: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI should generate the same package shape with OpenAI selected."""
    input_path = tmp_path / "brief.json"
    output_root = tmp_path / "output"
    write_brief(input_path, brief_data)
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(
            {"idea": "Idea", "script": "Script", "caption": "Caption"}
        ),
    )

    exit_code = main(
        [
            "generate",
            "--input",
            str(input_path),
            "--output-dir",
            str(output_root),
            "--generator",
            "openai",
        ]
    )
    result = capsys.readouterr()
    package_path = Path(result.out.strip())

    assert exit_code == 0
    assert result.err == ""
    assert {path.name for path in package_path.iterdir()} == {
        "idea.md",
        "script.md",
        "caption.md",
        "metadata.json",
    }


def test_openai_api_error_is_controlled_without_traceback(
    tmp_path: Path,
    brief_data: dict[str, str],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI should report an OpenAI error without exposing a traceback."""
    input_path = tmp_path / "brief.json"
    write_brief(input_path, brief_data)

    def failing_request(model_input: list[dict[str, str]]) -> str:
        raise OpenAIContentGenerationError("OpenAI API request failed.")

    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        failing_request,
    )

    exit_code = main(
        [
            "generate",
            "--input",
            str(input_path),
            "--output-dir",
            str(tmp_path / "output"),
            "--generator",
            "openai",
        ]
    )
    result = capsys.readouterr()

    assert exit_code == 1
    assert result.out == ""
    assert "OpenAI API request failed" in result.err
    assert "Traceback" not in result.err
