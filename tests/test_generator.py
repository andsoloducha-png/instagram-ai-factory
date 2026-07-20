"""Tests for the public content generation contract."""

import re
from dataclasses import asdict, replace

from instagram_ai_factory.generator import (
    AFFILIATE_DISCLOSURE,
    CAPTION_MAX_LENGTH,
    finalize_caption,
    generate_content_package,
)
from instagram_ai_factory.models import ContentBrief


def make_brief(brief_data: dict[str, str]) -> ContentBrief:
    """Build a validated-shape brief for generator tests."""
    return ContentBrief(**brief_data)


def test_default_generator_uses_template(brief_data: dict[str, str]) -> None:
    """The template generator should remain the offline default."""
    package = generate_content_package(make_brief(brief_data))

    assert package.metadata["generation_method"] == "deterministic_template"


def test_template_generator_can_be_selected_explicitly(
    brief_data: dict[str, str]
) -> None:
    """The template generator should support explicit selection."""
    package = generate_content_package(
        make_brief(brief_data), generator_name="template"
    )

    assert package.metadata["generation_method"] == "deterministic_template"


def test_finalize_caption_truncates_only_long_body() -> None:
    """A long body should fit while preserving the full disclosure and URL."""
    affiliate_url = "https://example.com/affiliate/product"
    caption = finalize_caption("Bardzo długa treść. " * 500, affiliate_url)
    prefix = f"{AFFILIATE_DISCLOSURE}\n\n"
    suffix = f"\n\n{affiliate_url}\n"
    shortened_body = caption[len(prefix) : -len(suffix)]

    assert len(caption) <= CAPTION_MAX_LENGTH
    assert caption.startswith(prefix)
    assert caption.count(AFFILIATE_DISCLOSURE) == 1
    assert caption.endswith(suffix)
    assert caption.count(affiliate_url) == 1
    assert shortened_body
    assert shortened_body == shortened_body.rstrip()


def test_finalize_caption_preserves_short_body() -> None:
    """A short normalized body should not be changed unnecessarily."""
    affiliate_url = "https://example.com/affiliate/product"

    caption = finalize_caption("Krótka, naturalna treść.", affiliate_url)

    assert caption == (
        f"{AFFILIATE_DISCLOSURE}\n\n"
        "Krótka, naturalna treść.\n\n"
        f"{affiliate_url}\n"
    )


def test_finalize_caption_removes_only_leading_disclosure_variants() -> None:
    """Known labels should be removed case-insensitively only at the start."""
    affiliate_url = "https://example.com/affiliate/product"
    variants = (
        "REKLAMA | Link afiliacyjny",
        "REKLAMA",
        "Reklama",
        "#reklama",
        "Materiał reklamowy",
        "Link afiliacyjny",
        "mAtErIaŁ ReKlAmOwY",
    )
    middle_text = "W środku zostaje: reklama, Materiał reklamowy i Link afiliacyjny."

    for variant in variants:
        caption = finalize_caption(
            f"{variant}\n\nTreść.\n\n{middle_text}", affiliate_url
        )

        assert caption.startswith(f"{AFFILIATE_DISCLOSURE}\n\nTreść.")
        assert caption.count(AFFILIATE_DISCLOSURE) == 1
        assert middle_text in caption


def test_template_generator_keeps_affiliate_url_only_in_caption_and_metadata(
    brief_data: dict[str, str]
) -> None:
    """Template output should sanitize URL copies without changing the brief."""
    brief = make_brief(brief_data)
    affiliate_url = brief.affiliate_url
    disclosure = AFFILIATE_DISCLOSURE
    brief_with_url_copies = replace(
        brief,
        niche=f"Niche before {affiliate_url} after {disclosure}",
        product_name=f"Product before {affiliate_url} after",
        product_description=(
            f"Description before {affiliate_url} after {disclosure} {disclosure}"
        ),
        audience=f"Audience before {affiliate_url} after",
        audience_problem=f"Problem {affiliate_url} repeated {affiliate_url} after",
        content_goal=f"Goal before {affiliate_url} after",
        call_to_action=f"CTA before {affiliate_url} after {disclosure}",
    )
    original_brief = asdict(brief_with_url_copies)

    package = generate_content_package(
        brief_with_url_copies, generator_name="template"
    )

    assert affiliate_url not in package.idea
    assert affiliate_url not in package.script
    assert disclosure not in package.idea
    assert disclosure not in package.script
    assert package.caption.startswith(f"{disclosure}\n\n")
    assert package.caption.count(disclosure) == 1
    assert package.caption.count(affiliate_url) == 1
    assert "Description before after" in package.caption
    assert package.metadata == {
        "content_id": package.content_id,
        **original_brief,
        "generation_method": "deterministic_template",
        "template_version": "1.0",
    }
    assert asdict(brief_with_url_copies) == original_brief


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
