"""Tests for content package generation and persistence."""

import json
import re
from pathlib import Path

import pytest

from instagram_ai_factory.pipeline import run_pipeline


def write_brief(path: Path, brief_data: dict[str, str]) -> None:
    """Write test brief data as JSON."""
    path.write_text(json.dumps(brief_data), encoding="utf-8")


def test_pipeline_generates_four_expected_files(
    tmp_path: Path, brief_data: dict[str, str]
) -> None:
    """A valid brief should produce the complete content package."""
    input_path = tmp_path / "brief.json"
    write_brief(input_path, brief_data)

    package_path = run_pipeline(input_path, tmp_path / "output")

    assert {path.name for path in package_path.iterdir()} == {
        "idea.md",
        "script.md",
        "caption.md",
        "metadata.json",
    }
    assert re.fullmatch(r"[a-z0-9-]+", package_path.name)
    assert brief_data["affiliate_url"] not in (package_path / "idea.md").read_text(
        encoding="utf-8"
    )
    assert brief_data["affiliate_url"] not in (
        package_path / "script.md"
    ).read_text(encoding="utf-8")
    assert brief_data["affiliate_url"] in (package_path / "caption.md").read_text(
        encoding="utf-8"
    )


def test_metadata_contains_brief_and_content_id(
    tmp_path: Path, brief_data: dict[str, str]
) -> None:
    """Metadata should preserve the brief contract and generated ID."""
    input_path = tmp_path / "brief.json"
    write_brief(input_path, brief_data)

    package_path = run_pipeline(input_path, tmp_path / "output")
    metadata = json.loads(
        (package_path / "metadata.json").read_text(encoding="utf-8")
    )

    assert metadata["content_id"] == package_path.name
    assert metadata["affiliate_url"] == brief_data["affiliate_url"]
    assert metadata["generation_method"] == "deterministic_template"
    assert metadata["template_version"] == "1.0"
    for field_name, value in brief_data.items():
        assert metadata[field_name] == value


def test_pipeline_prevents_implicit_overwrite(
    tmp_path: Path, brief_data: dict[str, str]
) -> None:
    """An existing deterministic package should require explicit overwrite."""
    input_path = tmp_path / "brief.json"
    output_root = tmp_path / "output"
    write_brief(input_path, brief_data)
    package_path = run_pipeline(input_path, output_root)
    caption_path = package_path / "caption.md"
    caption_path.write_text("local edit", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        run_pipeline(input_path, output_root)

    run_pipeline(input_path, output_root, overwrite=True)
    assert caption_path.read_text(encoding="utf-8") != "local edit"
