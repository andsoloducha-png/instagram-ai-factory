"""Pexels, fixture and local-product asset selection primitives."""

import hashlib
import ipaddress
import os
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from instagram_ai_factory.asset_errors import (
    AssetDownloadError,
    AssetSearchError,
    AssetValidationError,
    MissingPexelsApiKeyError,
)
from instagram_ai_factory.models import AssetCandidate, AssetSelection

PEXELS_SEARCH_URL = "https://api.pexels.com/v1/videos/search"
PEXELS_LICENSE_URL = "https://www.pexels.com/license/"
PEXELS_API_HOST = "api.pexels.com"
PEXELS_PAGE_HOSTS = {"pexels.com", "www.pexels.com"}
PEXELS_DOWNLOAD_HOSTS = {
    "videos.pexels.com",
    "player.vimeo.com",
    "vod-progressive.akamaized.net",
}
HTTP_TIMEOUT_SECONDS = 10.0
HTTP_RETRY_COUNT = 2
MAX_ASSET_FILE_BYTES = 25 * 1024 * 1024
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}
PRODUCT_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
SAFE_SLUG_PATTERN = re.compile(r"[^a-z0-9]+")
MAX_DIVERSITY_SCORE_DROP = 10


def create_http_client() -> httpx.Client:
    """Create a TLS-verifying client with redirects disabled."""
    return httpx.Client(
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=False,
    )


def require_pexels_api_key() -> str:
    """Read the Pexels key exclusively from the process environment."""
    api_key = os.getenv("PEXELS_API_KEY", "").strip()
    if not api_key:
        raise MissingPexelsApiKeyError(
            "PEXELS_API_KEY is not set in the environment."
        )
    return api_key


def _safe_https_url(
    url: str,
    *,
    allowed_hosts: set[str],
    context: str,
) -> str:
    if any(character.isspace() for character in url):
        raise AssetValidationError(f"Invalid {context} URL.")
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        parsed.port
    except ValueError as error:
        raise AssetValidationError(f"Invalid {context} URL.") from error
    if (
        parsed.scheme != "https"
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
        or hostname.casefold() not in allowed_hosts
    ):
        raise AssetValidationError(f"Untrusted {context} URL.")
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        return url
    if address.is_private or address.is_loopback or address.is_link_local:
        raise AssetValidationError(f"Untrusted {context} URL.")
    return url


def validate_pexels_download_url(url: str) -> str:
    """Allow only HTTPS hosts expected in Pexels video-file payloads."""
    safe_url = _safe_https_url(
        url,
        allowed_hosts=PEXELS_DOWNLOAD_HOSTS,
        context="Pexels download",
    )
    if Path(urlsplit(safe_url).path).suffix.casefold() != ".mp4":
        raise AssetValidationError("Pexels download URL must identify an MP4 file.")
    return safe_url


