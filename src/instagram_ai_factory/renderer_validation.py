"""Strict validation for successful FFmpeg render reports."""

import math
import re
from dataclasses import asdict, fields
from typing import cast

from instagram_ai_factory.models import FontSource, RenderReport
from instagram_ai_factory.renderer_errors import RenderValidationError

SHA256_PATTERN = re.compile(r"[0-9a-f]{64}")


def _exact_keys(data: dict[str, object]) -> None:
    expected = {field.name for field in fields(RenderReport)}
    if set(data) == expected:
        return
    missing = sorted(expected - set(data))
    additional = sorted(set(data) - expected)
    details = []
    if missing:
        details.append(f"missing: {', '.join(missing)}")
    if additional:
        details.append(f"additional: {', '.join(additional)}")
    raise RenderValidationError(
        f"Invalid render report fields ({'; '.join(details)})."
    )


def _string(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RenderValidationError(
            f"Render report field '{field_name}' must be a non-empty string."
        )
    return value.strip()


def _integer(value: object, field_name: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise RenderValidationError(
            f"Render report field '{field_name}' must be an integer >= {minimum}."
        )
    return value


def _positive_number(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RenderValidationError(
            f"Render report field '{field_name}' must be a positive number."
        )
    try:
        number = float(value)
    except OverflowError as error:
        raise RenderValidationError(
            f"Render report field '{field_name}' must be a positive number."
        ) from error
    if not math.isfinite(number) or number <= 0:
        raise RenderValidationError(
            f"Render report field '{field_name}' must be a positive number."
        )
    return number


def validate_render_report(data: object) -> RenderReport:
    """Validate a closed, secret-free successful-render report."""
    if not isinstance(data, dict):
        raise RenderValidationError("Render report must be an object.")
    report = cast(dict[str, object], data)
    _exact_keys(report)
    if report["renderer_version"] != "1.0":
        raise RenderValidationError("Unsupported renderer_version.")
    if report["status"] != "success":
        raise RenderValidationError("Render report status must be success.")
    if report["output_file"] != "render/reel.mp4":
        raise RenderValidationError("Render output_file must be render/reel.mp4.")
    digest = _string(report["output_sha256"], "output_sha256")
    if SHA256_PATTERN.fullmatch(digest) is None:
        raise RenderValidationError("output_sha256 must be a lowercase SHA-256.")
    width = _integer(report["width"], "width")
    height = _integer(report["height"], "height")
    if (width, height) != (1080, 1920):
        raise RenderValidationError("Rendered resolution must be 1080x1920.")
    fps = _positive_number(report["fps"], "fps")
    if abs(fps - 30.0) > 0.01:
        raise RenderValidationError("Rendered fps must be approximately 30.")
    if report["video_codec"] != "h264":
        raise RenderValidationError("Rendered video codec must be h264.")
    if report["pixel_format"] != "yuv420p":
        raise RenderValidationError("Rendered pixel format must be yuv420p.")
    if report["audio_present"] is not False:
        raise RenderValidationError("Renderer 1.0 output must not contain audio.")
    font_source = report["font_source"]
    if font_source not in {"system", "user"}:
        raise RenderValidationError("Unsupported font_source.")
    return RenderReport(
        renderer_version="1.0",
        campaign_id=_string(report["campaign_id"], "campaign_id"),
        status="success",
        output_file="render/reel.mp4",
        output_sha256=digest,
        output_file_size_bytes=_integer(
            report["output_file_size_bytes"], "output_file_size_bytes"
        ),
        width=width,
        height=height,
        fps=fps,
        duration_seconds=_positive_number(
            report["duration_seconds"], "duration_seconds"
        ),
        video_codec="h264",
        pixel_format="yuv420p",
        audio_present=False,
        scene_count=_integer(report["scene_count"], "scene_count"),
        ffmpeg_version=_string(report["ffmpeg_version"], "ffmpeg_version"),
        font_source=cast(FontSource, font_source),
        transition_duration_seconds=_positive_number(
            report["transition_duration_seconds"],
            "transition_duration_seconds",
        ),
    )


def render_report_to_dict(report: RenderReport) -> dict[str, object]:
    """Return the stable dataclass field order for JSON persistence."""
    return cast(dict[str, object], asdict(report))
