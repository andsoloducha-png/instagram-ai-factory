"""Offline tests for deterministic providers and safe downloads."""

import hashlib
from pathlib import Path

import httpx
import pytest

from instagram_ai_factory.asset_errors import (
    AssetDownloadError,
    AssetSearchError,
    AssetValidationError,
    MissingPexelsApiKeyError,
)
from instagram_ai_factory.asset_provider import (
    MAX_ASSET_FILE_BYTES,
    MAX_DIVERSITY_SCORE_DROP,
    candidate_sort_key,
    download_pexels_video,
    local_product_candidates,
    parse_pexels_candidates,
    require_pexels_api_key,
    score_video_candidate,
    search_pexels_videos,
    select_candidate,
    select_local_product_candidate,
    validate_pexels_download_url,
)
from instagram_ai_factory.models import AssetCandidate

DOWNLOAD_URL = "https://videos.pexels.com/video-files/123/selected.mp4"


def pexels_payload(
    *,
    duration: int = 12,
    files: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    """Return a small valid Pexels-like payload."""
    if files is None:
        files = [
            {
                "id": 11,
                "quality": "hd",
                "file_type": "video/mp4",
                "width": 1080,
                "height": 1920,
                "link": DOWNLOAD_URL,
            },
            {
                "id": 12,
                "quality": "hd",
                "file_type": "video/mp4",
                "width": 2160,
                "height": 3840,
                "link": "https://videos.pexels.com/video-files/123/large.mp4",
            },
        ]
    return {
        "videos": [
            {
                "id": 123,
                "width": 1080,
                "height": 1920,
                "url": "https://www.pexels.com/video/123/",
                "duration": duration,
                "user": {
                    "id": 7,
                    "name": "Fixture Author",
                    "url": "https://www.pexels.com/@fixture-author",
                },
                "video_files": files,
            }
        ]
    }


def client_for(handler: httpx.MockTransport) -> httpx.Client:
    """Build a no-network client with redirects disabled."""
    return httpx.Client(transport=handler, follow_redirects=False, timeout=1)


def make_candidate(
    asset_id: str,
    *,
    score: int,
    width: int,
    height: int,
) -> AssetCandidate:
    """Build a compact candidate for deterministic ranking tests."""
    return AssetCandidate(
        provider="pexels",
        provider_asset_id=asset_id,
        media_type="video",
        width=width,
        height=height,
        duration_seconds=10.0,
        source_page_url="https://www.pexels.com/video/1/",
        download_url=DOWNLOAD_URL,
        author_name="Author",
        author_url="https://www.pexels.com/@author",
        license_name="Pexels License",
        license_url="https://www.pexels.com/license/",
        suitability_score=score,
        suitability_reasons=("test reason",),
    )


def test_scoring_is_bounded_and_deterministic() -> None:
    """Identical metadata should always produce the same transparent score."""
    first = score_video_candidate(
        width=1080,
        height=1920,
        duration_seconds=20,
        result_index=0,
        metadata_complete=True,
    )
    second = score_video_candidate(
        width=1080,
        height=1920,
        duration_seconds=20,
        result_index=0,
        metadata_complete=True,
    )

    assert first == second
    assert 0 <= first[0] <= 100
    assert first[1]


def test_selection_prefers_score_then_portrait_and_stable_id() -> None:
    """Ranking should use the documented deterministic tie-break order."""
    landscape = make_candidate("b", score=90, width=1920, height=1080)
    portrait_b = make_candidate("b", score=90, width=1080, height=1920)
    portrait_a = make_candidate("a", score=90, width=1080, height=1920)

    selected = select_candidate((landscape, portrait_b, portrait_a))

    assert selected == portrait_a
    assert candidate_sort_key(portrait_a) < candidate_sort_key(landscape)


def test_selection_reuses_best_when_unused_alternative_exceeds_score_drop() -> None:
    """Diversity must not replace a clearly better repeated stock asset."""
    best = make_candidate("best", score=100, width=1080, height=1920)
    weak = make_candidate(
        "weak",
        score=100 - MAX_DIVERSITY_SCORE_DROP - 1,
        width=1080,
        height=1920,
    )

    selected = select_candidate(
        (weak, best),
        used_provider_asset_ids=frozenset({"best"}),
    )

    assert selected == best


def test_selection_reuses_best_when_no_unused_alternative_exists() -> None:
    """A repeated stock remains valid when the provider returned no alternative."""
    best = make_candidate("best", score=100, width=1080, height=1920)

    selected = select_candidate(
        (best,),
        used_provider_asset_ids=frozenset({"best"}),
    )

    assert selected == best


def test_selection_uses_three_unique_candidates_when_scores_allow_it() -> None:
    """Sequential scene choices should be as unique as the score threshold allows."""
    candidates = (
        make_candidate("first", score=100, width=1080, height=1920),
        make_candidate("second", score=95, width=1080, height=1920),
        make_candidate("third", score=90, width=1080, height=1920),
    )
    used: set[str] = set()
    selected_ids: list[str] = []

    for _ in range(3):
        selected = select_candidate(
            candidates,
            used_provider_asset_ids=frozenset(used),
        )
        assert selected is not None
        selected_ids.append(selected.provider_asset_id)
        used.add(selected.provider_asset_id)

    assert selected_ids == ["first", "second", "third"]


def test_diverse_selection_is_deterministic() -> None:
    """Identical candidates and prior choices must produce an identical result."""
    candidates = (
        make_candidate("best", score=100, width=1080, height=1920),
        make_candidate("alternative-b", score=95, width=1080, height=1920),
        make_candidate("alternative-a", score=95, width=1080, height=1920),
    )
    used = frozenset({"best"})

    first = select_candidate(candidates, used_provider_asset_ids=used)
    second = select_candidate(reversed(candidates), used_provider_asset_ids=used)

    assert first == second
    assert first is not None
    assert first.provider_asset_id == "alternative-a"


def test_pexels_parser_prefers_manageable_portrait_variant() -> None:
    """A 1080x1920 file should rank ahead of the otherwise equivalent 4K file."""
    candidates = parse_pexels_candidates(pexels_payload(), scene_duration=4)

    assert len(candidates) == 2
    assert select_candidate(candidates).provider_asset_id == "123:11"
    assert all(0 <= candidate.suitability_score <= 100 for candidate in candidates)


def test_video_shorter_than_scene_is_rejected() -> None:
    """Stock video must cover the complete scene duration."""
    candidates = parse_pexels_candidates(
        pexels_payload(duration=3), scene_duration=4
    )

    assert candidates == ()


@pytest.mark.parametrize(
    "url",
    [
        "http://videos.pexels.com/video.mp4",
        "https://example.com/video.mp4",
        "https://localhost/video.mp4",
        "https://127.0.0.1/video.mp4",
        "https://10.0.0.1/video.mp4",
        "file:///tmp/video.mp4",
        "data://video/mp4;base64,AAAA",
        "https://videos.pexels.com/video-files/123/playlist.m3u8",
    ],
)
def test_download_url_rejects_unsafe_schemes_and_hosts(url: str) -> None:
    """User-controlled and private destinations must never reach the downloader."""
    with pytest.raises(AssetValidationError, match="Untrusted|MP4"):
        validate_pexels_download_url(url)


def test_missing_pexels_key_is_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The required key should come only from the environment."""
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)

    with pytest.raises(MissingPexelsApiKeyError, match="not set") as error:
        require_pexels_api_key()

    assert "Authorization" not in str(error.value)


@pytest.mark.parametrize("retry_status", [429, 500])
def test_search_retries_only_retryable_statuses(retry_status: int) -> None:
    """429 and selected 5xx responses receive one bounded retry."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.params["orientation"] == "portrait"
        assert request.url.params["size"] == "medium"
        assert request.url.params["locale"] == "pl-PL"
        assert request.url.params["per_page"] == "5"
        assert request.url.params["page"] == "1"
        assert request.headers["Authorization"] == "test-key"
        if calls == 1:
            return httpx.Response(retry_status, request=request)
        return httpx.Response(200, json=pexels_payload(), request=request)

    with client_for(httpx.MockTransport(handler)) as client:
        candidates = search_pexels_videos(
            client,
            api_key="test-key",
            query="desk work",
            scene_duration=4,
            max_candidates=5,
        )

    assert calls == 2
    assert candidates


def test_search_does_not_retry_401_or_expose_key() -> None:
    """Authentication errors fail once with a sanitized message."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, request=request)

    with client_for(httpx.MockTransport(handler)) as client:
        with pytest.raises(AssetSearchError, match="HTTP 401") as error:
            search_pexels_videos(
                client,
                api_key="top-secret-key",
                query="desk work",
                scene_duration=4,
                max_candidates=5,
            )

    assert calls == 1
    assert "top-secret-key" not in str(error.value)


def test_search_retries_timeout() -> None:
    """A transient timeout should receive one bounded retry."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout("timeout", request=request)
        return httpx.Response(200, json=pexels_payload(), request=request)

    with client_for(httpx.MockTransport(handler)) as client:
        candidates = search_pexels_videos(
            client,
            api_key="test-key",
            query="desk work",
            scene_duration=4,
            max_candidates=5,
        )

    assert calls == 2
    assert candidates


@pytest.mark.parametrize("payload", [{}, {"videos": "invalid"}, {"videos": [1]}])
def test_invalid_pexels_payload_is_rejected(payload: object) -> None:
    """Provider JSON is untrusted even when Structured Outputs are irrelevant."""
    with pytest.raises(AssetSearchError, match="invalid"):
        parse_pexels_candidates(payload, scene_duration=4)


def test_download_streams_file_and_returns_hash(tmp_path: Path) -> None:
    """A valid MP4 response should be atomically persisted and hashed."""
    content = b"small mocked mp4 bytes"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "video/mp4"},
            content=content,
            request=request,
        )

    destination = tmp_path / "selected.mp4"
    with client_for(httpx.MockTransport(handler)) as client:
        sha256, size = download_pexels_video(
            client,
            download_url=DOWNLOAD_URL,
            destination=destination,
        )

    assert destination.read_bytes() == content
    assert sha256 == hashlib.sha256(content).hexdigest()
    assert size == len(content)


