"""Tests for OpenAI-backed content generation without API calls."""

import json
import sys
from dataclasses import asdict
from types import SimpleNamespace

import pytest
from openai import OpenAIError

from instagram_ai_factory.generator import (
    AFFILIATE_DISCLOSURE,
    generate_content_package,
)
from instagram_ai_factory.models import ContentBrief
from instagram_ai_factory.openai_generator import (
    CAPTION_MAX_LENGTH,
    IDEA_MAX_LENGTH,
    MAX_OUTPUT_TOKENS,
    OPENAI_MODEL,
    PROMPT_VERSION,
    SCRIPT_MAX_LENGTH,
    SYSTEM_PROMPT,
    OpenAIContentGenerationError,
    build_model_input,
    request_openai_content,
)


def make_brief(brief_data: dict[str, str]) -> ContentBrief:
    """Build a brief for OpenAI generator tests."""
    return ContentBrief(**brief_data)


def valid_model_response() -> str:
    """Return a valid structured model response."""
    return json.dumps(
        {
            "idea": "A focused content idea.",
            "script": "A concise video script.",
            "caption": "A useful caption with a clear call to action.",
        }
    )


def test_prompt_v4_contains_quality_compliance_research_and_video_rules() -> None:
    """Prompt 4.0 should preserve compliance and define the video contract."""
    required_fragments = (
        "Twórz po polsku",
        "mocnego, ale uczciwego hooka",
        "jednym konkretnym problemie odbiorcy",
        "Wprowadź produkt naturalnie",
        "jedną główną korzyść",
        "krótka rolka",
        "CTA bez nachalnej sprzedaży",
        "W CTA nie używaj technicznych określeń „link afiliacyjny” ani „afiliacja”",
        "informacja komercyjna jest dodawana przez aplikację",
        "nie kopiuje skryptu słowo w słowo",
        "hook, problem, rozwiązanie, korzyść, CTA",
        "prostego, naturalnego języka i krótkich zdań",
        "pustych sloganów marketingowych",
        "nadmiernej liczby emoji",
        "Nie wymyślaj cech produktu ani doświadczeń autora",
        "fikcyjnych opinii ani testimoniali",
        "Nie gwarantuj wyników",
        "fałszywej presji ani sztucznej pilności",
        "twierdzeń medycznych, prawnych ani finansowych",
        "wyłącznie informacji znajdujących się w briefie",
        "Nie przypisuj autorowi pierwszoosobowych doświadczeń",
        "selected_research_idea",
        "Rozwiń dokładnie jego główny concept",
        "zachowaj content_angle",
        "Oprzyj otwarcie na rekomendowanym hooku",
        "nie zmieniaj sensu",
        "Nie wybieraj innego głównego konceptu",
        "nie wymyślaj nowych dowodów trendu",
        "total_score wyłącznie jako heurystykę",
        "Nie wspominaj odbiorcy o scoringu, research_id, signal_id",
        "pionowy film 9:16 trwający 15–30 sekund",
        "4–7",
        "Voiceover i krótki tekst ekranowy mają być po polsku",
        "asset_search_query",
        "faceless content",
        "safe_zone=true",
        "prostą scenografię",
        "materiale bez licencji",
        "produkt nie gwarantuje",
        "Dopasuj visual_action do asset_strategy",
        "product_image oznacza statyczny produkt lub zdjęcie",
        "Dozwolone są zoom, pan",
        "wskazywania dłonią",
        "stock_video może zawierać ruch dłoni, przedmiotów i kamery",
        "nie może\n    udawać konkretnego produktu",
        "screen_recording opisuje wyłącznie działania wykonywane na ekranie",
        "generated_image jest statyczną sceną",
        "text_animation opisuje ruch tekstu, ikon lub prostych kształtów",
        "bez określeń „link afiliacyjny” i „afiliacja”",
        "Nie zwracaj full_voiceover",
    )

    assert PROMPT_VERSION == "4.0"
    assert AFFILIATE_DISCLOSURE not in SYSTEM_PROMPT
    for fragment in required_fragments:
        assert fragment in SYSTEM_PROMPT


