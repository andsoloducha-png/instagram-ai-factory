"""Template research generation and application-owned result finalization."""

import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, replace
from typing import Literal

from instagram_ai_factory.models import (
    ContentAngle,
    ResearchIdea,
    ResearchIdeaCandidate,
    ResearchRawScores,
    ResearchResult,
    ResearchScores,
    TrendResearchInput,
)
from instagram_ai_factory.research_scoring import (
    calculate_total_score,
    select_recommended_idea,
)
from instagram_ai_factory.research_validation import (
    ResearchValidationError,
    validate_research_result,
)

ResearchGeneratorName = Literal["template", "openai"]
RESEARCH_GENERATOR_NAMES: tuple[ResearchGeneratorName, ...] = ("template", "openai")
TEMPLATE_ANGLES: tuple[ContentAngle, ...] = (
    "educational",
    "problem_solution",
    "storytelling",
    "comparison",
    "myth_busting",
)


def _safe_slug(value: str, *, fallback: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-") or fallback


def create_research_id(research_input: TrendResearchInput) -> str:
    """Create a deterministic, bounded and filesystem-safe research ID."""
    slug = _safe_slug(research_input.product_name, fallback="research")
    canonical = json.dumps(
        asdict(research_input),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"research-{slug[:40].rstrip('-')}-{digest}"


def _create_idea_id(candidate: ResearchIdeaCandidate) -> str:
    canonical = json.dumps(
        asdict(candidate), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"idea-{digest}"


def finalize_research_candidates(
    research_input: TrendResearchInput,
    candidates: tuple[ResearchIdeaCandidate, ...],
    *,
    generation_method: str,
    prompt_version: str | None = None,
) -> ResearchResult:
    """Calculate totals, rank candidates and validate the final contract."""
    ideas = tuple(
        ResearchIdea(
            idea_id=_create_idea_id(candidate),
            title=candidate.title,
            concept=candidate.concept,
            hook=candidate.hook,
            content_angle=candidate.content_angle,
            supporting_signal_ids=candidate.supporting_signal_ids,
            scores=ResearchScores(
                **asdict(candidate.scores),
                total_score=calculate_total_score(
                    candidate.scores, research_input.platforms
                ),
            ),
            rationale=candidate.rationale,
            recommended=False,
        )
        for candidate in candidates
    )
    if len({idea.idea_id for idea in ideas}) != len(ideas):
        raise ResearchValidationError(
            "Research candidates must produce unique stable idea IDs."
        )

    recommended = select_recommended_idea(ideas)
    ranked_ideas = tuple(
        replace(idea, recommended=idea.idea_id == recommended.idea_id)
        for idea in ideas
    )
    result = ResearchResult(
        market=research_input.market,
        platforms=research_input.platforms,
        analyzed_signals=research_input.trend_signals,
        ideas=ranked_ideas,
        recommended_idea_id=recommended.idea_id,
        generation_method=generation_method,
        prompt_version=prompt_version,
    )
    validate_research_result(result)
    return result


def _template_candidates(
    research_input: TrendResearchInput,
) -> tuple[ResearchIdeaCandidate, ...]:
    title_patterns = (
        "Jedna metoda na problem: {problem}",
        "Od problemu do prostszego działania",
        "Krótka historia zmiany podejścia",
        "Dwa sposoby podejścia do zadania",
        "Mit, który utrudnia skupienie",
    )
    concept_patterns = (
        "Wyjaśnij sygnał „{topic}” i pokaż, jak {product} porządkuje działanie.",
        "Nazwij problem odbiorcy, a następnie naturalnie pokaż rozwiązanie.",
        "Opowiedz neutralną, hipotetyczną sytuację bez fikcyjnego testimonialu.",
        "Porównaj działanie bez planu z użyciem opisanych cech produktu.",
        "Skoryguj popularne uproszczenie, opierając się wyłącznie na briefie.",
    )
    hook_patterns = (
        "Masz dużo zadań, ale nie wiesz, od czego zacząć?",
        "Ten jeden problem potrafi rozbić cały plan dnia.",
        "Wyobraź sobie dzień, w którym wybierasz tylko najważniejsze zadania.",
        "Co działa lepiej: długa lista czy jasne priorytety?",
        "Więcej zadań na liście nie zawsze oznacza większy postęp.",
    )
    score_variants = (
        (90, 88, 84, 92, 88, 82, 96),
        (86, 92, 90, 90, 90, 86, 95),
        (82, 84, 86, 78, 86, 90, 94),
        (80, 82, 82, 84, 84, 84, 93),
        (88, 86, 88, 88, 89, 87, 97),
    )

    candidates: list[ResearchIdeaCandidate] = []
    for index, angle in enumerate(TEMPLATE_ANGLES):
        signal = research_input.trend_signals[index % len(research_input.trend_signals)]
        variant = score_variants[index]
        trend_fit = int(
            ((signal.freshness_score + signal.momentum_score) / 2 + variant[0]) / 2
            + 0.5
        )
        scores = ResearchRawScores(
            trend_fit=trend_fit,
            product_fit=variant[1],
            hook_strength=variant[2],
            production_ease=variant[3],
            platform_fit_instagram=variant[4],
            platform_fit_tiktok=variant[5],
            compliance_safety=variant[6],
        )
        candidates.append(
            ResearchIdeaCandidate(
                title=title_patterns[index].format(
                    problem=research_input.audience_problem
                ),
                concept=(
                    concept_patterns[index].format(
                        topic=signal.topic, product=research_input.product_name
                    )
                    + f" Kontekst produktu: {research_input.product_description}"
                ),
                hook=hook_patterns[index],
                content_angle=angle,
                supporting_signal_ids=(signal.signal_id,),
                scores=scores,
                rationale=(
                    f"Obserwacja z danych: {signal.description} "
                    f"Dowód: {signal.evidence} "
                    "Wniosek modelu: ten kąt łączy ręcznie dostarczony sygnał "
                    "z problemem odbiorcy i opisem produktu."
                ),
            )
        )
    return tuple(candidates)


def generate_template_research(research_input: TrendResearchInput) -> ResearchResult:
    """Generate five deterministic ideas from manually supplied signals."""
    return finalize_research_candidates(
        research_input,
        _template_candidates(research_input),
        generation_method="deterministic_template",
    )


def generate_research(
    research_input: TrendResearchInput,
    *,
    generator_name: ResearchGeneratorName = "template",
    model_excluded_values: tuple[str, ...] = (),
) -> ResearchResult:
    """Generate research using the selected small MVP implementation."""
    if generator_name == "template":
        return generate_template_research(research_input)
    if generator_name == "openai":
        from instagram_ai_factory.openai_research_generator import (
            generate_openai_research,
        )

        return generate_openai_research(
            research_input, excluded_values=model_excluded_values
        )
    raise ValueError(f"Unsupported research generator: {generator_name}.")
