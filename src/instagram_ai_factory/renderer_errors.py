"""Controlled domain errors exposed by the FFmpeg renderer."""


class RendererError(RuntimeError):
    """Base class for expected local renderer failures."""


class FFmpegNotFoundError(RendererError):
    """Raised when ffmpeg is unavailable on PATH."""


class FFprobeNotFoundError(RendererError):
    """Raised when ffprobe is unavailable on PATH."""


class FFmpegCapabilityError(RendererError):
    """Raised when the installed FFmpeg lacks an MVP capability."""


class MissingRenderFontError(RendererError):
    """Raised when no safe local TrueType or OpenType font is available."""


class RenderInputError(RendererError):
    """Raised when render_plan.json or a referenced source is invalid."""


class RenderMediaProbeError(RendererError):
    """Raised when ffprobe cannot validate an input media file."""


class RenderExecutionError(RendererError):
    """Raised when a bounded FFmpeg process fails or times out."""


class RenderValidationError(RendererError):
    """Raised when the final encoded output violates the renderer contract."""


class RenderOutputExistsError(RendererError):
    """Raised when render/ exists without explicit overwrite permission."""
