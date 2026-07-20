"""OpenAI-backed content package generation."""

import json
import os
from dataclasses import asdict

from instagram_ai_factory.generator import (
    AFFILIATE_DISCLOSURE,
    CAPTION_MAX_LENGTH,
    create_content_id,
    finalize_caption,
    sanitize_brief_text_fields,
    selected_research_idea_to_dict,
)
from instagram_ai_factory.models import (
    ContentBrief,
    ContentPackage,
    SelectedResearchIdea,
)

PROMPT_VERSION = "3.0"
OPENAI_MODEL = "gpt-5.6-sol"
MAX_OUTPUT_TOKENS = 6000
IDEA_MAX_LENGTH = 2000
SCRIPT_MAX_LENGTH = 6000
RESPONSE_FIELDS = ("idea", "script", "caption")
RESPONSE_FIELD_LIMITS = {
    "idea": IDEA_MAX_LENGTH,
    "script": SCRIPT_MAX_LENGTH,
    "caption": CAPTION_MAX_LENGTH,
}

SYSTEM_PROMPT = """Twórz po polsku pakiet treści afiliacyjnej na Instagram.
Zwróć idea, script i caption gotowe do ręcznej weryfikacji.

Cel treści:
- Zacznij od mocnego, ale uczciwego hooka.
- Skup się na jednym konkretnym problemie odbiorcy.
- Wprowadź produkt naturalnie i pokaż jedną główną korzyść.
- Przygotuj prosty scenariusz możliwy do nagrania jako krótka rolka.
- Zakończ naturalnym CTA bez nachalnej sprzedaży.
- W CTA nie używaj technicznych określeń „link afiliacyjny” ani „afiliacja”;
  informacja komercyjna jest dodawana przez aplikację.
- Napisz caption, który nie kopiuje skryptu słowo w słowo.

Struktura script: hook, problem, rozwiązanie, korzyść, CTA.

Jakość:
- Używaj prostego, naturalnego języka i krótkich zdań.
- Unikaj pustych sloganów marketingowych i nadmiernej liczby emoji.
- Nie składaj obietnic niepopartych briefem.

Compliance dla rynku polskiego:
- Używaj wyłącznie informacji znajdujących się w briefie oraz, jeśli został
  przekazany, w selected_research_idea.
- Nie wymyślaj cech produktu ani doświadczeń autora.
- Nie twórz fikcyjnych opinii ani testimoniali.
- Nie gwarantuj wyników.
- Nie twórz fałszywej presji ani sztucznej pilności.
- Nie twórz twierdzeń medycznych, prawnych ani finansowych bez danych z briefu.
- Nie przypisuj autorowi pierwszoosobowych doświadczeń, użycia produktu ani
  rezultatów, których nie potwierdzają dane wejściowe.

Jeśli dane wejściowe zawierają selected_research_idea:
- Rozwiń dokładnie jego główny concept i zachowaj content_angle.
- Oprzyj otwarcie na rekomendowanym hooku. Możesz poprawić jego brzmienie, ale
  nie zmieniaj sensu.
- Nie wybieraj innego głównego konceptu i nie wymyślaj nowych dowodów trendu.
- Traktuj total_score wyłącznie jako heurystykę, nigdy jako gwarancję skuteczności.
- Nie wspominaj odbiorcy o scoringu, research_id, signal_id ani innych danych
  technicznych.

Nie dodawaj URL, linków Markdown ani oznaczenia afiliacyjnego. Aplikacja dodaje je
deterministycznie. Zwróć wyłącznie dane zgodne z wymaganym schematem JSON."""

RESPONSE_FORMAT = {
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
        "required": list(RESPONSE_FIELDS),
        "additionalProperties": False,
    },
}


class OpenAIContentGenerationError(RuntimeError):
    """Raised when OpenAI content cannot be generated safely."""


