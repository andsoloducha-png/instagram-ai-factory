"""Shared test fixtures."""

import pytest


@pytest.fixture
def brief_data() -> dict[str, str]:
    """Return a complete valid affiliate brief."""
    return {
        "niche": "home office",
        "product_name": "Focus Planner",
        "product_description": "A planner for three daily priorities.",
        "audience": "freelancers",
        "audience_problem": "Too many competing daily tasks.",
        "content_goal": "Show a simple prioritization method.",
        "call_to_action": "See the planner.",
        "affiliate_url": "https://example.com/affiliate/focus-planner",
    }


@pytest.fixture
def research_data(brief_data: dict[str, str]) -> dict[str, object]:
    """Return complete valid manual trend research input."""
    return {
        "niche": brief_data["niche"],
        "audience": brief_data["audience"],
        "audience_problem": brief_data["audience_problem"],
        "product_name": brief_data["product_name"],
        "product_description": brief_data["product_description"],
        "market": "PL",
        "platforms": ["instagram", "tiktok"],
        "trend_signals": [
            {
                "source": "manual",
                "topic": "three daily priorities",
                "description": "Manual sample notes interest in shorter task lists.",
                "freshness_score": 80,
                "momentum_score": 70,
                "evidence": "Fictional evidence used only by the automated test.",
            },
            {
                "source": "manual",
                "topic": "focus blocks",
                "description": "Manual sample notes interest in focus blocks.",
                "freshness_score": 70,
                "momentum_score": 65,
                "evidence": "Second fictional test observation.",
            },
        ],
    }
