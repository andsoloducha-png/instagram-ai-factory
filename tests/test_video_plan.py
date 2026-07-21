"""Behavior tests for the production-ready video-plan contract."""

from copy import deepcopy

import pytest

from instagram_ai_factory.generator import AFFILIATE_DISCLOSURE
from instagram_ai_factory.video_plan import (
    MAX_ASSET_SEARCH_QUERY_LENGTH,
    MAX_ON_SCREEN_TEXT_LENGTH,
    MAX_ON_SCREEN_TEXT_WORDS,
    MAX_VOICEOVER_WORDS_PER_SECOND,
    VideoPlanValidationError,
    validate_video_plan,
)

AFFILIATE_URL = "https://example.com/affiliate/product"


def valid_plan_data() -> dict[str, object]:
    """Return a valid raw plan without application-owned full_voiceover."""
    scenes = [
        {
            "scene_number": number,
            "start_seconds": (number - 1) * 4,
            "duration_seconds": 4,
            "visual_description": "Pionowe ujęcie dłoni nad czystym biurkiem.",
            "visual_action": "Dłoń przesuwa jeden przedmiot.",
            "asset_strategy": "stock_video",
            "asset_search_query": f"hands move desk object scene {number}",
            "voiceover": f"Krótki polski voiceover sceny numer {number}.",
            "on_screen_text": f"Scena {number}",
            "transition": "cut",
            "text_position": "center",
            "safe_zone": True,
        }
        for number in range(1, 6)
    ]
    return {
        "format": "short_form_vertical",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "duration_seconds": 20,
        "platforms": ["instagram", "tiktok"],
        "language": "pl",
        "scenes": scenes,
        "production_notes": ["Zachowaj bezpieczne marginesy interfejsu."],
    }


def validate(data: object):
    """Validate with the identifiers used by malicious-plan tests."""
    return validate_video_plan(
        data,
        affiliate_url=AFFILIATE_URL,
        forbidden_identifiers=("research-secret-123", "idea-secret-456"),
    )


def test_valid_plan_builds_timing_voiceover_and_readability_contract() -> None:
    """A plan should expose a contiguous renderer-ready timeline."""
    plan = validate(valid_plan_data())

    assert 4 <= len(plan.scenes) <= 7
    assert 15 <= plan.duration_seconds <= 30
    assert [scene.scene_number for scene in plan.scenes] == [1, 2, 3, 4, 5]
    assert [scene.start_seconds for scene in plan.scenes] == [0, 4, 8, 12, 16]
    assert sum(scene.duration_seconds for scene in plan.scenes) == 20
    assert plan.scenes[-1].start_seconds + plan.scenes[-1].duration_seconds == 20
    assert plan.full_voiceover == " ".join(
        scene.voiceover for scene in plan.scenes
    )
    for scene in plan.scenes:
        assert 2 <= scene.duration_seconds <= 8
        assert len(scene.voiceover.split()) <= (
            scene.duration_seconds * MAX_VOICEOVER_WORDS_PER_SECOND
        )
        assert len(scene.on_screen_text) <= MAX_ON_SCREEN_TEXT_LENGTH
        assert len(scene.on_screen_text.split()) <= MAX_ON_SCREEN_TEXT_WORDS
        assert len(scene.asset_search_query) <= MAX_ASSET_SEARCH_QUERY_LENGTH
        assert scene.safe_zone is True


@pytest.mark.parametrize(
    ("field_name", "value", "message"),
    [
        ("asset_strategy", "unknown", "asset_strategy"),
        ("transition", "wipe", "transition"),
        ("text_position", "left", "text_position"),
    ],
)
def test_unknown_scene_enums_are_rejected(
    field_name: str, value: str, message: str
) -> None:
    """Renderer enums should reject values it cannot implement."""
    data = valid_plan_data()
    data["scenes"][0][field_name] = value

    with pytest.raises(VideoPlanValidationError, match=message):
        validate(data)


