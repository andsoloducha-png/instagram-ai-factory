"""Command-line interface for Instagram AI Factory."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from instagram_ai_factory.pipeline import run_pipeline
from instagram_ai_factory.validation import BriefValidationError

READY_MESSAGE = "Instagram AI Factory – MVP environment ready"


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(prog="instagram-ai-factory")
    subparsers = parser.add_subparsers(dest="command")

    generate_parser = subparsers.add_parser(
        "generate", description="Generate a deterministic content package."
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
        "--overwrite",
        action="store_true",
        help="Explicitly allow replacing files in an existing package.",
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
        package_path = run_pipeline(
            args.input,
            args.output_dir,
            overwrite=args.overwrite,
        )
    except (BriefValidationError, FileExistsError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(package_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
