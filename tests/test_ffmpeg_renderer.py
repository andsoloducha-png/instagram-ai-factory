"""Unit tests for the safe subprocess boundary and FFmpeg renderer contract."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from instagram_ai_factory.ffmpeg_renderer import (
    DURATION_TOLERANCE_SECONDS,
    RENDERER_VERSION,
    TRANSITION_DURATION_SECONDS,
    FFmpegTools,
    MediaProbe,
    build_compose_command,
    build_scene_command,
    parse_ffprobe_output,
    preflight_ffmpeg,
    render_video,
    resolve_render_font,
    text_y_expression,
    validate_encoded_probe,
    validate_source_probe,
    wrap_screen_text,
)
from instagram_ai_factory.main import main
from instagram_ai_factory.models import RenderScene
from instagram_ai_factory.renderer_errors import (
    FFmpegCapabilityError,
    FFmpegNotFoundError,
    FFprobeNotFoundError,
    MissingRenderFontError,
    RenderExecutionError,
    RenderInputError,
    RenderMediaProbeError,
    RenderOutputExistsError,
    RenderValidationError,
)
from instagram_ai_factory.renderer_validation import validate_render_report

TOOLS = FFmpegTools(
    ffmpeg="C:/tools/ffmpeg.exe",
    ffprobe="C:/tools/ffprobe.exe",
    ffmpeg_version="ffmpeg version test",
    h264_encoder="libx264",
)
REQUIRED_FILTER_OUTPUT = "scale crop pad drawtext concat xfade color"


def make_scene(
    number: int,
    *,
    media_type: str = "video",
    trim_mode: str = "trim",
    transition: str = "cut",
    position: str = "center",
    safe_zone: bool = True,
) -> RenderScene:
    """Create a compact valid scene for command-construction tests."""
    path = f"assets/scene-{number:02d}/source.mp4"
    return RenderScene(
        scene_number=number,
        start_seconds=(number - 1) * 2,
        duration_seconds=2,
        end_seconds=number * 2,
        source_status="ready",
        source_media_type=media_type,
        source_path=path,
        source_sha256="0" * 64,
        asset_strategy=(
            "stock_video"
            if media_type == "video"
            else "product_image"
            if media_type == "image"
            else "text_animation"
        ),
        fit_mode="cover" if media_type == "video" else "contain",
        trim_mode=trim_mode,
        on_screen_text="Zażółć gęślą: 'tekst' \\ test",
        text_position=position,
        transition=transition,
        safe_zone=safe_zone,
        voiceover="Testowy voiceover.",
        render_notes=("Test render note.",),
    )


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_test_campaign(
    root: Path,
    *,
    transitions: tuple[str, str, str] = ("cut", "fade", "slide"),
) -> Path:
    """Write a small renderer input with fake source bytes for mocked tests."""
    campaign = root / "test-campaign"
    video_path = campaign / "assets" / "scene-01" / "source.mp4"
    image_path = campaign / "assets" / "scene-02" / "source.png"
    descriptor_path = campaign / "assets" / "scene-03" / "descriptor.json"
    for path in (video_path, image_path, descriptor_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    video_path.write_bytes(b"fake-video-source")
    image_path.write_bytes(b"fake-image-source")
    descriptor = {
        "scene_number": 3,
        "duration_seconds": 2,
        "text": "Tekst descriptor",
        "text_position": "bottom",
        "transition": transitions[2],
        "width": 1080,
        "height": 1920,
        "safe_zone": True,
    }
    descriptor_path.write_text(
        json.dumps(descriptor, ensure_ascii=False), encoding="utf-8"
    )
    scenes = [
        {
            "scene_number": 1,
            "start_seconds": 0,
            "duration_seconds": 2,
            "end_seconds": 2,
            "source_status": "ready",
            "source_media_type": "video",
            "source_path": "assets/scene-01/source.mp4",
            "source_sha256": _sha(video_path),
            "asset_strategy": "stock_video",
            "fit_mode": "cover",
            "trim_mode": "trim",
            "on_screen_text": "Polski tekst źródłowy",
            "text_position": "top",
            "transition": transitions[0],
            "safe_zone": True,
            "voiceover": "Pierwsza scena.",
            "render_notes": ["Test note."],
        },
        {
            "scene_number": 2,
            "start_seconds": 2,
            "duration_seconds": 2,
            "end_seconds": 4,
            "source_status": "ready",
            "source_media_type": "image",
            "source_path": "assets/scene-02/source.png",
            "source_sha256": _sha(image_path),
            "asset_strategy": "product_image",
            "fit_mode": "contain",
            "trim_mode": "hold",
            "on_screen_text": "Obraz produktu",
            "text_position": "center",
            "transition": transitions[1],
            "safe_zone": True,
            "voiceover": "Druga scena.",
            "render_notes": ["Test note."],
        },
        {
            "scene_number": 3,
            "start_seconds": 4,
            "duration_seconds": 2,
            "end_seconds": 6,
            "source_status": "ready",
            "source_media_type": "generated_descriptor",
            "source_path": "assets/scene-03/descriptor.json",
            "source_sha256": _sha(descriptor_path),
            "asset_strategy": "text_animation",
            "fit_mode": "contain",
            "trim_mode": "generated",
            "on_screen_text": "Tekst descriptor",
            "text_position": "bottom",
            "transition": transitions[2],
            "safe_zone": True,
            "voiceover": "Trzecia scena.",
            "render_notes": ["Test note."],
        },
    ]
    plan = {
        "render_plan_version": "1.0",
        "campaign_id": "test-campaign",
        "format": "short_form_vertical",
        "width": 1080,
        "height": 1920,
        "aspect_ratio": "9:16",
        "duration_seconds": 6,
        "fps": 30,
        "background_color": "#000000",
        "scenes": scenes,
        "summary": {
            "total_scenes": 3,
            "renderable_scenes": 3,
            "not_renderable_scenes": 0,
            "all_scenes_renderable": True,
            "total_duration_seconds": 6,
        },
    }
    (campaign / "render_plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (campaign / "metadata.json").write_text(
        json.dumps({"campaign_id": "test-campaign", "existing": "preserved"})
        + "\n",
        encoding="utf-8",
    )
    return campaign


class FakeProcessRunner:
    """Record subprocess calls and emulate FFmpeg files plus ffprobe JSON."""

    def __init__(
        self,
        *,
        filter_output: str = REQUIRED_FILTER_OUTPUT,
        fail_final_compose: bool = False,
        final_audio: bool = False,
        final_duration: float = 6.0,
    ) -> None:
        self.filter_output = filter_output
        self.fail_final_compose = fail_final_compose
        self.final_audio = final_audio
        self.final_duration = final_duration
        self.calls: list[tuple[list[str], dict[str, object]]] = []
        self.rendered_durations: dict[str, float] = {}

    def __call__(
        self, arguments: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((arguments, kwargs))
        assert isinstance(arguments, list)
        assert kwargs["shell"] is False
        executable = Path(arguments[0]).name.casefold()
        if "-version" in arguments:
            return subprocess.CompletedProcess(
                arguments, 0, "ffmpeg version mocked\n", ""
            )
        if "-encoders" in arguments:
            return subprocess.CompletedProcess(arguments, 0, "libx264", "")
        if "-filters" in arguments:
            return subprocess.CompletedProcess(
                arguments, 0, self.filter_output, ""
            )
        if "ffprobe" in executable:
            path = Path(arguments[-1])
            duration = self.rendered_durations.get(str(path))
            if duration is not None:
                is_final = path.name == "reel.mp4"
                if is_final:
                    duration = self.final_duration
                streams: list[dict[str, object]] = [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "width": 1080,
                        "height": 1920,
                        "pix_fmt": "yuv420p",
                        "avg_frame_rate": "30/1",
                    }
                ]
                if is_final and self.final_audio:
                    streams.append({"codec_type": "audio", "codec_name": "aac"})
            elif path.suffix.casefold() == ".png":
                streams = [
                    {
                        "codec_type": "video",
                        "codec_name": "png",
                        "width": 800,
                        "height": 1200,
                        "avg_frame_rate": "25/1",
                    }
                ]
                duration = None
            else:
                streams = [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "width": 720,
                        "height": 1280,
                        "avg_frame_rate": "30/1",
                    }
                ]
                duration = 5.0
            payload: dict[str, object] = {"streams": streams, "format": {}}
            if duration is not None:
                payload["format"] = {"duration": str(duration)}
            return subprocess.CompletedProcess(
                arguments, 0, json.dumps(payload), ""
            )

        output = Path(arguments[-1])
        if self.fail_final_compose and output.name == "reel.mp4":
            return subprocess.CompletedProcess(arguments, 1, "", "safe failure")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(f"mocked-{output.name}".encode())
        duration_index = arguments.index("-t") + 1
        self.rendered_durations[str(output)] = float(arguments[duration_index])
        return subprocess.CompletedProcess(arguments, 0, "", "")


def install_fake_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make shutil.which resolve only the expected FFmpeg executables."""
    monkeypatch.setattr(
        "instagram_ai_factory.ffmpeg_renderer.shutil.which",
        lambda name: f"C:/tools/{name}.exe" if name in {"ffmpeg", "ffprobe"} else None,
    )