@pytest.mark.parametrize(
    ("headers", "content", "message"),
    [
        ({"Content-Type": "text/html"}, b"not video", "Content-Type"),
        ({"Content-Type": "video/mp4"}, b"", "empty"),
        (
            {
                "Content-Type": "video/mp4",
                "Content-Length": str(MAX_ASSET_FILE_BYTES + 1),
            },
            b"x",
            "size limit",
        ),
    ],
)
def test_invalid_download_is_removed(
    tmp_path: Path,
    headers: dict[str, str],
    content: bytes,
    message: str,
) -> None:
    """Invalid content should leave neither destination nor temporary files."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers=headers,
            content=content,
            request=request,
        )

    destination = tmp_path / "selected.mp4"
    with client_for(httpx.MockTransport(handler)) as client:
        with pytest.raises(AssetDownloadError, match=message):
            download_pexels_video(
                client,
                download_url=DOWNLOAD_URL,
                destination=destination,
            )

    assert not destination.exists()
    assert list(tmp_path.iterdir()) == []


def test_streamed_size_limit_removes_partial_file(tmp_path: Path) -> None:
    """The byte counter should enforce the limit even without Content-Length."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "video/mp4"},
            content=b"12345",
            request=request,
        )

    with client_for(httpx.MockTransport(handler)) as client:
        with pytest.raises(AssetDownloadError, match="size limit"):
            download_pexels_video(
                client,
                download_url=DOWNLOAD_URL,
                destination=tmp_path / "selected.mp4",
                max_bytes=4,
            )

    assert list(tmp_path.iterdir()) == []


