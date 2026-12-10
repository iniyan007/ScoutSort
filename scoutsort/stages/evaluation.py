"""Stage 5, Evaluation: is this shortlist safe to show?

Checks the finished list against the need, not against the code that made it.
"""

from __future__ import annotations

from ..config import STABILITY_SHIFT
from ..models import Candidate, Check, Shortlist
from .execution import Workspace, combine, limits_missed, weighted_stats


def _stability(ws: Workspace) -> tuple[int, int]:
    """How many ranked players stay listed when the key weights move up or down."""
    ranked = {c.player.id for c in ws.shortlist.ranked}
    pool = [c for c in ws.scored.values()
            if not ws.misses[c.player.id] and c.player.minutes >= max(1, ws.need.min_minutes or 0)]
    always = set(ranked)
    for metric in ws.plan.because or ws.plan.metric_weights:
        for shift in (1 - STABILITY_SHIFT, 1 + STABILITY_SHIFT):
            weights = {m: w * (shift if m == metric else 1) for m, w in ws.plan.metric_weights.items()}
            order = sorted(pool, key=lambda c: -combine(weighted_stats(c.metrics, weights), c.role_score))
            always &= {c.player.id for c in order[:len(ranked)]}
    return len(always), len(ranked)


def evaluate(ws: Workspace, replaced_reasons: int) -> list[Check]:
    s: Shortlist = ws.shortlist
    shown: list[Candidate] = s.ranked + s.limited_data
    minimum = ws.need.min_minutes or 0
    broken = [c.player.name for c in shown if limits_missed(c.player, ws.need)]
    mixed = [c.player.name for c in s.ranked if c.player.minutes < minimum]
    unlabelled = [c.player.name for c in s.limited_data if not any(f.startswith("Limited data") for f in c.flags)]
    ordered = all(a.score >= b.score for a, b in zip(s.ranked, s.ranked[1:]))
    level = sum(c.level_with_previous for c in s.ranked)
    stable, total = _stability(ws)
    return [
        Check(name="Limits respected", passed=not broken,
              detail=f"Breaks a limit: {', '.join(broken)}" if broken else "Every listed player meets every limit you set"),
        Check(name="Limited data kept separate", passed=not mixed and not unlabelled,
              detail="Needs review: " + ", ".join(mixed + unlabelled) if mixed or unlabelled
              else f"Players under {minimum} minutes are labelled and not ranked"),
        Check(name="Ranking consistent", passed=ordered,
              detail=f"Scores run high to low; {level} marked level with the player above" if ordered
              else "Scores are out of order"),
        Check(name="Reasons match the data", passed=all(c.reason for c in shown),
              detail=f"{len(shown)} reasons checked" + (f", {replaced_reasons} replaced with a plain summary"
                                                       if replaced_reasons else "")),
        Check(name="Ranking steady", passed=total == 0 or stable / total >= 0.6,
              detail=f"{stable} of {total} stay listed when any key weight moves by {STABILITY_SHIFT:.0%}"),
    ]