def test_missing_ffmpeg_is_controlled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "instagram_ai_factory.ffmpeg_renderer.shutil.which", lambda name: None
    )
    with pytest.raises(FFmpegNotFoundError, match="not found"):
        preflight_ffmpeg()


def test_missing_ffprobe_is_controlled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "instagram_ai_factory.ffmpeg_renderer.shutil.which",
        lambda name: "C:/tools/ffmpeg.exe" if name == "ffmpeg" else None,
    )
    with pytest.raises(FFprobeNotFoundError, match="not found"):
        preflight_ffmpeg()


def test_missing_required_filter_is_controlled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_fake_tools(monkeypatch)
    runner = FakeProcessRunner(filter_output="scale crop pad drawtext concat color")
    with pytest.raises(FFmpegCapabilityError, match="xfade"):
        preflight_ffmpeg(runner=runner)


def test_preflight_uses_argument_lists_and_shell_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_fake_tools(monkeypatch)
    runner = FakeProcessRunner()
    tools = preflight_ffmpeg(runner=runner)

    assert tools.h264_encoder == "libx264"
    assert runner.calls
    assert all(isinstance(call[0], list) for call in runner.calls)
    assert all(call[1]["shell"] is False for call in runner.calls)


def test_video_cover_and_trim_command_uses_fixed_filters(tmp_path: Path) -> None:
    scene = make_scene(1, media_type="video", trim_mode="trim")
    command = build_scene_command(
        TOOLS,
        scene,
        source_path=tmp_path / "input.mp4",
        output_path=tmp_path / "scene.mp4",
        text_file=tmp_path / "text.txt",
        font=tmp_path / "font.ttf",
        output_duration=2.0,
        source_duration=5.0,
    )
    filters = command[command.index("-vf") + 1]

    assert "force_original_aspect_ratio=increase" in filters
    assert "crop=1080:1920" in filters
    assert "setsar=1" in filters
    assert "fps=30" in filters
    assert "setpts=PTS-STARTPTS" in filters
    assert "-stream_loop" not in command
    assert command[command.index("-t") + 1] == "2.000"