def test_product_image_accepts_static_zoom_action() -> None:
    """A product photo may use a renderer-owned camera treatment."""
    data = valid_plan_data()
    data["scenes"][0]["asset_strategy"] = "product_image"
    data["scenes"][0]["visual_action"] = "Powolne przybliżenie produktu."

    plan = validate(data)

    assert plan.scenes[0].asset_strategy == "product_image"
    assert plan.scenes[0].visual_action == "Powolne przybliżenie produktu."


@pytest.mark.parametrize(
    "visual_action",
    ["Dłoń wpisuje zadanie.", "DŁOŃ WSKAZUJE PRODUKT."],
)
def test_product_image_rejects_actions_requiring_recorded_motion(
    visual_action: str,
) -> None:
    """A static product photo must not promise movement present only in video."""
    data = valid_plan_data()
    data["scenes"][0]["asset_strategy"] = "product_image"
    data["scenes"][0]["visual_action"] = visual_action

    with pytest.raises(VideoPlanValidationError, match="product_image"):
        validate(data)


def test_stock_video_accepts_hand_motion() -> None:
    """Recorded stock footage may explicitly contain a moving hand."""
    data = valid_plan_data()
    data["scenes"][0]["asset_strategy"] = "stock_video"
    data["scenes"][0]["visual_action"] = "Dłoń wpisuje zadanie."

    plan = validate(data)

    assert plan.scenes[0].visual_action == "Dłoń wpisuje zadanie."


def test_missing_additional_and_wrong_typed_fields_are_rejected() -> None:
    """The local contract should remain strict beyond Structured Outputs."""
    missing = valid_plan_data()
    del missing["scenes"][0]["voiceover"]
    with pytest.raises(VideoPlanValidationError, match="missing"):
        validate(missing)

    additional = valid_plan_data()
    additional["debug"] = True
    with pytest.raises(VideoPlanValidationError, match="additional"):
        validate(additional)

    wrong_type = valid_plan_data()
    wrong_type["duration_seconds"] = "20"
    with pytest.raises(VideoPlanValidationError, match="integer"):
        validate(wrong_type)


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("format", "landscape"),
        ("aspect_ratio", "16:9"),
        ("width", 720),
        ("height", 1280),
        ("language", "en"),
        ("duration_seconds", 31),
    ],
)
def test_fixed_video_contract_values_are_rejected(
    field_name: str, value: object
) -> None:
    """A future renderer should receive one exact MVP format."""
    data = valid_plan_data()
    data[field_name] = value

    with pytest.raises(VideoPlanValidationError):
        validate(data)


@pytest.mark.parametrize("platforms", [[], ["youtube"], ["instagram", "instagram"]])
def test_invalid_platform_lists_are_rejected(platforms: list[str]) -> None:
    """Plans require a unique non-empty subset of supported platforms."""
    data = valid_plan_data()
    data["platforms"] = platforms

    with pytest.raises(VideoPlanValidationError, match="platform"):
        validate(data)


def test_plan_must_match_expected_campaign_platforms() -> None:
    """The production plan should preserve its research target platforms."""
    with pytest.raises(VideoPlanValidationError, match="target platforms"):
        validate_video_plan(
            valid_plan_data(),
            affiliate_url=AFFILIATE_URL,
            expected_platforms=("instagram",),
        )


