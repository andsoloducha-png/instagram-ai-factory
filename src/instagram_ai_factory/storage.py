"""Filesystem persistence for generated content packages."""

import json
import re
from dataclasses import asdict
from pathlib import Path

from instagram_ai_factory.models import ContentPackage, ResearchResult

SAFE_CONTENT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,78}[a-z0-9]")


def write_content_package(
    package: ContentPackage,
    output_root: Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Write a package to a safe directory without implicit overwrites."""
    if SAFE_CONTENT_ID.fullmatch(package.content_id) is None:
        raise ValueError("Content ID is not safe for use as a directory name.")

    package_path = output_root / package.content_id
    if package_path.exists() and not overwrite:
        raise FileExistsError(
            f"Content package already exists: {package_path}. "
            "Use --overwrite to replace its files."
        )
    if package_path.exists() and not package_path.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {package_path}.")

    package_path.mkdir(parents=True, exist_ok=overwrite)
    files = {
        "idea.md": package.idea,
        "script.md": package.script,
        "caption.md": package.caption,
        "metadata.json": json.dumps(
            package.metadata, ensure_ascii=False, indent=2, sort_keys=True
        )
        + "\n",
    }
    for filename, content in files.items():
        (package_path / filename).write_text(content, encoding="utf-8")

    return package_path


def research_result_to_dict(result: ResearchResult) -> dict[str, object]:
    """Map a result to the documented deterministic JSON contract."""
    data: dict[str, object] = {
        "market": result.market,
        "platforms": list(result.platforms),
        "analyzed_signals": [asdict(signal) for signal in result.analyzed_signals],
        "ideas": [asdict(idea) for idea in result.ideas],
        "recommended_idea_id": result.recommended_idea_id,
        "generation_method": result.generation_method,
    }
    if result.prompt_version is not None:
        data["prompt_version"] = result.prompt_version
    return data


def write_research_result(
    result: ResearchResult,
    output_root: Path,
    *,
    research_id: str,
    overwrite: bool = False,
) -> Path:
    """Write research.json to a safe directory without implicit overwrites."""
    if SAFE_CONTENT_ID.fullmatch(research_id) is None:
        raise ValueError("Research ID is not safe for use as a directory name.")

    result_path = output_root / research_id
    if result_path.exists() and not overwrite:
        raise FileExistsError(
            f"Research result already exists: {result_path}. "
            "Use --overwrite to replace it."
        )
    if result_path.exists() and not result_path.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {result_path}.")

    result_path.mkdir(parents=True, exist_ok=overwrite)
    research_json = json.dumps(
        research_result_to_dict(result),
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    (result_path / "research.json").write_text(
        f"{research_json}\n", encoding="utf-8"
    )
    return result_path