def test_openai_generator_maps_response_and_metadata(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A valid model response should map to the existing package contract."""
    captured_input: list[dict[str, str]] = []

    def fake_request(model_input: list[dict[str, str]]) -> str:
        captured_input.extend(model_input)
        return valid_model_response()

    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        fake_request,
    )
    brief = make_brief(brief_data)

    package = generate_content_package(brief, generator_name="openai")

    assert package.idea == "A focused content idea.\n"
    assert package.script == "A concise video script.\n"
    assert package.caption.startswith(f"{AFFILIATE_DISCLOSURE}\n\n")
    assert package.caption.count(AFFILIATE_DISCLOSURE) == 1
    assert package.caption.count(brief.affiliate_url) == 1
    assert package.caption.endswith(f"{brief.affiliate_url}\n")
    assert package.metadata == {
        "content_id": package.content_id,
        **asdict(brief),
        "generation_method": "openai",
        "prompt_version": PROMPT_VERSION,
        "model": OPENAI_MODEL,
    }
    serialized_input = json.dumps(captured_input, ensure_ascii=False)
    assert "affiliate_url" not in serialized_input
    assert brief.affiliate_url not in serialized_input


def test_openai_generator_removes_affiliate_url_from_all_model_input_fields(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The exact affiliate URL should never reach the model through other fields."""
    affiliate_url = brief_data["affiliate_url"]
    brief_data["product_description"] = f"Description {affiliate_url} after"
    brief_data["call_to_action"] = f"Visit {affiliate_url} now"
    brief_data["audience_problem"] = f"Problem {affiliate_url} repeated {affiliate_url}"
    brief_data["audience"] = f"Audience {AFFILIATE_DISCLOSURE} after"
    captured_input: list[dict[str, str]] = []

    def fake_request(model_input: list[dict[str, str]]) -> str:
        captured_input.extend(model_input)
        return valid_model_response()

    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        fake_request,
    )
    brief = make_brief(brief_data)

    generate_content_package(brief, generator_name="openai")

    serialized_input = json.dumps(captured_input, ensure_ascii=False)
    sanitized_brief = json.loads(captured_input[1]["content"])
    assert affiliate_url not in serialized_input
    assert AFFILIATE_DISCLOSURE not in serialized_input
    assert sanitized_brief["product_description"] == "Description  after"
    assert sanitized_brief["call_to_action"] == "Visit  now"
    assert sanitized_brief["audience_problem"] == "Problem  repeated "
    assert sanitized_brief["audience"] == "Audience  after"
    assert affiliate_url in brief.product_description
    assert affiliate_url in brief.call_to_action
    assert affiliate_url in brief.audience_problem


@pytest.mark.parametrize(
    "model_caption",
    [
        "Caption without a link.",
        "Caption with one link: {url}",
        "{disclosure}\n\nCaption returned with a disclosure.",
        (
            "{disclosure}\n{disclosure}\nFirst {url}\n\n"
            "Second {url} and third {url}"
        ),
    ],
)
def test_openai_caption_contains_affiliate_url_exactly_once(
    brief_data: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    model_caption: str,
) -> None:
    """The final caption should append one controlled affiliate URL."""
    brief = make_brief(brief_data)
    response = json.dumps(
        {
            "idea": "Idea without a link.",
            "script": "Script without a link.",
            "caption": model_caption.format(
                url=brief.affiliate_url,
                disclosure=AFFILIATE_DISCLOSURE,
            ),
        }
    )
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: response,
    )

    package = generate_content_package(brief, generator_name="openai")

    assert package.caption.startswith(f"{AFFILIATE_DISCLOSURE}\n\n")
    assert package.caption.count(AFFILIATE_DISCLOSURE) == 1
    assert package.caption.count(brief.affiliate_url) == 1
    assert brief.affiliate_url not in package.idea
    assert brief.affiliate_url not in package.script


@pytest.mark.parametrize("field_name", ["idea", "script"])
def test_openai_generator_rejects_affiliate_url_outside_caption(
    brief_data: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
) -> None:
    """An affiliate URL in idea or script must never reach package files."""
    brief = make_brief(brief_data)
    response_data = {
        "idea": "Idea",
        "script": "Script",
        "caption": "Caption",
    }
    response_data[field_name] = f"Content {brief.affiliate_url}"
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(response_data),
    )

    with pytest.raises(OpenAIContentGenerationError, match="outside the caption"):
        generate_content_package(brief, generator_name="openai")


