"""Deterministic content package generation."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict

from instagram_ai_factory.models import ContentBrief, ContentPackage

TEMPLATE_VERSION = "1.0"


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


def generate_content_package(brief: ContentBrief) -> ContentPackage:
    """Generate a content package from deterministic text templates."""
    content_id = create_content_id(brief)
    idea = (
        "# Pomysł na treść\n\n"
        f"Pokaż produkt **{brief.product_name}** w kontekście niszy "
        f"**{brief.niche}**. Materiał jest skierowany do grupy: "
        f"{brief.audience}.\n\n"
        f"Punkt wyjścia: {brief.audience_problem}\n\n"
        f"Cel treści: {brief.content_goal}\n"
    )
    script = (
        "# Scenariusz\n\n"
        f"## Otwarcie\n\n{brief.audience_problem}\n\n"
        "## Rozwinięcie\n\n"
        f"Przedstaw **{brief.product_name}**: {brief.product_description}\n\n"
        "## Zakończenie\n\n"
        f"Podsumuj korzyść dla grupy {brief.audience} i zakończ wezwaniem: "
        f"{brief.call_to_action}\n"
    )
    caption = (
        f"{brief.product_name} może pomóc, gdy: {brief.audience_problem}\n\n"
        f"{brief.product_description}\n\n"
        f"{brief.call_to_action}\n\n"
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