def test_video_loop_command_is_bounded(tmp_path: Path) -> None:
    scene = make_scene(1, media_type="video", trim_mode="loop")
    command = build_scene_command(
        TOOLS,
        scene,
        source_path=tmp_path / "input.mp4",
        output_path=tmp_path / "scene.mp4",
        text_file=tmp_path / "text.txt",
        font=tmp_path / "font.ttf",
        output_duration=2.3,
        source_duration=1.0,
    )
    assert command[command.index("-stream_loop") + 1] == "-1"
    assert command[command.index("-t") + 1] == "2.300"


def test_image_contain_and_hold_command(tmp_path: Path) -> None:
    scene = make_scene(1, media_type="image", trim_mode="hold")
    command = build_scene_command(
        TOOLS,
        scene,
        source_path=tmp_path / "input.png",
        output_path=tmp_path / "scene.mp4",
        text_file=tmp_path / "text.txt",
        font=tmp_path / "font.ttf",
        output_duration=2.0,
        source_duration=None,
    )
    filters = command[command.index("-vf") + 1]
    assert command[command.index("-loop") + 1] == "1"
    assert "force_original_aspect_ratio=decrease" in filters
    assert "pad=1080:1920" in filters
    assert ":black" in filters


def test_generated_descriptor_uses_only_fixed_color_source(tmp_path: Path) -> None:
    scene = make_scene(
        1, media_type="generated_descriptor", trim_mode="generated"
    )
    command = build_scene_command(
        TOOLS,
        scene,
        source_path=tmp_path / "descriptor.json",
        output_path=tmp_path / "scene.mp4",
        text_file=tmp_path / "text.txt",
        font=tmp_path / "font.ttf",
        output_duration=2.0,
        source_duration=None,
    )
    assert "lavfi" in command
    assert "color=c=black:s=1080x1920:r=30:d=2.000" in command
    assert str(tmp_path / "descriptor.json") not in command


