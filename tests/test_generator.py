"""Tests for the public content generation contract."""

import re
from dataclasses import replace

from instagram_ai_factory.generator import generate_content_package
from instagram_ai_factory.models import ContentBrief


def make_brief(brief_data: dict[str, str]) -> ContentBrief:
    """Build a validated-shape brief for generator tests."""
    return ContentBrief(**brief_data)


def test_identical_briefs_generate_identical_content_ids(
    brief_data: dict[str, str]
) -> None:
    """Content identity should be stable for identical briefs."""
    first_id = generate_content_package(make_brief(brief_data)).content_id
    second_id = generate_content_package(make_brief(brief_data)).content_id

    assert first_id == second_id


def test_changing_meaningful_brief_field_changes_content_id(
    brief_data: dict[str, str]
) -> None:
    """A meaningful brief change should produce a different identity."""
    brief = make_brief(brief_data)
    changed_brief = replace(brief, content_goal="Generate qualified clicks.")

    assert generate_content_package(brief).content_id != generate_content_package(
        changed_brief
    ).content_id


def test_long_product_name_keeps_content_id_within_safe_length(
    brief_data: dict[str, str]
) -> None:
    """Long product names should not create excessively long directories."""
    brief = replace(make_brief(brief_data), product_name="planner-" * 200)

    content_id = generate_content_package(brief).content_id

    assert len(content_id) <= 80


def test_unicode_and_symbols_create_filesystem_safe_content_id(
    brief_data: dict[str, str]
) -> None:
    """Unicode and punctuation should be normalized to safe characters."""
    brief = replace(
        make_brief(brief_data), product_name="Zażółć gęślą / 🚀 Planer: 2026?"
    )

    content_id = generate_content_package(brief).content_id

    assert re.fullmatch(r"[a-z0-9-]+", content_id)


def test_symbols_only_product_name_uses_safe_prefix(
    brief_data: dict[str, str]
) -> None:
    """A product name without slug characters should use a safe fallback."""
    brief = replace(make_brief(brief_data), product_name="🚀✨ / ...")

    content_id = generate_content_package(brief).content_id

    assert content_id.startswith("content-")
