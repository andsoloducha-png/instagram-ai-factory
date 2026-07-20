"""Application flow for creating a content package from a brief."""

from pathlib import Path

from instagram_ai_factory.generator import GeneratorName, generate_content_package
from instagram_ai_factory.research_generator import (
    ResearchGeneratorName,
    create_research_id,
    generate_research,
)
from instagram_ai_factory.research_validation import load_research_input
from instagram_ai_factory.storage import write_content_package, write_research_result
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


def run_research_pipeline(
    input_path: Path,
    output_root: Path,
    *,
    generator_name: ResearchGeneratorName = "template",
    overwrite: bool = False,
) -> Path:
    """Load, validate, generate and persist one trend research artifact."""
    research_input = load_research_input(input_path)
    result = generate_research(research_input, generator_name=generator_name)
    return write_research_result(
        result,
        output_root,
        research_id=create_research_id(research_input),
        overwrite=overwrite,
    )