def test_drawtext_uses_textfile_without_interpolating_text(tmp_path: Path) -> None:
    scene = make_scene(1)
    text_file = tmp_path / "scene-text.txt"
    command = build_scene_command(
        TOOLS,
        scene,
        source_path=tmp_path / "input.mp4",
        output_path=tmp_path / "scene.mp4",
        text_file=text_file,
        font=tmp_path / "font.ttf",
        output_duration=2.0,
        source_duration=5.0,
    )
    filters = command[command.index("-vf") + 1]
    assert "drawtext=fontfile=" in filters
    assert "textfile=" in filters
    assert scene.on_screen_text not in filters
    assert ":text=" not in filters


def test_text_wrapper_preserves_polish_words_and_limits_lines() -> None:
    text = "Zażółć gęślą jaźń oraz zachowaj wszystkie polskie słowa bez dzielenia"
    wrapped = wrap_screen_text(text)
    assert "Zażółć" in wrapped
    assert "gęślą" in wrapped
    assert len(wrapped.splitlines()) <= 3
    assert wrapped.replace("\n", " ") == text


@pytest.mark.parametrize(
    ("position", "safe_zone", "expected"),
    [
        ("top", True, "200"),
        ("center", True, "(h-text_h)/2"),
        ("bottom", True, "h-text_h-330"),
        ("top", False, "80"),
        ("bottom", False, "h-text_h-100"),
    ],
)
def test_text_position_and_safe_zone_mapping(
    position: str, safe_zone: bool, expected: str
) -> None:
    assert text_y_expression(position, safe_zone=safe_zone) == expected


def test_user_font_is_validated(tmp_path: Path) -> None:
    font = tmp_path / "custom.otf"
    font.write_bytes(b"font")
    resolved = resolve_render_font(font)
    assert resolved.path == font.resolve()
    assert resolved.source == "user"


def test_system_font_prefers_segoe_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fonts = tmp_path / "Windows" / "Fonts"
    fonts.mkdir(parents=True)
    segoe = fonts / "segoeui.ttf"
    segoe.write_bytes(b"font")
    monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))
    resolved = resolve_render_font()
    assert resolved.path == segoe.resolve()
    assert resolved.source == "system"


def test_missing_font_is_controlled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WINDIR", str(tmp_path / "missing-windows"))
    monkeypatch.setattr(
        "instagram_ai_factory.ffmpeg_renderer.Path.resolve",
        lambda self, strict=False: (_ for _ in ()).throw(FileNotFoundError()),
    )
    with pytest.raises(MissingRenderFontError, match="--font-file"):
        resolve_render_font()


@pytest.mark.parametrize(
    ("transition", "fragment"),
    [
        ("cut", "concat=n=2:v=1:a=0"),
        ("fade", "xfade=transition=fade"),
        ("zoom", "xfade=transition=zoomin"),
        ("slide", "xfade=transition=slideleft"),
    ],
)
def test_transition_mapping(
    transition: str, fragment: str, tmp_path: Path
) -> None:
    scenes = (
        make_scene(1),
        make_scene(2, transition=transition),
    )
    files = (tmp_path / "scene-01.mp4", tmp_path / "scene-02.mp4")
    command = build_compose_command(
        TOOLS,
        scenes,
        files,
        output_path=tmp_path / "reel.mp4",
        duration_seconds=4,
    )
    graph = command[command.index("-filter_complex") + 1]
    assert fragment in graph
    assert command[command.index("-t") + 1] == "4.000"
    assert command.index(str(files[0])) < command.index(str(files[1]))


def test_transition_overlap_keeps_nominal_timeline_duration(tmp_path: Path) -> None:
    scenes = (
        make_scene(1),
        make_scene(2, transition="fade"),
        make_scene(3, transition="slide"),
    )
    files = tuple(tmp_path / f"scene-{index:02d}.mp4" for index in range(1, 4))
    command = build_compose_command(
        TOOLS,
        scenes,
        files,
        output_path=tmp_path / "reel.mp4",
        duration_seconds=6,
    )
    graph = command[command.index("-filter_complex") + 1]
    assert f"duration={TRANSITION_DURATION_SECONDS:.2f}:offset=2.00" in graph
    assert f"duration={TRANSITION_DURATION_SECONDS:.2f}:offset=4.00" in graph
    assert command[command.index("-t") + 1] == "6.000"