def _optional_pexels_page_url(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise AssetSearchError("Pexels returned invalid attribution metadata.")
    try:
        return _safe_https_url(
            value,
            allowed_hosts=PEXELS_PAGE_HOSTS,
            context=field_name,
        )
    except AssetValidationError as error:
        raise AssetSearchError(
            "Pexels returned invalid attribution metadata."
        ) from error


def _request_search(
    client: httpx.Client,
    *,
    api_key: str,
    query: str,
    max_candidates: int,
) -> httpx.Response:
    parameters = {
        "query": query,
        "orientation": "portrait",
        "size": "medium",
        "locale": "pl-PL",
        "per_page": max_candidates,
        "page": 1,
    }
    for attempt in range(HTTP_RETRY_COUNT + 1):
        try:
            response = client.get(
                PEXELS_SEARCH_URL,
                params=parameters,
                headers={"Authorization": api_key},
            )
        except httpx.TimeoutException as error:
            if attempt < HTTP_RETRY_COUNT:
                continue
            raise AssetSearchError("Pexels search timed out.") from error
        except httpx.HTTPError as error:
            raise AssetSearchError("Pexels search request failed.") from error
        if (
            response.status_code in RETRYABLE_STATUS_CODES
            and attempt < HTTP_RETRY_COUNT
        ):
            continue
        if response.status_code != 200:
            raise AssetSearchError(
                f"Pexels search failed with HTTP {response.status_code}."
            )
        return response
    raise AssetSearchError("Pexels search failed after limited retries.")


def _positive_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def score_video_candidate(
    *,
    width: int,
    height: int,
    duration_seconds: int,
    result_index: int,
    metadata_complete: bool,
) -> tuple[int, tuple[str, ...]]:
    """Score only observable production properties, never semantic relevance."""
    reasons: list[str] = []
    orientation_score = 30 if height >= width else 15
    reasons.append("portrait orientation" if height >= width else "croppable frame")

    distance = abs(width - 1080) + abs(height - 1920)
    if distance == 0:
        resolution_score = 25
        reasons.append("exact 1080x1920")
    elif width >= 720 and height >= 1280:
        resolution_score = 20
        reasons.append("at least 720x1280")
    else:
        resolution_score = 10
        reasons.append("usable lower resolution")

    if duration_seconds <= 30:
        duration_score = 20
        reasons.append("short-form duration")
    elif duration_seconds <= 60:
        duration_score = 15
        reasons.append("manageable duration")
    else:
        duration_score = 10
        reasons.append("long source duration")

    relevance_score = max(5, 10 - result_index)
    reasons.append("Pexels search order used as a limited relevance signal")
    pixels = width * height
    if pixels <= 1080 * 1920 * 1.5:
        manageable_score = 10
        reasons.append("manageable resolution variant")
    elif pixels <= 3840 * 2160:
        manageable_score = 5
        reasons.append("larger but bounded variant")
    else:
        manageable_score = 0
        reasons.append("oversized variant")
    metadata_score = 5 if metadata_complete else 0
    if metadata_complete:
        reasons.append("complete source attribution")
    score = (
        orientation_score
        + resolution_score
        + duration_score
        + relevance_score
        + manageable_score
        + metadata_score
    )
    return min(score, 100), tuple(reasons)


def _is_usable_video_variant(
    *, width: int, height: int, duration_seconds: int, scene_duration: int
) -> bool:
    if duration_seconds < scene_duration:
        return False
    if height >= width:
        return True
    return width >= 720 and height >= 1280


def parse_pexels_candidates(
    payload: object,
    *,
    scene_duration: int,
) -> tuple[AssetCandidate, ...]:
    """Validate provider payload and flatten safe MP4 variants into candidates."""
    if not isinstance(payload, dict) or not isinstance(payload.get("videos"), list):
        raise AssetSearchError("Pexels returned an invalid video search payload.")
    candidates: list[AssetCandidate] = []
    for result_index, raw_video in enumerate(payload["videos"]):
        if not isinstance(raw_video, dict):
            raise AssetSearchError("Pexels returned an invalid video search payload.")
        video_id = _positive_int(raw_video.get("id"))
        duration = _positive_int(raw_video.get("duration"))
        video_files = raw_video.get("video_files")
        if video_id is None or duration is None or not isinstance(video_files, list):
            raise AssetSearchError("Pexels returned an invalid video search payload.")
        source_page_url = _optional_pexels_page_url(raw_video.get("url"), "source")
        if source_page_url is None:
            raise AssetSearchError("Pexels returned invalid attribution metadata.")
        user = raw_video.get("user")
        if not isinstance(user, dict):
            raise AssetSearchError("Pexels returned invalid attribution metadata.")
        author_name = user.get("name")
        if not isinstance(author_name, str) or not author_name.strip():
            raise AssetSearchError("Pexels returned invalid attribution metadata.")
        author_url = _optional_pexels_page_url(user.get("url"), "author")
        for raw_file in video_files:
            if not isinstance(raw_file, dict):
                continue
            file_id = _positive_int(raw_file.get("id"))
            width = _positive_int(raw_file.get("width"))
            height = _positive_int(raw_file.get("height"))
            link = raw_file.get("link")
            if (
                file_id is None
                or width is None
                or height is None
                or raw_file.get("file_type") != "video/mp4"
                or not isinstance(link, str)
                or not _is_usable_video_variant(
                    width=width,
                    height=height,
                    duration_seconds=duration,
                    scene_duration=scene_duration,
                )
            ):
                continue
            try:
                download_url = validate_pexels_download_url(link)
            except AssetValidationError:
                continue
            score, reasons = score_video_candidate(
                width=width,
                height=height,
                duration_seconds=duration,
                result_index=result_index,
                metadata_complete=bool(source_page_url and author_name),
            )
            candidates.append(
                AssetCandidate(
                    provider="pexels",
                    provider_asset_id=f"{video_id}:{file_id}",
                    media_type="video",
                    width=width,
                    height=height,
                    duration_seconds=float(duration),
                    source_page_url=source_page_url,
                    download_url=download_url,
                    author_name=author_name.strip(),
                    author_url=author_url,
                    license_name="Pexels License",
                    license_url=PEXELS_LICENSE_URL,
                    suitability_score=score,
                    suitability_reasons=reasons,
                )
            )
    return tuple(candidates)


def search_pexels_videos(
    client: httpx.Client,
    *,
    api_key: str,
    query: str,
    scene_duration: int,
    max_candidates: int,
) -> tuple[AssetCandidate, ...]:
    """Search Pexels with fixed safe parameters and parse candidate variants."""
    response = _request_search(
        client,
        api_key=api_key,
        query=query,
        max_candidates=max_candidates,
    )
    try:
        payload = response.json()
    except ValueError as error:
        raise AssetSearchError("Pexels returned invalid JSON.") from error
    return parse_pexels_candidates(payload, scene_duration=scene_duration)


def candidate_sort_key(candidate: AssetCandidate) -> tuple[object, ...]:
    """Return the documented deterministic ranking and tie-break key."""
    width = candidate.width or 0
    height = candidate.height or 0
    portrait_rank = 0 if height >= width else 1
    resolution_distance = abs(width - 1080) + abs(height - 1920)
    pixel_count = width * height
    return (
        -candidate.suitability_score,
        portrait_rank,
        resolution_distance,
        pixel_count,
        candidate.provider_asset_id,
    )


def select_candidate(
    candidates: Iterable[AssetCandidate],
    *,
    used_provider_asset_ids: frozenset[str] = frozenset(),
) -> AssetCandidate | None:
    """Choose deterministically, preferring an acceptably scored unused asset."""
    ordered = sorted(candidates, key=candidate_sort_key)
    if not ordered:
        return None
    best = ordered[0]
    if best.provider_asset_id not in used_provider_asset_ids:
        return best
    minimum_alternative_score = best.suitability_score - MAX_DIVERSITY_SCORE_DROP
    return next(
        (
            candidate
            for candidate in ordered
            if candidate.provider_asset_id not in used_provider_asset_ids
            and candidate.suitability_score >= minimum_alternative_score
        ),
        best,
    )


def _digest_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(64 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    return digest.hexdigest(), size


def copy_validated_file(
    source: Path,
    destination: Path,
    *,
    allowed_extensions: set[str],
    max_bytes: int = MAX_ASSET_FILE_BYTES,
) -> tuple[str, int]:
    """Copy one allowlisted, non-empty local file through a temporary file."""
    source_path = source.resolve(strict=True)
    if (
        not source_path.is_file()
        or source_path.suffix.casefold() not in allowed_extensions
    ):
        raise AssetValidationError("Local asset has an unsupported file type.")
    source_size = source_path.stat().st_size
    if source_size <= 0 or source_size > max_bytes:
        raise AssetValidationError("Local asset is empty or exceeds the size limit.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", delete=False, dir=destination.parent, prefix=".asset-"
        ) as target:
            temporary_path = Path(target.name)
            with source_path.open("rb") as source_file:
                for chunk in iter(lambda: source_file.read(64 * 1024), b""):
                    target.write(chunk)
        digest, copied_size = _digest_file(temporary_path)
        if copied_size != source_size:
            raise AssetValidationError("Local asset copy failed validation.")
        temporary_path.replace(destination)
        temporary_path = None
        return digest, copied_size
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def download_pexels_video(
    client: httpx.Client,
    *,
    download_url: str,
    destination: Path,
    max_bytes: int = MAX_ASSET_FILE_BYTES,
) -> tuple[str, int]:
    """Stream one allowlisted MP4 into an atomic local file."""
    safe_url = validate_pexels_download_url(download_url)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        for attempt in range(HTTP_RETRY_COUNT + 1):
            try:
                with client.stream("GET", safe_url) as response:
                    if (
                        response.status_code in RETRYABLE_STATUS_CODES
                        and attempt < HTTP_RETRY_COUNT
                    ):
                        continue
                    if response.status_code != 200:
                        raise AssetDownloadError(
                            f"Pexels download failed with HTTP {response.status_code}."
                        )
                    content_type = response.headers.get("content-type", "").split(
                        ";", 1
                    )[0]
                    if content_type.casefold() != "video/mp4":
                        raise AssetDownloadError(
                            "Pexels download returned an unsupported Content-Type."
                        )
                    content_length = response.headers.get("content-length")
                    if content_length is not None:
                        try:
                            declared_size = int(content_length)
                        except ValueError as error:
                            raise AssetDownloadError(
                                "Pexels download returned invalid size metadata."
                            ) from error
                        if declared_size <= 0 or declared_size > max_bytes:
                            raise AssetDownloadError(
                                "Pexels download exceeds the file size limit."
                            )
                    digest = hashlib.sha256()
                    size = 0
                    with tempfile.NamedTemporaryFile(
                        mode="wb",
                        delete=False,
                        dir=destination.parent,
                        prefix=".asset-",
                        suffix=".mp4",
                    ) as target:
                        temporary_path = Path(target.name)
                        for chunk in response.iter_bytes(64 * 1024):
                            size += len(chunk)
                            if size > max_bytes:
                                raise AssetDownloadError(
                                    "Pexels download exceeds the file size limit."
                                )
                            target.write(chunk)
                            digest.update(chunk)
                    if size == 0:
                        raise AssetDownloadError(
                            "Pexels download returned an empty file."
                        )
                    temporary_path.replace(destination)
                    temporary_path = None
                    return digest.hexdigest(), size
            except httpx.TimeoutException as error:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
                    temporary_path = None
                if attempt < HTTP_RETRY_COUNT:
                    continue
                raise AssetDownloadError("Pexels download timed out.") from error
            except httpx.HTTPError as error:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
                    temporary_path = None
                raise AssetDownloadError("Pexels download request failed.") from error
        raise AssetDownloadError("Pexels download failed after limited retries.")
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _safe_slug(value: str) -> str:
    return SAFE_SLUG_PATTERN.sub("-", value.casefold()).strip("-") or "product"


def local_product_candidates(
    product_assets: Path | None,
    *,
    product_name: str,
) -> tuple[tuple[AssetCandidate, Path], ...]:
    """Enumerate only direct, safe image files from the user-supplied directory."""
    if product_assets is None:
        return ()
    try:
        root = product_assets.resolve(strict=True)
    except OSError:
        return ()
    if not root.is_dir():
        return ()
    product_slug = _safe_slug(product_name)
    candidates: list[tuple[AssetCandidate, Path]] = []
    for path in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
        try:
            resolved = path.resolve(strict=True)
        except OSError:
            continue
        if (
            not resolved.is_file()
            or resolved.parent != root
            or resolved.suffix.casefold() not in PRODUCT_IMAGE_EXTENSIONS
        ):
            continue
        size = resolved.stat().st_size
        if size <= 0 or size > MAX_ASSET_FILE_BYTES:
            continue
        filename_slug = _safe_slug(resolved.stem)
        name_match = product_slug in filename_slug
        score = 90 if name_match else 60
        name_reason = (
            "filename matches product slug"
            if name_match
            else "allowlisted local image"
        )
        reasons = (
            name_reason,
            "stable filename tie-break",
        )
        candidates.append(
            (
                AssetCandidate(
                    provider="local",
                    provider_asset_id=resolved.name,
                    media_type="image",
                    width=None,
                    height=None,
                    duration_seconds=None,
                    source_page_url=None,
                    download_url=None,
                    author_name=None,
                    author_url=None,
                    license_name="User-provided product asset",
                    license_url=None,
                    suitability_score=score,
                    suitability_reasons=reasons,
                ),
                resolved,
            )
        )
    return tuple(candidates)


def select_local_product_candidate(
    candidates: tuple[tuple[AssetCandidate, Path], ...],
) -> tuple[AssetCandidate, Path] | None:
    """Prefer product-name matches, then stable filename order."""
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda item: (-item[0].suitability_score, item[1].name.casefold()),
    )[0]


def selection_from_file(
    candidate: AssetCandidate,
    *,
    local_filename: str,
    sha256: str,
    file_size_bytes: int,
) -> AssetSelection:
    """Map a validated materialized candidate to the persisted selection."""
    return AssetSelection(
        provider=candidate.provider,
        provider_asset_id=candidate.provider_asset_id,
        media_type=candidate.media_type,
        source_page_url=candidate.source_page_url,
        author_name=candidate.author_name,
        license_name=candidate.license_name,
        original_width=candidate.width,
        original_height=candidate.height,
        original_duration_seconds=candidate.duration_seconds,
        local_filename=local_filename,
        sha256=sha256,
        file_size_bytes=file_size_bytes,
    )
