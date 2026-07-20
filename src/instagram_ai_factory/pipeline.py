"""Application flow for creating a content package from a brief."""

from pathlib import Path

from instagram_ai_factory.generator import GeneratorName, generate_content_package
from instagram_ai_factory.storage import write_content_package
from instagram_ai_factory.validation import load_brief


def run_pipeline(
    input_path: Path,
    output_root: Path,
    *,
    generator_name: GeneratorName = "template",
    overwrite: bool = False,
) -> Path:
    """Load, validate, generate and persist one content package."""
    brief = load_brief(input_path)
    package = generate_content_package(brief, generator_name=generator_name)
    return write_content_package(package, output_root, overwrite=overwrite)