@pytest.mark.parametrize("media_type", ["video", "image"])
def test_source_without_video_stream_is_rejected(media_type: str) -> None:
    probe = MediaProbe(0, 0, 0, 0, None, "", None, None)
    with pytest.raises(RenderMediaProbeError, match="no video"):
        validate_source_probe(probe, media_type=media_type)


def test_source_with_zero_width_is_rejected() -> None:
    probe = MediaProbe(1, 0, 0, 100, 2.0, "h264", None, 30.0)
    with pytest.raises(RenderMediaProbeError, match="dimensions"):
        validate_source_probe(probe, media_type="video")


def test_video_source_with_zero_duration_is_rejected() -> None:
    probe = MediaProbe(1, 0, 100, 100, None, "h264", None, 30.0)
    with pytest.raises(RenderMediaProbeError, match="duration"):
        validate_source_probe(probe, media_type="video")


def valid_final_probe(**changes: object) -> MediaProbe:
    values: dict[str, object] = {
        "video_stream_count": 1,
        "audio_stream_count": 0,
        "width": 1080,
        "height": 1920,
        "duration_seconds": 6.0,
        "codec_name": "h264",
        "pixel_format": "yuv420p",
        "fps": 30.0,
    }
    values.update(changes)
    return MediaProbe(**values)


def test_valid_final_probe_accepts_output_contract() -> None:
    validate_encoded_probe(valid_final_probe(), expected_duration=6.0)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"width": 720}, "1080x1920"),
        ({"codec_name": "hevc"}, "H.264"),
        ({"pixel_format": "yuv444p"}, "yuv420p"),
        ({"fps": 29.0}, "30 FPS"),
        ({"audio_stream_count": 1}, "audio"),
        ({"video_stream_count": 2}, "one video stream"),
        (
            {"duration_seconds": 6.0 + DURATION_TOLERANCE_SECONDS + 0.01},
            "duration",
        ),
    ],
)
def test_invalid_final_probe_is_rejected(
    changes: dict[str, object], message: str
) -> None:
    with pytest.raises(RenderValidationError, match=message):
        validate_encoded_probe(valid_final_probe(**changes), expected_duration=6.0)


def test_duration_at_tolerance_boundary_is_accepted() -> None:
    validate_encoded_probe(
        valid_final_probe(duration_seconds=6.0 + DURATION_TOLERANCE_SECONDS),
        expected_duration=6.0,
    )


def test_parse_ffprobe_output_rejects_invalid_json() -> None:
    with pytest.raises(RenderMediaProbeError, match="invalid JSON"):
        parse_ffprobe_output("not-json")


def test_parse_ffprobe_output_rejects_non_finite_duration() -> None:
    probe = parse_ffprobe_output(
        json.dumps(
            {
                "streams": [
                    {
                        "codec_type": "video",
                        "codec_name": "h264",
                        "width": 100,
                        "height": 100,
                        "avg_frame_rate": "30/1",
                    }
                ],
                "format": {"duration": "NaN"},
            }
        )
    )
    assert probe.duration_seconds is None


def test_not_renderable_plan_stops_before_ffmpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = write_test_campaign(tmp_path)
    plan_path = campaign / "render_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    scene = plan["scenes"][0]
    scene.update(
        {
            "source_status": "not_renderable",
            "source_media_type": "none",
            "source_path": None,
            "source_sha256": None,
            "fit_mode": "contain",
            "trim_mode": "none",
        }
    )
    plan["summary"].update(
        {
            "renderable_scenes": 2,
            "not_renderable_scenes": 1,
            "all_scenes_renderable": False,
        }
    )
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr(
        "instagram_ai_factory.ffmpeg_renderer.shutil.which",
        lambda name: pytest.fail(f"preflight unexpectedly called for {name}"),
    )

    with pytest.raises(RenderInputError, match="Every render scene"):
        render_video(campaign)


