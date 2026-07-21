"""Filesystem persistence for generated content packages."""

import json
import re
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path

from instagram_ai_factory.models import CampaignPackage, ContentPackage, ResearchResult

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


def ensure_campaign_output_available(
    campaign_id: str,
    output_root: Path,
    *,
    overwrite: bool,
) -> Path:
    """Validate a campaign target before generators perform expensive work."""
    if SAFE_CONTENT_ID.fullmatch(campaign_id) is None:
        raise ValueError("Campaign ID is not safe for use as a directory name.")

    campaign_path = output_root / campaign_id
    if campaign_path.exists() and not campaign_path.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {campaign_path}.")
    if campaign_path.exists() and not overwrite:
        raise FileExistsError(
            f"Campaign package already exists: {campaign_path}. "
            "Use --overwrite to replace it."
        )
    return campaign_path


def _campaign_files(package: CampaignPackage) -> dict[str, str]:
    if package.content.video_plan is None:
        raise ValueError("Campaign package does not contain a video plan.")
    return {
        "research.json": json.dumps(
            research_result_to_dict(package.research),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        "idea.md": package.content.idea,
        "script.md": package.content.script,
        "caption.md": package.content.caption,
        "video_plan.json": json.dumps(
            asdict(package.content.video_plan),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        "metadata.json": json.dumps(
            package.content.metadata,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    }


def write_campaign_package(
    package: CampaignPackage,
    output_root: Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Stage all six files, then replace the campaign directory as one unit."""
    campaign_path = ensure_campaign_output_available(
        package.campaign_id, output_root, overwrite=overwrite
    )
    output_root.mkdir(parents=True, exist_ok=True)
    staged_path = Path(
        tempfile.mkdtemp(prefix=f".{package.campaign_id}-", dir=output_root)
    )
    try:
        for filename, content in _campaign_files(package).items():
            (staged_path / filename).write_text(content, encoding="utf-8")
    except OSError:
        shutil.rmtree(staged_path, ignore_errors=True)
        raise

    try:
        ensure_campaign_output_available(
            package.campaign_id, output_root, overwrite=overwrite
        )
    except (FileExistsError, NotADirectoryError):
        shutil.rmtree(staged_path, ignore_errors=True)
        raise

    if not campaign_path.exists():
        try:
            staged_path.replace(campaign_path)
        except OSError:
            shutil.rmtree(staged_path, ignore_errors=True)
            raise
        return campaign_path

    backup_path = Path(
        tempfile.mkdtemp(
            prefix=f".{package.campaign_id}-backup-", dir=output_root
        )
    )
    backup_path.rmdir()
    campaign_path.replace(backup_path)
    try:
        staged_path.replace(campaign_path)
    except OSError:
        backup_path.replace(campaign_path)
        shutil.rmtree(staged_path, ignore_errors=True)
        raise
    shutil.rmtree(backup_path)
    return campaign_path
