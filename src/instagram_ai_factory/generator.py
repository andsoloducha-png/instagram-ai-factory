"""Deterministic content package generation."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict
from typing import Literal

from instagram_ai_factory.models import ContentBrief, ContentPackage

TEMPLATE_VERSION = "1.0"
GeneratorName = Literal["template", "openai"]
GENERATOR_NAMES: tuple[GeneratorName, ...] = ("template", "openai")


def sanitize_affiliate_url(text: str, affiliate_url: str) -> str:
    """Remove every exact occurrence of the affiliate URL from text."""
    if not affiliate_url:
        return text
    return text.replace(affiliate_url, "")


def sanitize_brief_text_fields(brief: ContentBrief) -> dict[str, str]:
    """Copy all non-URL brief fields with the affiliate URL removed."""
    return {
        "niche": sanitize_affiliate_url(brief.niche, brief.affiliate_url),
        "product_name": sanitize_affiliate_url(
            brief.product_name, brief.affiliate_url
        ),
        "product_description": sanitize_affiliate_url(
            brief.product_description, brief.affiliate_url
        ),
        "audience": sanitize_affiliate_url(brief.audience, brief.affiliate_url),
        "audience_problem": sanitize_affiliate_url(
            brief.audience_problem, brief.affiliate_url
        ),
        "content_goal": sanitize_affiliate_url(
            brief.content_goal, brief.affiliate_url
        ),
        "call_to_action": sanitize_affiliate_url(
            brief.call_to_action, brief.affiliate_url
        ),
    }


def create_content_id(brief: ContentBrief) -> str:
    """Create a deterministic identifier safe for directory names."""
    normalized_name = unicodedata.normalize("NFKD", brief.product_name)
    ascii_name = normalized_name.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-") or "content"

    canonical_brief = json.dumps(
        asdict(brief), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(canonical_brief.encode("utf-8")).hexdigest()[:10]

    return f"{slug[:48].rstrip('-')}-{digest}"


def generate_template_content_package(brief: ContentBrief) -> ContentPackage:
    """Generate a content package from deterministic text templates."""
    content_id = create_content_id(brief)
    safe_brief = sanitize_brief_text_fields(brief)
    idea = (
        "# Pomysł na treść\n\n"
        f"Pokaż produkt **{safe_brief['product_name']}** w kontekście niszy "
        f"**{safe_brief['niche']}**. Materiał jest skierowany do grupy: "
        f"{safe_brief['audience']}.\n\n"
        f"Punkt wyjścia: {safe_brief['audience_problem']}\n\n"
        f"Cel treści: {safe_brief['content_goal']}\n"
    )
    script = (
        "# Scenariusz\n\n"
        f"## Otwarcie\n\n{safe_brief['audience_problem']}\n\n"
        "## Rozwinięcie\n\n"
        f"Przedstaw **{safe_brief['product_name']}**: "
        f"{safe_brief['product_description']}\n\n"
        "## Zakończenie\n\n"
        f"Podsumuj korzyść dla grupy {safe_brief['audience']} i zakończ "
        f"wezwaniem: {safe_brief['call_to_action']}\n"
    )
    caption = (
        f"{safe_brief['product_name']} może pomóc, gdy: "
        f"{safe_brief['audience_problem']}\n\n"
        f"{safe_brief['product_description']}\n\n"
        f"{safe_brief['call_to_action']}\n\n"
        f"{brief.affiliate_url}\n"
    )
    metadata = {
        "content_id": content_id,
        **asdict(brief),
        "generation_method": "deterministic_template",
        "template_version": TEMPLATE_VERSION,
    }

    return ContentPackage(
        content_id=content_id,
        idea=idea,
        script=script,
        caption=caption,
        metadata=metadata,
    )


def generate_content_package(
    brief: ContentBrief,
    *,
    generator_name: GeneratorName = "template",
) -> ContentPackage:
    """Generate a package using the selected generator."""
    if generator_name == "template":
        return generate_template_content_package(brief)
    if generator_name == "openai":
        from instagram_ai_factory.openai_generator import (
            generate_openai_content_package,
        )

        return generate_openai_content_package(brief)

    raise ValueError(f"Unsupported generator: {generator_name}.")