def test_scene_timeout_is_controlled_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")
    delegate = FakeProcessRunner()

    def timeout_scene(
        arguments: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        if arguments[-1].endswith("scene-01.mp4"):
            raise subprocess.TimeoutExpired(arguments, kwargs["timeout"])
        return delegate(arguments, **kwargs)

    with pytest.raises(RenderExecutionError, match="timed out"):
        render_video(campaign, font_file=font, runner=timeout_scene)

    assert not list(campaign.glob(".render-tmp-*"))
    assert not (campaign / "render").exists()


def test_generated_descriptor_rejects_arbitrary_ffmpeg_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    descriptor_path = campaign / "assets" / "scene-03" / "descriptor.json"
    descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
    descriptor["filter"] = "movie=external.mp4"
    descriptor_path.write_text(json.dumps(descriptor), encoding="utf-8")
    plan_path = campaign / "render_plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["scenes"][2]["source_sha256"] = _sha(descriptor_path)
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")

    with pytest.raises(RenderInputError, match="invalid contract"):
        render_video(campaign, font_file=font, runner=FakeProcessRunner())

    assert not (campaign / "render").exists()


def test_full_mocked_render_writes_report_hash_and_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")
    runner = FakeProcessRunner()

    result = render_video(campaign, font_file=font, runner=runner)
    reel = result / "reel.mp4"
    report_text = (result / "render_report.json").read_text(encoding="utf-8")
    report = validate_render_report(json.loads(report_text))
    metadata = json.loads((campaign / "metadata.json").read_text(encoding="utf-8"))

    assert result == campaign.resolve() / "render"
    assert reel.is_file()
    assert report.output_sha256 == hashlib.sha256(reel.read_bytes()).hexdigest()
    assert report.output_file_size_bytes == reel.stat().st_size
    assert report.output_file == "render/reel.mp4"
    assert report.scene_count == 3
    assert report.ffmpeg_version == "ffmpeg version mocked"
    assert report.font_source == "user"
    assert report.transition_duration_seconds == 0.30
    assert report_text.endswith("\n")
    assert str(tmp_path) not in report_text
    assert metadata["existing"] == "preserved"
    assert metadata["renderer_version"] == "1.0"
    assert metadata["render_status"] == "success"
    assert metadata["render_file"] == "render/reel.mp4"
    assert metadata["render_sha256"] == report.output_sha256
    assert metadata["render_audio_present"] is False
    assert all(call[1]["shell"] is False for call in runner.calls)


def test_polish_text_is_written_to_utf8_textfile_when_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")

    render_video(
        campaign,
        font_file=font,
        runner=FakeProcessRunner(),
        keep_temp=True,
    )
    temp_dirs = list(campaign.glob(".render-tmp-*"))
    assert len(temp_dirs) == 1
    assert (temp_dirs[0] / "scene-01-text.txt").read_text(encoding="utf-8") == (
        "Polski tekst źródłowy"
    )


def test_existing_render_requires_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    existing = campaign / "render"
    existing.mkdir()
    (existing / "reel.mp4").write_bytes(b"old")

    with pytest.raises(RenderOutputExistsError, match="already exists"):
        render_video(campaign, runner=FakeProcessRunner())

    assert (existing / "reel.mp4").read_bytes() == b"old"


def test_overwrite_replaces_render_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    existing = campaign / "render"
    existing.mkdir()
    (existing / "reel.mp4").write_bytes(b"old")
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")

    render_video(
        campaign,
        overwrite=True,
        font_file=font,
        runner=FakeProcessRunner(),
    )

    assert (existing / "reel.mp4").read_bytes() != b"old"
    assert (existing / "render_report.json").is_file()
    assert not list(campaign.glob(".render-tmp-*"))
    assert not list(campaign.glob(".render-backup-*"))


def test_failed_overwrite_preserves_render_and_metadata_and_cleans_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    existing = campaign / "render"
    existing.mkdir()
    old_reel = existing / "reel.mp4"
    old_reel.write_bytes(b"old-valid-render")
    original_metadata = (campaign / "metadata.json").read_bytes()
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")

    with pytest.raises(RenderExecutionError, match="composing"):
        render_video(
            campaign,
            overwrite=True,
            font_file=font,
            runner=FakeProcessRunner(fail_final_compose=True),
        )

    assert old_reel.read_bytes() == b"old-valid-render"
    assert (campaign / "metadata.json").read_bytes() == original_metadata
    assert not list(campaign.glob(".render-tmp-*"))


def test_keep_temp_preserves_debug_files_after_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")

    with pytest.raises(RenderExecutionError):
        render_video(
            campaign,
            font_file=font,
            runner=FakeProcessRunner(fail_final_compose=True),
            keep_temp=True,
        )

    temp_dirs = list(campaign.glob(".render-tmp-*"))
    assert len(temp_dirs) == 1
    assert list(temp_dirs[0].glob("scene-*.mp4"))


def test_invalid_final_audio_does_not_update_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_fake_tools(monkeypatch)
    campaign = write_test_campaign(tmp_path)
    metadata = (campaign / "metadata.json").read_bytes()
    font = tmp_path / "font.ttf"
    font.write_bytes(b"font")

    with pytest.raises(RenderValidationError, match="audio"):
        render_video(
            campaign,
            font_file=font,
            runner=FakeProcessRunner(final_audio=True),
        )

    assert not (campaign / "render").exists()
    assert (campaign / "metadata.json").read_bytes() == metadata


def test_cli_reports_missing_ffmpeg_without_traceback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    campaign = write_test_campaign(tmp_path)
    monkeypatch.setattr(
        "instagram_ai_factory.ffmpeg_renderer.shutil.which", lambda name: None
    )

    exit_code = main(["render-video", "--campaign-dir", str(campaign)])
    output = capsys.readouterr()

    assert exit_code == 1
    assert output.out == ""
    assert "ffmpeg was not found" in output.err
    assert "Traceback" not in output.err


def test_cli_render_video_forwards_explicit_options(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    campaign = tmp_path / "campaign"
    font = tmp_path / "font.otf"
    received: dict[str, object] = {}

    def fake_render_video(
        campaign_dir: Path,
        *,
        overwrite: bool,
        keep_temp: bool,
        font_file: Path | None,
    ) -> Path:
        received.update(
            campaign_dir=campaign_dir,
            overwrite=overwrite,
            keep_temp=keep_temp,
            font_file=font_file,
        )
        return campaign / "render"

    monkeypatch.setattr("instagram_ai_factory.main.render_video", fake_render_video)

    exit_code = main(
        [
            "render-video",
            "--campaign-dir",
            str(campaign),
            "--overwrite",
            "--keep-temp",
            "--font-file",
            str(font),
        ]
    )

    assert exit_code == 0
    assert received == {
        "campaign_dir": campaign,
        "overwrite": True,
        "keep_temp": True,
        "font_file": font,
    }
    assert capsys.readouterr().out.strip() == str(campaign / "render")


def test_renderer_version_is_stable() -> None:
    assert RENDERER_VERSION == "1.0"


def test_render_report_rejects_additional_fields() -> None:
    report = {
        "renderer_version": "1.0",
        "campaign_id": "campaign",
        "status": "success",
        "output_file": "render/reel.mp4",
        "output_sha256": "0" * 64,
        "output_file_size_bytes": 10,
        "width": 1080,
        "height": 1920,
        "fps": 30.0,
        "duration_seconds": 6.0,
        "video_codec": "h264",
        "pixel_format": "yuv420p",
        "audio_present": False,
        "scene_count": 3,
        "ffmpeg_version": "ffmpeg version test",
        "font_source": "system",
        "transition_duration_seconds": 0.3,
        "debug": True,
    }
    with pytest.raises(RenderValidationError, match="additional"):
        validate_render_report(report)


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="real ffmpeg and ffprobe are not available on PATH",
)
def test_real_ffmpeg_renders_synthetic_offline_video(tmp_path: Path) -> None:
    """Generate real local media and verify the complete renderer without APIs."""
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    campaign = write_test_campaign(
        tmp_path,
        transitions=("cut", "cut", "cut"),
    )
    video = campaign / "assets" / "scene-01" / "source.mp4"
    image = campaign / "assets" / "scene-02" / "source.png"
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=720x1280:rate=30",
            "-t",
            "2",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        shell=False,
        check=True,
        timeout=60,
    )
    subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=720x1280",
            "-frames:v",
            "1",
            str(image),
        ],
        shell=False,
        check=True,
        timeout=60,
    )
    plan = json.loads((campaign / "render_plan.json").read_text(encoding="utf-8"))
    plan["scenes"][0]["source_sha256"] = _sha(video)
    plan["scenes"][1]["source_sha256"] = _sha(image)
    (campaign / "render_plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    output = render_video(campaign)
    report = validate_render_report(
        json.loads((output / "render_report.json").read_text(encoding="utf-8"))
    )

    assert (output / "reel.mp4").is_file()
    assert report.width == 1080
    assert report.height == 1920
    assert report.video_codec == "h264"
    assert report.pixel_format == "yuv420p"
    assert report.audio_present is False
