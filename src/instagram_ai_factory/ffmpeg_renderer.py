"""Safe deterministic FFmpeg renderer for validated render plans."""

import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import textwrap
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path, PurePosixPath
from typing import cast

from instagram_ai_factory.models import (
    FontSource,
    RenderPlan,
    RenderReport,
    RenderScene,
)
from instagram_ai_factory.render_errors import (
    RenderPlanValidationError as RenderPlanContractError,
)
from instagram_ai_factory.render_validation import validate_render_plan
from instagram_ai_factory.renderer_errors import (
    FFmpegCapabilityError,
    FFmpegNotFoundError,
    FFprobeNotFoundError,
    MissingRenderFontError,
    RendererError,
    RenderExecutionError,
    RenderInputError,
    RenderMediaProbeError,
    RenderOutputExistsError,
    RenderValidationError,
)
from instagram_ai_factory.renderer_validation import (
    render_report_to_dict,
    validate_render_report,
)

RENDERER_VERSION = "1.0"
TRANSITION_DURATION_SECONDS = 0.30
OUTPUT_CRF = 22
OUTPUT_PRESET = "fast"
PROBE_TIMEOUT_SECONDS = 15
SCENE_RENDER_TIMEOUT_SECONDS = 180
FINAL_COMPOSE_TIMEOUT_SECONDS = 300
DURATION_TOLERANCE_SECONDS = 0.10
REQUIRED_FILTERS = {"scale", "crop", "pad", "drawtext", "concat", "xfade", "color"}
SUPPORTED_H264_ENCODERS = (
    "libx264",
    "h264_nvenc",
    "h264_qsv",
    "h264_videotoolbox",
)
TRANSITION_NAMES = {
    "fade": "fade",
    "zoom": "zoomin",
    "slide": "slideleft",
}
ProcessRunner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True, slots=True)
class FFmpegTools:
    """Validated executable paths and selected encoding capability."""

    ffmpeg: str
    ffprobe: str
    ffmpeg_version: str
    h264_encoder: str


@dataclass(frozen=True, slots=True)
class MediaProbe:
    """Small trusted projection of ffprobe JSON."""

    video_stream_count: int
    audio_stream_count: int
    width: int
    height: int
    duration_seconds: float | None
    codec_name: str
    pixel_format: str | None
    fps: float | None


@dataclass(frozen=True, slots=True)
class ResolvedFont:
    """Validated local font without persisting its absolute path."""

    path: Path
    source: FontSource


def _run_process(
    arguments: list[str],
    *,
    timeout: int,
    error_type: type[RendererError],
    message: str,
    runner: ProcessRunner | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one bounded non-shell process and expose only a safe domain error."""
    process_runner = runner or subprocess.run
    try:
        result = process_runner(
            arguments,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise error_type(f"{message} Process timed out.") from error
    except OSError as error:
        raise error_type(message) from error
    if result.returncode != 0:
        raise error_type(message)
    return result


def preflight_ffmpeg(
    *,
    runner: ProcessRunner | None = None,
) -> FFmpegTools:
    """Locate FFmpeg tools and verify the fixed MVP capabilities."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise FFmpegNotFoundError(
            "ffmpeg was not found on PATH. Install it locally before rendering."
        )
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise FFprobeNotFoundError(
            "ffprobe was not found on PATH. Install it locally before rendering."
        )
    ffmpeg_version_result = _run_process(
        [ffmpeg, "-version"],
        timeout=PROBE_TIMEOUT_SECONDS,
        error_type=FFmpegCapabilityError,
        message="Could not read the local ffmpeg version.",
        runner=runner,
    )
    _run_process(
        [ffprobe, "-version"],
        timeout=PROBE_TIMEOUT_SECONDS,
        error_type=FFmpegCapabilityError,
        message="Could not read the local ffprobe version.",
        runner=runner,
    )
    encoders = _run_process(
        [ffmpeg, "-hide_banner", "-encoders"],
        timeout=PROBE_TIMEOUT_SECONDS,
        error_type=FFmpegCapabilityError,
        message="Could not inspect FFmpeg encoders.",
        runner=runner,
    )
    encoder_output = f"{encoders.stdout}\n{encoders.stderr}"
    h264_encoder = next(
        (name for name in SUPPORTED_H264_ENCODERS if name in encoder_output),
        None,
    )
    if h264_encoder is None:
        raise FFmpegCapabilityError(
            "FFmpeg lacks a supported H.264 encoder (libx264 preferred)."
        )
    filters = _run_process(
        [ffmpeg, "-hide_banner", "-filters"],
        timeout=PROBE_TIMEOUT_SECONDS,
        error_type=FFmpegCapabilityError,
        message="Could not inspect FFmpeg filters.",
        runner=runner,
    )
    filter_output = f"{filters.stdout}\n{filters.stderr}"
    missing_filters = sorted(
        name for name in REQUIRED_FILTERS if name not in filter_output
    )
    if missing_filters:
        raise FFmpegCapabilityError(
            f"FFmpeg lacks required filters: {', '.join(missing_filters)}."
        )
    version_lines = ffmpeg_version_result.stdout.splitlines()
    version = (version_lines[0] if version_lines else "ffmpeg version unknown")[:200]
    return FFmpegTools(
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        ffmpeg_version=version,
        h264_encoder=h264_encoder,
    )


