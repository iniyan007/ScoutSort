"""Stage 2, Planning: how will players be judged, and in what steps?"""

from __future__ import annotations

from collections import Counter

from ..models import METRICS, ROLE_GROUP, Plan, PlanDraft, PlanStep, metrics_for

STEPS = [
    PlanStep(tool="filter_pool", purpose="Keep players who can play the role and meet your limits"),
    PlanStep(tool="score_fit", purpose="Score each stat after adjusting for league strength and minutes"),
    PlanStep(tool="flag_risks", purpose="Mark warnings such as a weaker league or a long injury history"),
    PlanStep(tool="build_shortlist", purpose="Rank the best fits and list limited-data players separately"),
    PlanStep(tool="explain", purpose="Write a one-line reason for each player"),
]


def house_weights(role: str, category_weights: dict[str, dict[str, float]]) -> dict[str, float]:
    """The team's category weights for this position, shared equally inside each category."""
    metrics = metrics_for(role)
    categories = category_weights[ROLE_GROUP[role]]
    size = Counter(METRICS[m].category for m in metrics)
    raw = {m: categories[METRICS[m].category] / size[METRICS[m].category] for m in metrics}
    total = sum(raw.values())
    return {m: w / total for m, w in raw.items() if w}


def build_plan(draft: PlanDraft, house: dict[str, float]) -> Plan:
    """Tilts the house weights towards what the scout asked for (x2, x4 or x6)."""
    priorities = {p.metric: p for p in draft.priorities if p.metric in house}
    weights = {m: w * (2 * priorities[m].importance if m in priorities else 1) for m, w in house.items()}
    total = sum(weights.values())
    return Plan(metric_weights={m: w / total for m, w in weights.items()},
                because={m: p.because for m, p in priorities.items()},
                approach=draft.approach, steps=list(STEPS))