def build_model_input(
    brief: ContentBrief,
    selected_idea: SelectedResearchIdea | None = None,
) -> list[dict[str, str]]:
    """Build model input without the affiliate URL."""
    safe_brief = sanitize_brief_text_fields(brief)
    user_data: object = safe_brief
    if selected_idea is not None:
        user_data = {
            "brief": safe_brief,
            "selected_research_idea": selected_research_idea_to_dict(
                selected_idea, brief.affiliate_url
            ),
        }
    model_input = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(user_data, ensure_ascii=False, sort_keys=True),
        },
    ]
    if brief.affiliate_url in json.dumps(model_input, ensure_ascii=False):
        raise OpenAIContentGenerationError(
            "Affiliate URL could not be removed from the model input."
        )
    if AFFILIATE_DISCLOSURE in json.dumps(model_input, ensure_ascii=False):
        raise OpenAIContentGenerationError(
            "Affiliate disclosure could not be removed from the model input."
        )
    return model_input


def request_openai_content(model_input: list[dict[str, str]]) -> str:
    """Call the OpenAI Responses API and return its structured text output."""
    try:
        from openai import OpenAI, OpenAIError
    except ImportError as error:
        message = "The 'openai' package is not installed."
        raise OpenAIContentGenerationError(message) from error

    try:
        client = OpenAI()
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=model_input,
            text={"format": RESPONSE_FORMAT},
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        return response.output_text
    except OpenAIError as error:
        message = "OpenAI API request failed."
        raise OpenAIContentGenerationError(message) from error


def validate_model_response(raw_response: str) -> dict[str, str]:
    """Validate the JSON returned by the model."""
    try:
        response_data = json.loads(raw_response)
    except (json.JSONDecodeError, TypeError) as error:
        message = "OpenAI returned an invalid content response."
        raise OpenAIContentGenerationError(message) from error

    if not isinstance(response_data, dict):
        raise OpenAIContentGenerationError(
            "OpenAI returned an invalid content response."
        )

    if set(response_data) != set(RESPONSE_FIELDS):
        raise OpenAIContentGenerationError(
            "OpenAI response must contain exactly idea, script, and caption."
        )

    content: dict[str, str] = {}
    for field_name in RESPONSE_FIELDS:
        value = response_data[field_name]
        if not isinstance(value, str) or not value.strip():
            raise OpenAIContentGenerationError(
                f"OpenAI response field '{field_name}' must be a non-empty string."
            )
        stripped_value = value.strip()
        maximum_length = RESPONSE_FIELD_LIMITS[field_name]
        if len(stripped_value) > maximum_length:
            raise OpenAIContentGenerationError(
                f"OpenAI response field '{field_name}' exceeds the maximum length "
                f"of {maximum_length} characters."
            )
        content[field_name] = stripped_value

    return content


def generate_openai_content_package(
    brief: ContentBrief,
    selected_idea: SelectedResearchIdea | None = None,
) -> ContentPackage:
    """Generate and map one OpenAI response to the package contract."""
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise OpenAIContentGenerationError(
            "OPENAI_API_KEY is not set in the environment."
        )

    model_input = build_model_input(brief, selected_idea)
    raw_response = request_openai_content(model_input)
    content = validate_model_response(raw_response)
    url_outside_caption = any(
        brief.affiliate_url in content[field_name]
        for field_name in ("idea", "script")
    )
    if url_outside_caption:
        raise OpenAIContentGenerationError(
            "OpenAI returned the affiliate URL outside the caption."
        )

    content_id = create_content_id(brief)
    metadata = {
        "content_id": content_id,
        **asdict(brief),
        "generation_method": "openai",
        "prompt_version": PROMPT_VERSION,
        "model": OPENAI_MODEL,
    }
    caption = finalize_caption(content["caption"], brief.affiliate_url)

    return ContentPackage(
        content_id=content_id,
        idea=f"{content['idea']}\n",
        script=f"{content['script']}\n",
        caption=caption,
        metadata=metadata,
    )
