"""Comparing two players from a finished shortlist: who fits better, and where?

Plain Python. The compare-players skill explains this result and can't change it.
"""

from __future__ import annotations

from ..config import EVEN_CATEGORY_GAP, LEVEL_SCORE_GAP
from ..models import METRICS, Candidate, CategoryScore, HeadToHead, Lean
from .execution import weighted_stats


def _category_score(c: Candidate, category: str, weights: dict[str, float]) -> float | None:
    metrics = [m for m in c.metrics if METRICS[m.metric].category == category]
    return round(weighted_stats(metrics, weights), 1) if metrics else None


def _stronger(a: float | None, b: float | None) -> str:
    if a is None or b is None:
        return "unknown"
    if abs(a - b) < EVEN_CATEGORY_GAP:
        return "even"
    return "A" if a > b else "B"


def head_to_head(a: Candidate, b: Candidate, weights: dict[str, float], min_minutes: int) -> HeadToHead:
    """Uses the same weights as the shortlist, so it can't disagree with the fit scores on the cards."""
    shares: dict[str, float] = {}
    for metric, weight in weights.items():
        category = METRICS[metric].category
        shares[category] = shares.get(category, 0) + weight
    categories = []
    for category, share in sorted(shares.items(), key=lambda x: -x[1]):
        score_a, score_b = (_category_score(c, category, weights) for c in (a, b))
        categories.append(CategoryScore(category=category, share=round(100 * share), a=score_a, b=score_b,
                                        stronger=_stronger(score_a, score_b)))
    leans_to: Lean
    if min(a.player.minutes, b.player.minutes) < min_minutes:
        leans_to = "too_early"  # limited data is never ranked, so it isn't ranked here either
    elif round(abs(a.score - b.score), 1) < LEVEL_SCORE_GAP:
        leans_to = "level"
    else:
        leans_to = "A" if a.score > b.score else "B"
    return HeadToHead(leans_to=leans_to, categories=categories)