def test_download_does_not_follow_redirects(tmp_path: Path) -> None:
    """A redirect cannot move the download to an unvalidated destination."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            302,
            headers={"Location": "https://example.com/untrusted.mp4"},
            request=request,
        )

    with client_for(httpx.MockTransport(handler)) as client:
        with pytest.raises(AssetDownloadError, match="HTTP 302"):
            download_pexels_video(
                client,
                download_url=DOWNLOAD_URL,
                destination=tmp_path / "selected.mp4",
            )

    assert calls == 1
    assert list(tmp_path.iterdir()) == []


def test_local_product_search_does_not_follow_files_outside_root(
    tmp_path: Path,
) -> None:
    """Only direct allowlisted files inside product-assets are candidates."""
    product_root = tmp_path / "products"
    product_root.mkdir()
    matching = product_root / "focus-planner.png"
    matching.write_bytes(b"image")
    (product_root / "ignore.txt").write_text("ignore", encoding="utf-8")
    nested = product_root / "nested"
    nested.mkdir()
    (nested / "focus-planner.jpg").write_bytes(b"nested")

    candidates = local_product_candidates(
        product_root,
        product_name="Focus Planner",
    )
    selected = select_local_product_candidate(candidates)

    assert len(candidates) == 1
    assert selected is not None
    assert selected[1] == matching.resolve()
    assert selected[0].provider == "local"


def test_stock_diversity_state_does_not_affect_product_image_selection(
    tmp_path: Path,
) -> None:
    """Product-image ranking remains independent from stock reuse decisions."""
    product_root = tmp_path / "products"
    product_root.mkdir()
    preferred = product_root / "focus-planner.png"
    preferred.write_bytes(b"preferred")
    (product_root / "generic.png").write_bytes(b"generic")
    candidates = local_product_candidates(
        product_root,
        product_name="Focus Planner",
    )

    before_stock_selection = select_local_product_candidate(candidates)
    select_candidate(
        (make_candidate("stock", score=100, width=1080, height=1920),),
        used_provider_asset_ids=frozenset({"stock"}),
    )
    after_stock_selection = select_local_product_candidate(candidates)

    assert before_stock_selection == after_stock_selection
    assert after_stock_selection is not None
    assert after_stock_selection[1] == preferred.resolve()
