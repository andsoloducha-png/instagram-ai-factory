"""Tests for the content package CLI."""

import json
from pathlib import Path

import pytest

from instagram_ai_factory.main import main


def test_generate_command_prints_created_package_path(
    tmp_path: Path,
    brief_data: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The generate command should write a package and print its path."""
    input_path = tmp_path / "brief.json"
    output_root = tmp_path / "output"
    input_path.write_text(json.dumps(brief_data), encoding="utf-8")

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
