"""OpenAI-backed research generation with strict Structured Outputs."""

import json
import os
from dataclasses import asdict

from instagram_ai_factory.models import ResearchResult, TrendResearchInput
from instagram_ai_factory.openai_generator import OPENAI_MODEL
from instagram_ai_factory.research_generator import finalize_research_candidates
from instagram_ai_factory.research_validation import (
    CONTENT_ANGLES,
    RAW_SCORE_FIELDS,
    ResearchValidationError,
    validate_research_candidates,
)

RESEARCH_PROMPT_VERSION = "1.0"
RESEARCH_MAX_OUTPUT_TOKENS = 10000

RESEARCH_SYSTEM_PROMPT = """Tworzysz research pomysłów na krótkie treści po polsku.
Korzystaj wyłącznie z briefu i ręcznie dostarczonych trend_signals. Nie wymyślaj
dowodów, źródeł, cech produktu ani wyników. Wygeneruj dokładnie pięć odmiennych
pomysłów i odwołuj każdy z nich do co najmniej jednego istniejącego signal_id.

Każde rationale musi mieć dwie jawne części:
"Obserwacja z danych:" — opisuje wyłącznie dostarczone dane i evidence.
"Wniosek modelu:" — wyjaśnia interpretację oraz dopasowanie pomysłu.

Unikaj gwarancji wyników, fikcyjnych testimoniali, wymyślonych cech produktu,
sztucznej pilności oraz niepotwierdzonych twierdzeń medycznych, finansowych i
prawnych. Obniż compliance_safety, jeżeli pomysł zbliża się do tych obszarów.
Nie pisz w pierwszej osobie o doświadczeniu autora, użyciu produktu ani
osiągniętych rezultatach, jeśli dane wejściowe nie potwierdzają ich jawnie.
Dotyczy to konstrukcji takich jak „ja używam”, „u mnie zadziałało”, „mój dzień
wyglądał” i „przetestowałem”. Dozwolone są neutralne pytania, scenki i narracja
hipotetyczna, które nie przypisują autorowi niepotwierdzonych doświadczeń.
Oceń jawnie wszystkie surowe składowe w skali 0–100. Nie licz total_score i nie
wybieraj rekomendacji — robi to deterministycznie aplikacja. Zwróć wyłącznie JSON
zgodny ze schematem."""

SCORE_PROPERTIES = {
    field_name: {"type": "integer", "minimum": 0, "maximum": 100}
    for field_name in RAW_SCORE_FIELDS
}
RESEARCH_RESPONSE_FORMAT = {
    "type": "json_schema",
    "name": "trend_research_candidates",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "ideas": {
                "type": "array",
                "minItems": 5,
                "maxItems": 5,
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "concept": {"type": "string"},
                        "hook": {"type": "string"},
                        "content_angle": {
                            "type": "string",
                            "enum": sorted(CONTENT_ANGLES),
                        },
                        "supporting_signal_ids": {
                            "type": "array",
                            "minItems": 1,
                            "items": {"type": "string"},
                        },
                        "scores": {
                            "type": "object",
                            "properties": SCORE_PROPERTIES,
                            "required": sorted(RAW_SCORE_FIELDS),
                            "additionalProperties": False,
                        },
                        "rationale": {"type": "string"},
                    },
                    "required": [
                        "title",
                        "concept",
                        "hook",
                        "content_angle",
                        "supporting_signal_ids",
                        "scores",
                        "rationale",
                    ],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["ideas"],
        "additionalProperties": False,
    },
}


class OpenAIResearchGenerationError(RuntimeError):
    """Raised when OpenAI research cannot be generated safely."""


def build_research_model_input(
    research_input: TrendResearchInput,
) -> list[dict[str, str]]:
    """Build research model input from the complete non-secret research contract."""
    return [
        {"role": "system", "content": RESEARCH_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(
                asdict(research_input),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ),
        },
    ]


def request_openai_research(model_input: list[dict[str, str]]) -> str:
    """Call the public Responses API and return its structured text output."""
    try:
        from openai import OpenAI, OpenAIError
    except ImportError as error:
        message = "The 'openai' package is not installed."
        raise OpenAIResearchGenerationError(message) from error

    try:
        response = OpenAI().responses.create(
            model=OPENAI_MODEL,
            input=model_input,
            text={"format": RESEARCH_RESPONSE_FORMAT},
            max_output_tokens=RESEARCH_MAX_OUTPUT_TOKENS,
        )
        return response.output_text
    except OpenAIError as error:
        raise OpenAIResearchGenerationError(
            "OpenAI API research request failed."
        ) from error


def _parse_research_response(raw_response: str) -> object:
    try:
        return json.loads(raw_response)
    except (json.JSONDecodeError, TypeError) as error:
        raise OpenAIResearchGenerationError(
            "OpenAI returned an invalid research response."
        ) from error


def generate_openai_research(research_input: TrendResearchInput) -> ResearchResult:
    """Generate, validate, score and rank five OpenAI research candidates."""
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise OpenAIResearchGenerationError(
            "OPENAI_API_KEY is not set in the environment."
        )

    raw_response = request_openai_research(build_research_model_input(research_input))
    try:
        candidates = validate_research_candidates(
            _parse_research_response(raw_response),
            signal_ids={signal.signal_id for signal in research_input.trend_signals},
        )
    except ResearchValidationError as error:
        raise OpenAIResearchGenerationError(
            "OpenAI returned research that does not satisfy the data contract."
        ) from error

    try:
        return finalize_research_candidates(
            research_input,
            candidates,
            generation_method="openai",
            prompt_version=RESEARCH_PROMPT_VERSION,
        )
    except ResearchValidationError as error:
        raise OpenAIResearchGenerationError(
            "OpenAI returned research that does not satisfy the data contract."
        ) from error
