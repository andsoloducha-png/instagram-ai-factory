"""Filesystem persistence for generated content packages."""

import json
import re
from pathlib import Path

from instagram_ai_factory.models import ContentPackage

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
