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
