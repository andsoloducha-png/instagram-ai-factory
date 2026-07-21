"""Application flow for creating a content package from a brief."""

from pathlib import Path

from instagram_ai_factory.campaign import (
    build_campaign_package,
    create_campaign_id,
    select_research_idea,
    validate_campaign_inputs,
)
from instagram_ai_factory.generator import (
    AFFILIATE_DISCLOSURE,
    GeneratorName,
    generate_content_package,
)
from instagram_ai_factory.research_generator import (
    ResearchGeneratorName,
    create_research_id,
    generate_research,
)
from instagram_ai_factory.research_validation import load_research_input
from instagram_ai_factory.storage import (
    ensure_campaign_output_available,
    write_campaign_package,
    write_content_package,
    write_research_result,
)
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


def run_campaign_pipeline(
    research_input_path: Path,
    brief_input_path: Path,
    output_root: Path,
    *,
    research_generator_name: ResearchGeneratorName = "template",
    content_generator_name: GeneratorName = "template",
    overwrite: bool = False,
) -> Path:
    """Generate research and content in memory, then persist one campaign."""
    research_input = load_research_input(research_input_path)
    brief = load_brief(brief_input_path)
    validate_campaign_inputs(brief, research_input)

    campaign_id = create_campaign_id(brief, research_input)
    ensure_campaign_output_available(
        campaign_id, output_root, overwrite=overwrite
    )
    research_id = create_research_id(research_input)
    research = generate_research(
        research_input,
        generator_name=research_generator_name,
        model_excluded_values=(brief.affiliate_url, AFFILIATE_DISCLOSURE),
    )
    selected_idea = select_research_idea(research, research_id=research_id)
    content = generate_content_package(
        brief,
        generator_name=content_generator_name,
        selected_idea=selected_idea,
        target_platforms=research.platforms,
    )
    campaign = build_campaign_package(
        campaign_id=campaign_id,
        research=research,
        selected_idea=selected_idea,
        content=content,
    )
    return write_campaign_package(campaign, output_root, overwrite=overwrite)