def resolve_render_font(font_file: Path | None = None) -> ResolvedFont:
    """Resolve one allowlisted user or common system font."""
    if font_file is not None:
        try:
            path = font_file.resolve(strict=True)
        except OSError as error:
            raise MissingRenderFontError(
                "The selected render font does not exist."
            ) from error
        if not path.is_file() or path.suffix.casefold() not in {".ttf", ".otf"}:
            raise MissingRenderFontError(
                "--font-file must point to a local .ttf or .otf file."
            )
        return ResolvedFont(path=path, source="user")

    windows_root = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    candidates = (
        windows_root / "segoeui.ttf",
        windows_root / "arial.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    )
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_file():
            return ResolvedFont(path=resolved, source="system")
    raise MissingRenderFontError(
        "No supported system font was found. Use --font-file with .ttf or .otf."
    )


def wrap_screen_text(text: str) -> str:
    """Wrap normalized text to at most three lines without splitting words."""
    normalized = " ".join(text.split())
    lines = textwrap.wrap(
        normalized,
        width=28,
        break_long_words=False,
        break_on_hyphens=False,
    )
    if len(lines) > 3:
        adaptive_width = max(28, (len(normalized) + 2) // 3)
        lines = textwrap.wrap(
            normalized,
            width=adaptive_width,
            break_long_words=False,
            break_on_hyphens=False,
        )
    return "\n".join(lines[:3])


def text_y_expression(position: str, *, safe_zone: bool) -> str:
    """Map the contract position to a fixed vertical safe-zone expression."""
    if position == "top":
        return "200" if safe_zone else "80"
    if position == "center":
        return "(h-text_h)/2"
    return "h-text_h-330" if safe_zone else "h-text_h-100"


def _escape_filter_path(path: Path) -> str:
    value = path.resolve().as_posix()
    for source, replacement in (
        ("\\", "/"),
        (":", r"\:"),
        ("'", r"\'"),
        (",", r"\,"),
        ("[", r"\["),
        ("]", r"\]"),
    ):
        value = value.replace(source, replacement)
    return value


def _drawtext_filter(scene: RenderScene, text_file: Path, font: Path) -> str:
    return ":".join(
        (
            "drawtext",
            f"fontfile='{_escape_filter_path(font)}'",
            f"textfile='{_escape_filter_path(text_file)}'",
            "fontcolor=white",
            "fontsize=68",
            "line_spacing=12",
            "box=1",
            "boxcolor=black@0.55",
            "boxborderw=28",
            "x=(w-text_w)/2",
            f"y={text_y_expression(scene.text_position, safe_zone=scene.safe_zone)}",
        )
    )


def _encoder_arguments(encoder: str) -> list[str]:
    if encoder == "libx264":
        return ["-c:v", encoder, "-preset", OUTPUT_PRESET, "-crf", str(OUTPUT_CRF)]
    return ["-c:v", encoder, "-b:v", "6M"]


def build_scene_command(
    tools: FFmpegTools,
    scene: RenderScene,
    *,
    source_path: Path,
    output_path: Path,
    text_file: Path,
    font: Path,
    output_duration: float,
    source_duration: float | None,
) -> list[str]:
    """Build one fixed FFmpeg normalization command without user filter input."""
    arguments = [tools.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    if scene.source_media_type == "video":
        if scene.trim_mode == "loop" or (
            source_duration is not None and source_duration < output_duration
        ):
            arguments.extend(["-stream_loop", "-1"])
        arguments.extend(["-i", str(source_path)])
        base_filter = (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,setsar=1,fps=30,setpts=PTS-STARTPTS"
        )
    elif scene.source_media_type == "image":
        arguments.extend(["-loop", "1", "-i", str(source_path)])
        base_filter = (
            "scale=1080:1920:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30,"
            "setpts=PTS-STARTPTS"
        )
    else:
        arguments.extend(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c=black:s=1080x1920:r=30:d={output_duration:.3f}",
            ]
        )
        base_filter = "setsar=1,fps=30,setpts=PTS-STARTPTS"
    video_filter = f"{base_filter},{_drawtext_filter(scene, text_file, font)}"
    arguments.extend(
        [
            "-vf",
            video_filter,
            "-t",
            f"{output_duration:.3f}",
            "-an",
            "-sn",
            "-dn",
            *_encoder_arguments(tools.h264_encoder),
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            str(output_path),
        ]
    )
    return arguments


def build_compose_command(
    tools: FFmpegTools,
    scenes: Sequence[RenderScene],
    scene_files: Sequence[Path],
    *,
    output_path: Path,
    duration_seconds: int,
) -> list[str]:
    """Build a deterministic mixed concat/xfade timeline at nominal boundaries."""
    arguments = [tools.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    for scene_file in scene_files:
        arguments.extend(["-i", str(scene_file)])
    filters = [
        f"[{index}:v]setpts=PTS-STARTPTS[v{index}]"
        for index in range(len(scenes))
    ]
    current = "v0"
    for index, scene in enumerate(scenes[1:], start=1):
        output = f"joined{index}"
        if scene.transition == "cut":
            filters.append(f"[{current}][v{index}]concat=n=2:v=1:a=0[{output}]")
        else:
            transition = TRANSITION_NAMES[scene.transition]
            filters.append(
                f"[{current}][v{index}]xfade=transition={transition}:"
                f"duration={TRANSITION_DURATION_SECONDS:.2f}:"
                f"offset={scene.start_seconds:.2f}[{output}]"
            )
        current = output
    arguments.extend(
        [
            "-filter_complex",
            ";".join(filters),
            "-map",
            f"[{current}]",
            "-t",
            f"{duration_seconds:.3f}",
            "-an",
            *_encoder_arguments(tools.h264_encoder),
            "-pix_fmt",
            "yuv420p",
            "-r",
            "30",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )
    return arguments


def _parse_positive_int(value: object) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(cast(str | int, value))
    except (OverflowError, TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _parse_duration(value: object) -> float | None:
    try:
        parsed = float(cast(str | float, value))
    except (OverflowError, TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) and parsed > 0 else None


def _parse_fps(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = float(Fraction(value))
    except (OverflowError, ValueError, ZeroDivisionError):
        return None
    return parsed if math.isfinite(parsed) and parsed > 0 else None


def parse_ffprobe_output(output: str) -> MediaProbe:
    """Parse only the ffprobe fields required by the renderer contract."""
    try:
        payload = json.loads(output)
    except json.JSONDecodeError as error:
        raise RenderMediaProbeError("ffprobe returned invalid JSON.") from error
    if not isinstance(payload, dict) or not isinstance(payload.get("streams"), list):
        raise RenderMediaProbeError("ffprobe returned an invalid media payload.")
    streams = payload["streams"]
    video_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and stream.get("codec_type") == "video"
    ]
    audio_streams = [
        stream
        for stream in streams
        if isinstance(stream, dict) and stream.get("codec_type") == "audio"
    ]
    first_video = video_streams[0] if video_streams else {}
    format_data = payload.get("format")
    format_duration = (
        format_data.get("duration") if isinstance(format_data, dict) else None
    )
    duration = _parse_duration(format_duration) or _parse_duration(
        first_video.get("duration")
    )
    return MediaProbe(
        video_stream_count=len(video_streams),
        audio_stream_count=len(audio_streams),
        width=_parse_positive_int(first_video.get("width")),
        height=_parse_positive_int(first_video.get("height")),
        duration_seconds=duration,
        codec_name=str(first_video.get("codec_name") or ""),
        pixel_format=(
            str(first_video["pix_fmt"]) if first_video.get("pix_fmt") else None
        ),
        fps=_parse_fps(
            first_video.get("avg_frame_rate") or first_video.get("r_frame_rate")
        ),
    )


def probe_media(
    tools: FFmpegTools,
    path: Path,
    *,
    runner: ProcessRunner | None = None,
) -> MediaProbe:
    """Run bounded ffprobe and parse its JSON projection."""
    result = _run_process(
        [
            tools.ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,pix_fmt,"
            "duration,avg_frame_rate,r_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        timeout=PROBE_TIMEOUT_SECONDS,
        error_type=RenderMediaProbeError,
        message="ffprobe could not inspect a media file.",
        runner=runner,
    )
    return parse_ffprobe_output(result.stdout)


def validate_source_probe(probe: MediaProbe, *, media_type: str) -> None:
    """Reject fake or malformed video/image files before rendering."""
    if probe.video_stream_count < 1:
        raise RenderMediaProbeError("Render source has no video or image stream.")
    if probe.width <= 0 or probe.height <= 0:
        raise RenderMediaProbeError("Render source has invalid dimensions.")
    if not probe.codec_name:
        raise RenderMediaProbeError("Render source has no recognized codec.")
    if media_type == "video" and (
        probe.duration_seconds is None or probe.duration_seconds <= 0
    ):
        raise RenderMediaProbeError("Render video source has invalid duration.")


def validate_encoded_probe(
    probe: MediaProbe,
    *,
    expected_duration: float,
) -> None:
    """Validate normalized scenes and the final MP4 against the output contract."""
    if probe.video_stream_count != 1:
        raise RenderValidationError("Rendered output must contain one video stream.")
    if (probe.width, probe.height) != (1080, 1920):
        raise RenderValidationError("Rendered output must be 1080x1920.")
    if probe.codec_name != "h264":
        raise RenderValidationError("Rendered output must use H.264.")
    if probe.pixel_format != "yuv420p":
        raise RenderValidationError("Rendered output must use yuv420p.")
    if probe.fps is None or abs(probe.fps - 30.0) > 0.01:
        raise RenderValidationError("Rendered output must use approximately 30 FPS.")
    if probe.audio_stream_count != 0:
        raise RenderValidationError("Renderer 1.0 output must not contain audio.")
    if probe.duration_seconds is None or abs(
        probe.duration_seconds - expected_duration
    ) > DURATION_TOLERANCE_SECONDS:
        raise RenderValidationError("Rendered output duration is outside tolerance.")


def _load_render_plan(campaign_path: Path) -> RenderPlan:
    try:
        raw = json.loads(
            (campaign_path / "render_plan.json").read_text(encoding="utf-8")
        )
        plan = validate_render_plan(raw)
    except (OSError, json.JSONDecodeError, RenderPlanContractError) as error:
        raise RenderInputError("Campaign render_plan.json is invalid.") from error
    if not plan.summary.all_scenes_renderable or any(
        scene.source_status != "ready" for scene in plan.scenes
    ):
        raise RenderInputError("Every render scene must be ready before rendering.")
    return plan


def _resolve_source(campaign_path: Path, scene: RenderScene) -> Path:
    if scene.source_path is None or scene.source_sha256 is None:
        raise RenderInputError("A ready render scene lacks its local source.")
    relative = PurePosixPath(scene.source_path)
    try:
        source = campaign_path.joinpath(*relative.parts).resolve(strict=True)
    except OSError as error:
        raise RenderInputError("A render source file does not exist.") from error
    if not source.is_relative_to(campaign_path) or not source.is_file():
        raise RenderInputError("A render source must stay inside campaign-dir.")
    try:
        digest, _ = _hash_file(source)
    except OSError as error:
        raise RenderInputError("A render source file could not be read.") from error
    if digest != scene.source_sha256:
        raise RenderInputError("A render source SHA-256 does not match render_plan.")
    return source


def _validate_descriptor(path: Path, scene: RenderScene) -> None:
    expected = {
        "scene_number",
        "duration_seconds",
        "text",
        "text_position",
        "transition",
        "width",
        "height",
        "safe_zone",
    }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RenderInputError("Generated descriptor is invalid JSON.") from error
    if not isinstance(data, dict) or set(data) != expected:
        raise RenderInputError("Generated descriptor has an invalid contract.")
    if (
        data["scene_number"] != scene.scene_number
        or data["duration_seconds"] != scene.duration_seconds
        or data["text"] != scene.on_screen_text
        or data["text_position"] != scene.text_position
        or data["transition"] != scene.transition
        or data["width"] != 1080
        or data["height"] != 1920
        or data["safe_zone"] != scene.safe_zone
    ):
        raise RenderInputError("Generated descriptor differs from its render scene.")


def _scene_tail(plan: RenderPlan, index: int) -> float:
    if index + 1 >= len(plan.scenes):
        return 0.0
    return (
        0.0
        if plan.scenes[index + 1].transition == "cut"
        else TRANSITION_DURATION_SECONDS
    )


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(64 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), size


def _metadata_with_render(
    metadata: dict[str, object],
    report: RenderReport,
) -> dict[str, object]:
    return {
        **metadata,
        "renderer_version": report.renderer_version,
        "render_status": report.status,
        "render_file": report.output_file,
        "render_sha256": report.output_sha256,
        "render_file_size_bytes": report.output_file_size_bytes,
        "render_width": report.width,
        "render_height": report.height,
        "render_fps": report.fps,
        "render_duration_seconds": report.duration_seconds,
        "render_video_codec": report.video_codec,
        "render_audio_present": report.audio_present,
    }


def _publish_render(
    campaign_path: Path,
    staged_render: Path,
    staged_metadata: Path,
    *,
    overwrite: bool,
) -> Path:
    render_path = campaign_path / "render"
    metadata_path = campaign_path / "metadata.json"
    if render_path.exists() and not overwrite:
        raise RenderOutputExistsError(
            "render/ already exists. Use --overwrite to replace it."
        )
    if render_path.exists() and not render_path.is_dir():
        raise RenderInputError("Campaign render output path is not a directory.")
    token = uuid.uuid4().hex
    render_backup = campaign_path / f".render-backup-{token}"
    metadata_backup = campaign_path / f".metadata-backup-{token}.json"
    render_was_present = render_path.exists()
    render_published = False
    metadata_published = False
    try:
        if render_was_present:
            render_path.replace(render_backup)
        metadata_path.replace(metadata_backup)
        staged_render.replace(render_path)
        render_published = True
        staged_metadata.replace(metadata_path)
        metadata_published = True
    except OSError as error:
        if render_published and render_path.exists():
            shutil.rmtree(render_path, ignore_errors=True)
        if render_backup.exists():
            render_backup.replace(render_path)
        if metadata_published and metadata_path.exists():
            metadata_path.unlink(missing_ok=True)
        if metadata_backup.exists():
            metadata_backup.replace(metadata_path)
        raise RenderExecutionError(
            "Could not publish the validated render atomically."
        ) from error
    if render_backup.exists():
        shutil.rmtree(render_backup)
    metadata_backup.unlink(missing_ok=True)
    return render_path


def render_video(
    campaign_dir: Path,
    *,
    overwrite: bool = False,
    keep_temp: bool = False,
    font_file: Path | None = None,
    runner: ProcessRunner | None = None,
) -> Path:
    """Render, validate and transactionally publish one silent vertical MP4."""
    try:
        campaign_path = campaign_dir.resolve(strict=True)
    except OSError as error:
        raise RenderInputError("Campaign directory does not exist.") from error
    if not campaign_path.is_dir():
        raise RenderInputError("Campaign path must be a directory.")
    render_path = campaign_path / "render"
    if render_path.exists() and not overwrite:
        raise RenderOutputExistsError(
            "render/ already exists. Use --overwrite to replace it."
        )
    plan = _load_render_plan(campaign_path)
    try:
        metadata = json.loads(
            (campaign_path / "metadata.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as error:
        raise RenderInputError("Campaign metadata.json is invalid.") from error
    if (
        not isinstance(metadata, dict)
        or metadata.get("campaign_id") != plan.campaign_id
    ):
        raise RenderInputError("Campaign metadata does not match render_plan.")
    tools = preflight_ffmpeg(runner=runner)
    font = resolve_render_font(font_file)
    sources = [_resolve_source(campaign_path, scene) for scene in plan.scenes]
    source_probes: list[MediaProbe | None] = []
    for scene, source in zip(plan.scenes, sources, strict=True):
        if scene.source_media_type == "generated_descriptor":
            _validate_descriptor(source, scene)
            source_probes.append(None)
            continue
        probe = probe_media(tools, source, runner=runner)
        validate_source_probe(probe, media_type=scene.source_media_type)
        source_probes.append(probe)

    temp_root = Path(tempfile.mkdtemp(prefix=".render-tmp-", dir=campaign_path))
    try:
        scene_files: list[Path] = []
        for index, (scene, source, source_probe) in enumerate(
            zip(plan.scenes, sources, source_probes, strict=True)
        ):
            text_file = temp_root / f"scene-{scene.scene_number:02d}-text.txt"
            text_file.write_text(
                wrap_screen_text(scene.on_screen_text),
                encoding="utf-8",
            )
            scene_file = temp_root / f"scene-{scene.scene_number:02d}.mp4"
            output_duration = scene.duration_seconds + _scene_tail(plan, index)
            command = build_scene_command(
                tools,
                scene,
                source_path=source,
                output_path=scene_file,
                text_file=text_file,
                font=font.path,
                output_duration=output_duration,
                source_duration=(
                    source_probe.duration_seconds if source_probe is not None else None
                ),
            )
            _run_process(
                command,
                timeout=SCENE_RENDER_TIMEOUT_SECONDS,
                error_type=RenderExecutionError,
                message=f"FFmpeg failed while rendering scene {scene.scene_number}.",
                runner=runner,
            )
            if not scene_file.is_file() or scene_file.stat().st_size <= 0:
                raise RenderExecutionError(
                    f"FFmpeg did not create scene {scene.scene_number}."
                )
            validate_encoded_probe(
                probe_media(tools, scene_file, runner=runner),
                expected_duration=output_duration,
            )
            scene_files.append(scene_file)

        staged_render = temp_root / "render"
        staged_render.mkdir()
        reel_path = staged_render / "reel.mp4"
        compose_command = build_compose_command(
            tools,
            plan.scenes,
            scene_files,
            output_path=reel_path,
            duration_seconds=plan.duration_seconds,
        )
        _run_process(
            compose_command,
            timeout=FINAL_COMPOSE_TIMEOUT_SECONDS,
            error_type=RenderExecutionError,
            message="FFmpeg failed while composing the final video.",
            runner=runner,
        )
        if not reel_path.is_file() or reel_path.stat().st_size <= 0:
            raise RenderExecutionError("FFmpeg did not create the final reel.mp4.")
        final_probe = probe_media(tools, reel_path, runner=runner)
        validate_encoded_probe(
            final_probe,
            expected_duration=plan.duration_seconds,
        )
        output_sha256, output_size = _hash_file(reel_path)
        report = validate_render_report(
            {
                "renderer_version": RENDERER_VERSION,
                "campaign_id": plan.campaign_id,
                "status": "success",
                "output_file": "render/reel.mp4",
                "output_sha256": output_sha256,
                "output_file_size_bytes": output_size,
                "width": final_probe.width,
                "height": final_probe.height,
                "fps": final_probe.fps,
                "duration_seconds": final_probe.duration_seconds,
                "video_codec": final_probe.codec_name,
                "pixel_format": final_probe.pixel_format,
                "audio_present": final_probe.audio_stream_count > 0,
                "scene_count": len(plan.scenes),
                "ffmpeg_version": tools.ffmpeg_version,
                "font_source": font.source,
                "transition_duration_seconds": TRANSITION_DURATION_SECONDS,
            }
        )
        (staged_render / "render_report.json").write_text(
            json.dumps(
                render_report_to_dict(report),
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        staged_metadata = temp_root / "metadata.json"
        staged_metadata.write_text(
            json.dumps(
                _metadata_with_render(cast(dict[str, object], metadata), report),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return _publish_render(
            campaign_path,
            staged_render,
            staged_metadata,
            overwrite=overwrite,
        )
    finally:
        if not keep_temp:
            shutil.rmtree(temp_root, ignore_errors=True)
