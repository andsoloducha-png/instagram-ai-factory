"""Deterministic content package generation."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict
from typing import Literal

from instagram_ai_factory.models import (
    ContentBrief,
    ContentPackage,
    Platform,
    SelectedResearchIdea,
)

TEMPLATE_VERSION = "1.0"
AFFILIATE_DISCLOSURE = "REKLAMA | Link afiliacyjny"
CAPTION_MAX_LENGTH = 2200
LEADING_DISCLOSURE_VARIANTS = (
    AFFILIATE_DISCLOSURE,
    "Materiał reklamowy",
    "Link afiliacyjny",
    "#reklama",
    "REKLAMA",
)
GeneratorName = Literal["template", "openai"]
GENERATOR_NAMES: tuple[GeneratorName, ...] = ("template", "openai")


def sanitize_affiliate_url(text: str, affiliate_url: str) -> str:
    """Remove every exact occurrence of the affiliate URL from text."""
    if not affiliate_url:
        return text
    return text.replace(affiliate_url, "")


def sanitize_managed_caption_values(text: str, affiliate_url: str) -> str:
    """Remove values that the application adds to the final caption."""
    text_without_url = sanitize_affiliate_url(text, affiliate_url)
    return text_without_url.replace(AFFILIATE_DISCLOSURE, "")


def sanitize_brief_text_fields(brief: ContentBrief) -> dict[str, str]:
    """Copy brief text without values managed by the application."""
    return {
        "niche": sanitize_managed_caption_values(brief.niche, brief.affiliate_url),
        "product_name": sanitize_managed_caption_values(
            brief.product_name, brief.affiliate_url
        ),
        "product_description": sanitize_managed_caption_values(
            brief.product_description, brief.affiliate_url
        ),
        "audience": sanitize_managed_caption_values(
            brief.audience, brief.affiliate_url
        ),
        "audience_problem": sanitize_managed_caption_values(
            brief.audience_problem, brief.affiliate_url
        ),
        "content_goal": sanitize_managed_caption_values(
            brief.content_goal, brief.affiliate_url
        ),
        "call_to_action": sanitize_managed_caption_values(
            brief.call_to_action, brief.affiliate_url
        ),
    }


def selected_research_idea_to_dict(
    selected_idea: SelectedResearchIdea,
    affiliate_url: str,
) -> dict[str, object]:
    """Copy selected research context without application-managed caption values."""
    sanitized: dict[str, object] = {}
    for field_name, value in asdict(selected_idea).items():
        if isinstance(value, str):
            sanitized[field_name] = sanitize_managed_caption_values(
                value, affiliate_url
            )
        else:
            sanitized[field_name] = value
    return sanitized


def remove_leading_disclosures(caption: str) -> str:
    """Remove known disclosure labels only from the start of a caption."""
    cleaned_caption = caption.lstrip()
    while cleaned_caption:
        folded_caption = cleaned_caption.casefold()
        for disclosure in LEADING_DISCLOSURE_VARIANTS:
            if not folded_caption.startswith(disclosure.casefold()):
                continue

            remainder = cleaned_caption[len(disclosure) :]
            if remainder and remainder[0].isalnum():
                continue

            cleaned_caption = remainder.lstrip(" \t\r\n:|-–—")
            break
        else:
            return cleaned_caption
    return cleaned_caption


def finalize_caption(caption: str, affiliate_url: str) -> str:
    """Build a normalized caption with one disclosure and one affiliate URL."""
    caption_without_url = sanitize_affiliate_url(caption, affiliate_url)
    caption_body = remove_leading_disclosures(caption_without_url)
    normalized_lines = [" ".join(line.split()) for line in caption_body.splitlines()]
    cleaned_lines: list[str] = []
    for line in normalized_lines:
        if line:
            cleaned_lines.append(line)
        elif cleaned_lines and cleaned_lines[-1]:
            cleaned_lines.append("")
    while cleaned_lines and not cleaned_lines[-1]:
        cleaned_lines.pop()

    cleaned_caption = "\n".join(cleaned_lines)
    prefix = f"{AFFILIATE_DISCLOSURE}\n\n"
    suffix = f"\n\n{affiliate_url}\n"
    caption_without_body = f"{AFFILIATE_DISCLOSURE}\n\n{affiliate_url}\n"
    if len(caption_without_body) > CAPTION_MAX_LENGTH:
        raise ValueError("Affiliate URL is too long for the final caption.")

    available_body_length = CAPTION_MAX_LENGTH - len(prefix) - len(suffix)
    shortened_caption = cleaned_caption[: max(available_body_length, 0)].rstrip()
    if shortened_caption:
        return f"{prefix}{shortened_caption}{suffix}"
    return caption_without_body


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


def generate_template_content_package(
    brief: ContentBrief,
    selected_idea: SelectedResearchIdea | None = None,
    target_platforms: tuple[Platform, ...] | None = None,
) -> ContentPackage:
    """Generate a content package from deterministic text templates."""
    content_id = create_content_id(brief)
    safe_brief = sanitize_brief_text_fields(brief)
    if selected_idea is None:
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
        caption_body = (
            f"{safe_brief['product_name']} może pomóc, gdy: "
            f"{safe_brief['audience_problem']}\n\n"
            f"{safe_brief['product_description']}\n\n"
            f"{safe_brief['call_to_action']}"
        )
    else:
        research = selected_research_idea_to_dict(
            selected_idea, brief.affiliate_url
        )
        idea = (
            "# Pomysł na treść\n\n"
            f"## {research['title']}\n\n"
            f"{research['concept']}\n\n"
            f"Kąt treści: `{research['content_angle']}`.\n\n"
            f"Uzasadnienie researchu: {research['rationale']}\n"
        )
        script = (
            "# Scenariusz\n\n"
            f"## Hook\n\n{research['hook']}\n\n"
            f"## Kąt treści\n\n{research['content_angle']}\n\n"
            f"## Rozwinięcie\n\n{research['concept']}\n\n"
            f"Przedstaw **{safe_brief['product_name']}**: "
            f"{safe_brief['product_description']}\n\n"
            "## Zakończenie\n\n"
            f"{safe_brief['call_to_action']}\n"
        )
        caption_body = (
            f"{research['hook']}\n\n"
            f"{research['concept']}\n\n"
            f"{safe_brief['call_to_action']}"
        )
    caption = finalize_caption(caption_body, brief.affiliate_url)
    metadata = {
        "content_id": content_id,
        **asdict(brief),
        "generation_method": "deterministic_template",
        "template_version": TEMPLATE_VERSION,
    }
    video_plan = None
    if selected_idea is not None:
        from instagram_ai_factory.video_plan import generate_template_video_plan

        video_plan = generate_template_video_plan(
            brief,
            selected_idea,
            target_platforms or ("instagram",),
        )

    return ContentPackage(
        content_id=content_id,
        idea=idea,
        script=script,
        caption=caption,
        metadata=metadata,
        video_plan=video_plan,
    )


def generate_content_package(
    brief: ContentBrief,
    *,
    generator_name: GeneratorName = "template",
    selected_idea: SelectedResearchIdea | None = None,
    target_platforms: tuple[Platform, ...] | None = None,
) -> ContentPackage:
    """Generate a package using the selected generator."""
    if generator_name == "template":
        return generate_template_content_package(
            brief, selected_idea, target_platforms
        )
    if generator_name == "openai":
        from instagram_ai_factory.openai_generator import (
            generate_openai_content_package,
        )

        return generate_openai_content_package(
            brief, selected_idea, target_platforms
        )

    raise ValueError(f"Unsupported generator: {generator_name}.")
