"""Tests for brief loading and validation."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from instagram_ai_factory.validation import (
    BriefValidationError,
    load_brief,
    validate_brief,
)


def test_load_brief_reads_valid_json(
    tmp_path: Path, brief_data: dict[str, str]
) -> None:
    """A complete JSON object should become a validated brief."""
    input_path = tmp_path / "brief.json"
    input_path.write_text(json.dumps(brief_data), encoding="utf-8")

    brief = load_brief(input_path)

    assert asdict(brief) == brief_data


def test_load_brief_rejects_missing_required_field(
    tmp_path: Path, brief_data: dict[str, str]
) -> None:
    """A missing contract field should produce a clear validation error."""
    brief_data.pop("audience")
    input_path = tmp_path / "brief.json"
    input_path.write_text(json.dumps(brief_data), encoding="utf-8")

    with pytest.raises(BriefValidationError, match="Missing required fields: audience"):
        load_brief(input_path)


@pytest.mark.parametrize(
    "affiliate_url",
    [
        "https://exa mple.com/path",
        "https://.",
        "https://example.com:invalid/path",
        "https://[::1",
        "ftp://example.com",
        "https:///path-without-host",
    ],
)
def test_validate_brief_rejects_invalid_affiliate_url(
    brief_data: dict[str, str], affiliate_url: str
) -> None:
    """Malformed and unsupported affiliate URLs should be rejected safely."""
    brief_data["affiliate_url"] = affiliate_url

    with pytest.raises(
        BriefValidationError, match="must be a valid HTTP or HTTPS URL"
    ):
        validate_brief(brief_data)


@pytest.mark.parametrize(
    "affiliate_url",
    [
        "http://example.com/product",
        "https://example.com/product?ref=affiliate",
        "https://example.com:8443/product",
    ],
)
def test_validate_brief_accepts_valid_http_urls(
    brief_data: dict[str, str], affiliate_url: str
) -> None:
    """Valid HTTP and HTTPS affiliate URLs should satisfy the contract."""
    brief_data["affiliate_url"] = affiliate_url

    brief = validate_brief(brief_data)

    assert brief.affiliate_url == affiliate_url
