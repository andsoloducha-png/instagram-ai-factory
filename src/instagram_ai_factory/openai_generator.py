"""OpenAI-backed content package generation."""

import json
import os
from dataclasses import asdict

from instagram_ai_factory.generator import (
    create_content_id,
    sanitize_affiliate_url,
    sanitize_brief_text_fields,
)
from instagram_ai_factory.models import ContentBrief, ContentPackage

PROMPT_VERSION = "1.0"
OPENAI_MODEL = "gpt-5.6-sol"
MAX_OUTPUT_TOKENS = 6000
IDEA_MAX_LENGTH = 2000
SCRIPT_MAX_LENGTH = 6000
CAPTION_MAX_LENGTH = 2200
RESPONSE_FIELDS = ("idea", "script", "caption")
RESPONSE_FIELD_LIMITS = {
    "idea": IDEA_MAX_LENGTH,
    "script": SCRIPT_MAX_LENGTH,
    "caption": CAPTION_MAX_LENGTH,
}

SYSTEM_PROMPT = """Create an Instagram affiliate content package in Polish.
Return an idea, a script, and a caption ready for human review.
Use only information from the brief. Do not invent product claims.
Do not include URLs or Markdown links. The application appends the affiliate URL.
Return only data matching the required JSON schema."""

RESPONSE_FORMAT = {
    "type": "json_schema",
    "name": "affiliate_content_package",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "idea": {"type": "string"},
            "script": {"type": "string"},
            "caption": {"type": "string"},
        },
        "required": list(RESPONSE_FIELDS),
        "additionalProperties": False,
    },
}


class OpenAIContentGenerationError(RuntimeError):
    """Raised when OpenAI content cannot be generated safely."""


def build_model_input(brief: ContentBrief) -> list[dict[str, str]]:
    """Build model input without the affiliate URL."""
    safe_brief = sanitize_brief_text_fields(brief)
    model_input = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(safe_brief, ensure_ascii=False, sort_keys=True),
        },
    ]
    if brief.affiliate_url in json.dumps(model_input, ensure_ascii=False):
        raise OpenAIContentGenerationError(
            "Affiliate URL could not be removed from the model input."
        )
    return model_input


def request_openai_content(model_input: list[dict[str, str]]) -> str:
    """Call the OpenAI Responses API and return its structured text output."""
    try:
        from openai import OpenAI, OpenAIError
    except ImportError as error:
        message = "The 'openai' package is not installed."
        raise OpenAIContentGenerationError(message) from error

    try:
        client = OpenAI()
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=model_input,
            text={"format": RESPONSE_FORMAT},
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        return response.output_text
    except OpenAIError as error:
        message = "OpenAI API request failed."
        raise OpenAIContentGenerationError(message) from error


def validate_model_response(raw_response: str) -> dict[str, str]:
    """Validate the JSON returned by the model."""
    try:
        response_data = json.loads(raw_response)
    except (json.JSONDecodeError, TypeError) as error:
        message = "OpenAI returned an invalid content response."
        raise OpenAIContentGenerationError(message) from error

    if not isinstance(response_data, dict):
        raise OpenAIContentGenerationError(
            "OpenAI returned an invalid content response."
        )

    if set(response_data) != set(RESPONSE_FIELDS):
        raise OpenAIContentGenerationError(
            "OpenAI response must contain exactly idea, script, and caption."
        )

    content: dict[str, str] = {}
    for field_name in RESPONSE_FIELDS:
        value = response_data[field_name]
        if not isinstance(value, str) or not value.strip():
            raise OpenAIContentGenerationError(
                f"OpenAI response field '{field_name}' must be a non-empty string."
            )
        stripped_value = value.strip()
        maximum_length = RESPONSE_FIELD_LIMITS[field_name]
        if len(stripped_value) > maximum_length:
            raise OpenAIContentGenerationError(
                f"OpenAI response field '{field_name}' exceeds the maximum length "
                f"of {maximum_length} characters."
            )
        content[field_name] = stripped_value

    return content


def build_caption(caption: str, affiliate_url: str) -> str:
    """Create a clean caption containing the affiliate URL exactly once."""
    caption_without_url = sanitize_affiliate_url(caption, affiliate_url)
    normalized_lines = [
        " ".join(line.split()) for line in caption_without_url.splitlines()
    ]
    cleaned_lines: list[str] = []
    for line in normalized_lines:
        if line:
            cleaned_lines.append(line)
        elif cleaned_lines and cleaned_lines[-1]:
            cleaned_lines.append("")
    while cleaned_lines and not cleaned_lines[-1]:
        cleaned_lines.pop()

    cleaned_caption = "\n".join(cleaned_lines)
    if cleaned_caption:
        return f"{cleaned_caption}\n\n{affiliate_url}\n"
    return f"{affiliate_url}\n"


def generate_openai_content_package(brief: ContentBrief) -> ContentPackage:
    """Generate and map one OpenAI response to the package contract."""
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise OpenAIContentGenerationError(
            "OPENAI_API_KEY is not set in the environment."
        )

    model_input = build_model_input(brief)
    raw_response = request_openai_content(model_input)
    content = validate_model_response(raw_response)
    url_outside_caption = any(
        brief.affiliate_url in content[field_name]
        for field_name in ("idea", "script")
    )
    if url_outside_caption:
        raise OpenAIContentGenerationError(
            "OpenAI returned the affiliate URL outside the caption."
        )

    content_id = create_content_id(brief)
    metadata = {
        "content_id": content_id,
        **asdict(brief),
        "generation_method": "openai",
        "prompt_version": PROMPT_VERSION,
        "model": OPENAI_MODEL,
    }
    caption = build_caption(content["caption"], brief.affiliate_url)

    return ContentPackage(
        content_id=content_id,
        idea=f"{content['idea']}\n",
        script=f"{content['script']}\n",
        caption=caption,
        metadata=metadata,
    )
