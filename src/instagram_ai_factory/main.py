"""Command-line interface for Instagram AI Factory."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from instagram_ai_factory.asset_errors import AssetPipelineError
from instagram_ai_factory.asset_pipeline import prepare_assets
from instagram_ai_factory.campaign import CampaignValidationError
from instagram_ai_factory.ffmpeg_renderer import render_video
from instagram_ai_factory.generator import GENERATOR_NAMES
from instagram_ai_factory.openai_generator import OpenAIContentGenerationError
from instagram_ai_factory.openai_research_generator import (
    OpenAIResearchGenerationError,
)
from instagram_ai_factory.pipeline import (
    run_campaign_pipeline,
    run_pipeline,
    run_research_pipeline,
)
from instagram_ai_factory.render_errors import RenderPlanError
from instagram_ai_factory.render_plan import build_render_plan
from instagram_ai_factory.renderer_errors import RendererError
from instagram_ai_factory.research_generator import RESEARCH_GENERATOR_NAMES
from instagram_ai_factory.research_validation import ResearchValidationError
from instagram_ai_factory.validation import BriefValidationError
from instagram_ai_factory.video_plan import VideoPlanValidationError

READY_MESSAGE = "Instagram AI Factory – MVP environment ready"


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(prog="instagram-ai-factory")
    subparsers = parser.add_subparsers(dest="command")

    generate_parser = subparsers.add_parser(
        "generate", description="Generate an affiliate content package."
    )
    generate_parser.add_argument(
        "--input", required=True, type=Path, help="Path to a JSON brief."
    )
    generate_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/output"),
        help="Root directory for generated packages (default: data/output).",
    )
    generate_parser.add_argument(
        "--generator",
        choices=GENERATOR_NAMES,
        default="template",
        help="Content generator to use (default: template).",
    )
    generate_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacing files in an existing package.",
    )

    research_parser = subparsers.add_parser(
        "research", description="Rank five ideas from manual trend signals."
    )
    research_parser.add_argument(
        "--input", required=True, type=Path, help="Path to a research JSON input."
    )
    research_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/output"),
        help="Root directory for research results (default: data/output).",
    )
    research_parser.add_argument(
        "--generator",
        choices=RESEARCH_GENERATOR_NAMES,
        default="template",
        help="Research generator to use (default: template).",
    )
    research_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacing an existing research result.",
    )

    campaign_parser = subparsers.add_parser(
        "create-content",
        description="Create one campaign from research and a content brief.",
    )
    campaign_parser.add_argument(
        "--research-input",
        required=True,
        type=Path,
        help="Path to a research JSON input.",
    )
    campaign_parser.add_argument(
        "--brief-input",
        required=True,
        type=Path,
        help="Path to a content brief JSON input.",
    )
    campaign_parser.add_argument(
        "--research-generator",
        choices=RESEARCH_GENERATOR_NAMES,
        default="template",
        help="Research generator to use (default: template).",
    )
    campaign_parser.add_argument(
        "--content-generator",
        choices=GENERATOR_NAMES,
        default="template",
        help="Content generator to use (default: template).",
    )
    campaign_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacing an existing campaign package.",
    )

    assets_parser = subparsers.add_parser(
        "prepare-assets",
        description="Materialize scene assets for an existing campaign.",
    )
    assets_parser.add_argument(
        "--campaign-dir",
        required=True,
        type=Path,
        help="Path to a campaign containing video_plan.json.",
    )
    assets_parser.add_argument(
        "--provider",
        choices=("fixture", "pexels"),
        default="fixture",
        help="Stock provider to use (default: fixture).",
    )
    assets_parser.add_argument(
        "--product-assets",
        type=Path,
        help="Optional directory containing local product images.",
    )
    assets_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly replace an existing asset package atomically.",
    )
    assets_parser.add_argument(
        "--require-all-assets",
        action="store_true",
        help="Fail if any scene is deferred, missing or failed.",
    )
    assets_parser.add_argument(
        "--max-candidates",
        type=int,
        default=5,
        help="Maximum Pexels search results from 1 to 20 (default: 5).",
    )

    render_parser = subparsers.add_parser(
        "build-render-plan",
        description="Build the final deterministic contract before rendering.",
    )
    render_parser.add_argument(
        "--campaign-dir",
        required=True,
        type=Path,
        help="Path to a campaign with video and asset plans.",
    )
    render_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly replace an existing render_plan.json atomically.",
    )
    render_parser.add_argument(
        "--require-all-assets",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Require every scene asset (default: true).",
    )

    video_renderer_parser = subparsers.add_parser(
        "render-video",
        description="Render and validate a silent vertical MP4 with FFmpeg.",
    )
    video_renderer_parser.add_argument(
        "--campaign-dir",
        required=True,
        type=Path,
        help="Path to a campaign containing render_plan.json.",
    )
    video_renderer_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly replace an existing render/ directory atomically.",
    )
    video_renderer_parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep intermediate render files for local debugging.",
    )
    video_renderer_parser.add_argument(
        "--font-file",
        type=Path,
        help="Optional local .ttf or .otf font path.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command is None:
        print(READY_MESSAGE)
        return 0

    try:
        if args.command == "generate":
            result_path = run_pipeline(
                args.input,
                args.output_dir,
                generator_name=args.generator,
                overwrite=args.overwrite,
            )
        elif args.command == "research":
            result_path = run_research_pipeline(
                args.input,
                args.output_dir,
                generator_name=args.generator,
                overwrite=args.overwrite,
            )
        elif args.command == "create-content":
            result_path = run_campaign_pipeline(
                args.research_input,
                args.brief_input,
                Path("data/output"),
                research_generator_name=args.research_generator,
                content_generator_name=args.content_generator,
                overwrite=args.overwrite,
            )
        elif args.command == "prepare-assets":
            result_path = prepare_assets(
                args.campaign_dir,
                provider=args.provider,
                product_assets=args.product_assets,
                overwrite=args.overwrite,
                require_all_assets=args.require_all_assets,
                max_candidates=args.max_candidates,
            )
        elif args.command == "build-render-plan":
            result_path = build_render_plan(
                args.campaign_dir,
                overwrite=args.overwrite,
                require_all_assets=args.require_all_assets,
            )
        else:
            result_path = render_video(
                args.campaign_dir,
                overwrite=args.overwrite,
                keep_temp=args.keep_temp,
                font_file=args.font_file,
            )
    except (
        BriefValidationError,
        CampaignValidationError,
        OpenAIContentGenerationError,
        ResearchValidationError,
        OpenAIResearchGenerationError,
        VideoPlanValidationError,
        FileExistsError,
        OSError,
        AssetPipelineError,
        RenderPlanError,
        RendererError,
    ) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(result_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