def test_empty_string_false_safe_zone_and_model_full_voiceover_are_rejected() -> None:
    """All strings and safety flags are strict, and voiceover is app-owned."""
    empty = valid_plan_data()
    empty["scenes"][0]["visual_action"] = "  "
    with pytest.raises(VideoPlanValidationError, match="non-empty string"):
        validate(empty)

    unsafe = valid_plan_data()
    unsafe["scenes"][0]["safe_zone"] = False
    with pytest.raises(VideoPlanValidationError, match="safe_zone"):
        validate(unsafe)

    independent_voiceover = valid_plan_data()
    independent_voiceover["full_voiceover"] = "Model-owned duplicate."
    with pytest.raises(VideoPlanValidationError, match="additional"):
        validate(independent_voiceover)


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        ("voiceover", AFFILIATE_URL, "affiliate URL"),
        ("production_note", AFFILIATE_DISCLOSURE.lower(), "disclosure"),
        ("voiceover", "Zobacz https://other.example/path", "full URL"),
        ("on_screen_text", "Zobacz https://other.example/path", "full URL"),
        ("visual_description", "Kadr https://other.example/path", "full URL"),
        ("voiceover", "Techniczny research_id", "technical research"),
        ("on_screen_text", "idea-secret-456", "research identifiers"),
        ("visual_description", "Scoring gwarantuje wynik", "technical research"),
    ],
)
def test_managed_urls_and_technical_audience_text_are_rejected(
    path: str, value: str, message: str
) -> None:
    """Plans should not leak managed or internal values to the audience."""
    data = valid_plan_data()
    if path == "production_note":
        data["production_notes"][0] = value
    else:
        data["scenes"][0][path] = value

    with pytest.raises(VideoPlanValidationError, match=message):
        validate(data)


def test_invalid_timeline_and_scene_limits_are_rejected() -> None:
    """Scene numbering, starts, durations and totals should be coherent."""
    mutations = []
    wrong_number = valid_plan_data()
    wrong_number["scenes"][1]["scene_number"] = 3
    mutations.append(wrong_number)
    wrong_start = valid_plan_data()
    wrong_start["scenes"][1]["start_seconds"] = 5
    mutations.append(wrong_start)
    wrong_scene_duration = valid_plan_data()
    wrong_scene_duration["scenes"][0]["duration_seconds"] = 1
    mutations.append(wrong_scene_duration)
    wrong_total = valid_plan_data()
    wrong_total["duration_seconds"] = 21
    mutations.append(wrong_total)
    too_few = valid_plan_data()
    too_few["scenes"] = too_few["scenes"][:3]
    mutations.append(too_few)

    for data in mutations:
        with pytest.raises(VideoPlanValidationError):
            validate(data)


def test_voiceover_screen_text_and_query_limits_are_rejected() -> None:
    """Simple production heuristics should be enforced locally."""
    voiceover = valid_plan_data()
    voiceover["scenes"][0]["voiceover"] = "word " * 13
    with pytest.raises(VideoPlanValidationError, match="3 words per second"):
        validate(voiceover)

    screen = valid_plan_data()
    screen["scenes"][0]["on_screen_text"] = "x" * 81
    with pytest.raises(VideoPlanValidationError, match="80 characters"):
        validate(screen)

    screen_words = valid_plan_data()
    screen_words["scenes"][0]["on_screen_text"] = "x " * 13
    with pytest.raises(VideoPlanValidationError, match="12 words"):
        validate(screen_words)

    query = valid_plan_data()
    query["scenes"][0]["asset_search_query"] = "x" * 121
    with pytest.raises(VideoPlanValidationError, match="120 characters"):
        validate(query)


@pytest.mark.parametrize(
    "query",
    [
        "desk #productivity",
        "https://assets.example/desk",
        "www.assets.example/desk",
        "kliknij link",
        "click to buy",
    ],
)
def test_asset_query_must_describe_an_asset_not_a_cta(query: str) -> None:
    """Search terms remain passive renderer input and never a CTA or URL."""
    data = valid_plan_data()
    data["scenes"][0]["asset_search_query"] = query

    with pytest.raises(VideoPlanValidationError, match="asset_search_query"):
        validate(data)


def test_validation_does_not_mutate_raw_plan() -> None:
    """Building full_voiceover must leave the model response untouched."""
    data = valid_plan_data()
    original = deepcopy(data)

    plan = validate(data)

    assert data == original
    assert "full_voiceover" not in data
    assert plan.full_voiceover