def test_openai_generator_requires_api_key(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """OpenAI generation should fail clearly when the environment key is absent."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(OpenAIContentGenerationError, match="OPENAI_API_KEY is not set"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


def test_openai_generator_rejects_missing_response_field(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A response missing a required field should be rejected."""
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps({"idea": "Idea", "script": "Script"}),
    )

    with pytest.raises(OpenAIContentGenerationError, match="contain exactly"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


def test_openai_generator_rejects_empty_response_field(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A response containing an empty field should be rejected."""
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(
            {"idea": "Idea", "script": " ", "caption": "Caption"}
        ),
    )

    with pytest.raises(OpenAIContentGenerationError, match="non-empty string"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


def test_openai_generator_rejects_non_string_response_field(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A response containing a non-string field should be rejected."""
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(
            {"idea": "Idea", "script": 42, "caption": "Caption"}
        ),
    )

    with pytest.raises(OpenAIContentGenerationError, match="non-empty string"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


def test_openai_generator_rejects_additional_response_field(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Local validation should reject fields outside the response contract."""
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(
            {
                "idea": "Idea",
                "script": "Script",
                "caption": "Caption",
                "debug": "unexpected",
            }
        ),
    )

    with pytest.raises(OpenAIContentGenerationError, match="contain exactly"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


@pytest.mark.parametrize(
    ("field_name", "maximum_length"),
    [
        ("idea", IDEA_MAX_LENGTH),
        ("script", SCRIPT_MAX_LENGTH),
        ("caption", CAPTION_MAX_LENGTH),
    ],
)
def test_openai_generator_rejects_response_field_over_length_limit(
    brief_data: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
    maximum_length: int,
) -> None:
    """Each model response field should have an explicit local length limit."""
    response_data = {
        "idea": "Idea",
        "script": "Script",
        "caption": "Caption",
    }
    response_data[field_name] = "x" * (maximum_length + 1)
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(response_data),
    )

    with pytest.raises(OpenAIContentGenerationError, match="maximum length"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


@pytest.mark.parametrize(
    ("field_name", "maximum_length"),
    [
        ("idea", IDEA_MAX_LENGTH),
        ("script", SCRIPT_MAX_LENGTH),
        ("caption", CAPTION_MAX_LENGTH),
    ],
)
def test_openai_generator_accepts_response_field_at_length_limit(
    brief_data: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    field_name: str,
    maximum_length: int,
) -> None:
    """Each response field should accept a value exactly at its length limit."""
    response_data = {
        "idea": "Idea",
        "script": "Script",
        "caption": "Caption",
    }
    response_data[field_name] = "x" * maximum_length
    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setattr(
        "instagram_ai_factory.openai_generator.request_openai_content",
        lambda model_input: json.dumps(response_data),
    )

    generate_content_package(make_brief(brief_data), generator_name="openai")


def test_openai_generator_does_not_mask_programming_error(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unexpected programming error should propagate unchanged."""
    class FailingResponses:
        def create(self, **parameters: object) -> None:
            raise RuntimeError("unexpected programming defect")

    class FakeOpenAI:
        def __init__(self) -> None:
            self.responses = FailingResponses()

    monkeypatch.setenv("OPENAI_API_KEY", "configured")
    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(OpenAI=FakeOpenAI, OpenAIError=OpenAIError),
    )

    with pytest.raises(RuntimeError, match="unexpected programming defect"):
        generate_content_package(make_brief(brief_data), generator_name="openai")


def test_openai_request_handles_missing_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing optional installation should produce a controlled error."""
    monkeypatch.setitem(sys.modules, "openai", None)

    with pytest.raises(OpenAIContentGenerationError, match="not installed"):
        request_openai_content([])


def test_openai_request_sets_output_token_limit(
    brief_data: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The SDK request should use the selected model and structured output contract."""
    captured_parameters: dict[str, object] = {}

    class FakeResponses:
        def create(self, **parameters: object) -> SimpleNamespace:
            captured_parameters.update(parameters)
            return SimpleNamespace(output_text=valid_model_response())

    class FakeOpenAI:
        def __init__(self) -> None:
            self.responses = FakeResponses()

    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(OpenAI=FakeOpenAI, OpenAIError=OpenAIError),
    )
    affiliate_url = brief_data["affiliate_url"]
    brief_data["call_to_action"] = (
        f"Open {affiliate_url} now {AFFILIATE_DISCLOSURE}"
    )
    model_input = build_model_input(make_brief(brief_data))

    raw_response = request_openai_content(model_input)

    assert raw_response == valid_model_response()
    assert captured_parameters["model"] == OPENAI_MODEL
    assert captured_parameters["max_output_tokens"] == MAX_OUTPUT_TOKENS
    assert captured_parameters["text"] == {
        "format": {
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
                "required": ["idea", "script", "caption"],
                "additionalProperties": False,
            },
        }
    }
    assert affiliate_url not in json.dumps(captured_parameters["input"])
    assert AFFILIATE_DISCLOSURE not in json.dumps(captured_parameters["input"])


def test_openai_request_converts_official_sdk_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An official SDK error should become a safe application error."""
    class FailingResponses:
        def create(self, **parameters: object) -> None:
            raise OpenAIError("provider detail")

    class FakeOpenAI:
        def __init__(self) -> None:
            self.responses = FailingResponses()

    monkeypatch.setitem(
        sys.modules,
        "openai",
        SimpleNamespace(OpenAI=FakeOpenAI, OpenAIError=OpenAIError),
    )

    with pytest.raises(
        OpenAIContentGenerationError, match="API request failed"
    ) as error:
        request_openai_content([])

    assert "provider detail" not in str(error.value)
