"""Loading and validation of affiliate content briefs."""

import ipaddress
import json
import re
from dataclasses import fields
from pathlib import Path
from urllib.parse import urlsplit

from instagram_ai_factory.models import ContentBrief

HOST_LABEL_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


class BriefValidationError(ValueError):
    """Raised when an input brief does not satisfy the data contract."""


def _is_valid_hostname(hostname: str) -> bool:
    """Return whether a hostname is a valid IP address or DNS name."""
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        return True

    hostname_without_final_dot = hostname.removesuffix(".")
    if not hostname_without_final_dot:
        return False

    try:
        ascii_hostname = hostname_without_final_dot.encode("idna").decode("ascii")
    except UnicodeError:
        return False

    if len(ascii_hostname) > 253:
        return False

    return all(
        HOST_LABEL_PATTERN.fullmatch(label) is not None
        for label in ascii_hostname.split(".")
    )


def _is_valid_affiliate_url(url: str) -> bool:
    """Return whether a URL is a well-formed HTTP or HTTPS address."""
    if any(character.isspace() for character in url):
        return False

    try:
        parsed_url = urlsplit(url)
        hostname = parsed_url.hostname
        port = parsed_url.port
    except ValueError:
        return False

    if parsed_url.scheme not in {"http", "https"} or hostname is None:
        return False
    if port is not None and not 1 <= port <= 65535:
        return False

    authority = parsed_url.netloc.rsplit("@", maxsplit=1)[-1]
    if authority.endswith(":"):
        return False

    return _is_valid_hostname(hostname)


def validate_brief(data: object) -> ContentBrief:
    """Validate decoded JSON data and return a content brief."""
    if not isinstance(data, dict):
        raise BriefValidationError("Brief must be a JSON object.")

    required_fields = {field.name for field in fields(ContentBrief)}
    provided_fields = set(data)

    missing_fields = sorted(required_fields - provided_fields)
    if missing_fields:
        names = ", ".join(missing_fields)
        raise BriefValidationError(f"Missing required fields: {names}.")

    unexpected_fields = sorted(provided_fields - required_fields)
    if unexpected_fields:
        names = ", ".join(str(name) for name in unexpected_fields)
        raise BriefValidationError(f"Unexpected fields: {names}.")

    values: dict[str, str] = {}
    for field_name in required_fields:
        value = data[field_name]
        if not isinstance(value, str) or not value.strip():
            raise BriefValidationError(
                f"Field '{field_name}' must be a non-empty string."
            )
        values[field_name] = value.strip()

    if not _is_valid_affiliate_url(values["affiliate_url"]):
        raise BriefValidationError(
            "Field 'affiliate_url' must be a valid HTTP or HTTPS URL."
        )

    return ContentBrief(**values)


def load_brief(path: Path) -> ContentBrief:
    """Load a UTF-8 JSON file and validate its content."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        message = "Brief file must contain valid UTF-8 JSON."
        raise BriefValidationError(message) from error

    return validate_brief(data)
