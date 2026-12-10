"""Checks whether scores differ between demographic groups: python -m scoutsort.fairness_audit

This is the one place allowed to read `player_demographics`. It runs after the
fact, outside the agent, and nothing it finds feeds back into a search.
"""

from __future__ import annotations

import os
import random
from collections import defaultdict
from statistics import fmean

import openpyxl

from .config import DATA_FILE, DEFAULT_MIN_MINUTES
from .data import load_dataset, read_sheet
from .models import ROLE_POSITIONS, Need, PlanDraft
from .stages.execution import Workspace, filter_pool, score_fit
from .stages.planning import build_plan, house_weights


def neutral_scores() -> dict[str, float]:
    """Every player scored at their main position with house weights and no limits."""
    data, scores = load_dataset(), {}
    for role in (r for r in ROLE_POSITIONS if r != "midfielder"):  # covered by its three sub-roles
        plan = build_plan(PlanDraft(priorities=[], approach=""), house_weights(role, data.category_weights))
        ws = Workspace(need=Need(role=role, min_minutes=DEFAULT_MIN_MINUTES), plan=plan, data=data, size=8)
        filter_pool(ws)
        score_fit(ws)
        scores |= {pid: c.score for pid, c in ws.scored.items()
                   if c.player.primary_position in ROLE_POSITIONS[role] and c.player.minutes >= DEFAULT_MIN_MINUTES}
    return scores


def audit(field: str, rounds: int = 5000) -> tuple[dict[str, tuple[int, float]], float, float]:
    """Group -> (players, mean score), the widest gap, and how often chance alone gives a gap that wide."""
    wb = openpyxl.load_workbook(os.environ.get("SCOUTSORT_DATA") or DATA_FILE, read_only=True, data_only=True)
    group = {r["player_id"]: r[field] for r in read_sheet(wb, "player_demographics", fairness_audit=True)}
    pairs = [(group[pid], s) for pid, s in neutral_scores().items() if group.get(pid)]

    def gap(labels: list[str], values: list[float]) -> tuple[dict[str, list[float]], float]:
        by = defaultdict(list)
        for label, value in zip(labels, values):
            by[label].append(value)
        means = [fmean(v) for v in by.values()]
        return by, max(means) - min(means)

    labels, values = [g for g, _ in pairs], [s for _, s in pairs]
    by, observed = gap(labels, values)
    rng, wider = random.Random(0), 0
    for _ in range(rounds):
        rng.shuffle(labels)
        wider += gap(labels, values)[1] >= observed
    return {g: (len(v), fmean(v)) for g, v in sorted(by.items())}, observed, wider / rounds


if __name__ == "__main__":
    for name in ("ethnicity", "race"):
        groups, widest, chance = audit(name)
        print(f"\n{name}")
        for label, (count, mean) in groups.items():
            print(f"  {label:34} {count:4} players   mean score {mean:5.1f}")
        verdict = "no sign of a difference" if chance >= 0.05 else "REVIEW: wider than chance usually gives"
        print(f"  Widest gap {widest:.1f} points; chance alone gives this {chance:.0%} of the time: {verdict}")
