"""Score a lead from 0 to 100 against an ideal customer profile (ICP)."""

import re

from .models import Lead


def has_phrase(text: str, phrases: list[str]) -> bool:
    """Match whole words only, so 'CTO' does not match 'Director'."""
    return any(
        re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE) for phrase in phrases
    )


def parse_headcount(value: str) -> tuple[float, float] | None:
    """'11-50' -> (11, 50), '10,001+' -> (10001, inf), '42' -> (42, 42)"""
    numbers = [int(n) for n in re.findall(r"\d+", value.replace(",", ""))]
    if not numbers:
        return None
    if len(numbers) > 1:
        return min(numbers[:2]), max(numbers[:2])
    return numbers[0], float("inf") if "+" in value else numbers[0]


def score_lead(lead: Lead, icp: dict) -> tuple[int, dict[str, int]]:
    """Return the total and the points earned for each rule."""
    weights = icp["weights"]
    low, high = icp["headcount"]
    size = parse_headcount(lead.headcount)

    matched = {
        "title": has_phrase(lead.title, icp["titles"])
        and not has_phrase(lead.title, icp.get("exclude_titles", [])),
        "industry": has_phrase(lead.industry, icp["industries"]),
        # A band such as 11-50 counts if any part of it falls inside the target range.
        "headcount": size is not None and size[0] <= high and size[1] >= low,
    }
    breakdown = {rule: weights[rule] if hit else 0 for rule, hit in matched.items()}
    return sum(breakdown.values()), breakdown
