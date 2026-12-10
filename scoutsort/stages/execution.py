"""Stage 4, Execution: the tools. Plain, repeatable Python with no model calls.

Each tool reads and updates the shared Workspace. The orchestrator decides which
tools run and in what order.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from statistics import NormalDist, fmean, pstdev

from ..config import (
    COMPONENT_WEIGHTS,
    CONTRACT_SOON_MONTHS,
    LEVEL_SCORE_GAP,
    LIMITED_DATA_SIZE,
    LONG_INJURY_DAYS,
    NEAR_AGE_YEARS,
    NEAR_CONTRACT_MONTHS,
    NEAR_HEIGHT_CM,
    NEAR_MISS_SIZE,
    NEAR_WAGE_SHARE,
    PEER_MIN_MINUTES,
    SHRINK_MINUTES,
    UNKNOWN_PROFICIENCY,
    WEAK_LEAGUE_BELOW,
)
from ..data import Dataset
from ..models import METRICS, ROLE_POSITIONS, Candidate, MetricScore, Need, Plan, Player, Shortlist


@dataclass
class Workspace:
    need: Need
    plan: Plan
    data: Dataset
    size: int
    past_decisions: dict[str, str] = field(default_factory=dict)  # player id -> "Watchlist on 2026-12-08"
    pool: list[Player] = field(default_factory=list)  # can play the role
    misses: dict[str, list[Miss]] = field(default_factory=dict)  # by player id
    scored: dict[str, Candidate] = field(default_factory=dict)
    shortlist: Shortlist = field(default_factory=lambda: Shortlist(ranked=[], limited_data=[], near_misses=[], funnel=[]))


@dataclass(frozen=True)
class Miss:
    limit: str
    detail: str
    close: bool  # near enough that the scout may want to see the player anyway


def limits_missed(p: Player, need: Need) -> list[Miss]:
    """Limits this player breaks. Unknown values are flagged later, never treated as a miss."""
    out = []
    if need.max_age is not None and p.age > need.max_age:
        out.append(Miss("age", f"Age {p.age}, your limit is {need.max_age}", p.age - need.max_age <= NEAR_AGE_YEARS))
    if need.min_age is not None and p.age < need.min_age:
        out.append(Miss("age", f"Age {p.age}, your minimum is {need.min_age}", need.min_age - p.age <= NEAR_AGE_YEARS))
    if need.max_contract_months is not None and p.contract_months > need.max_contract_months:
        out.append(Miss("contract", f"Contract ends {p.contract_end:%b %Y}, {p.contract_months} months away",
                        p.contract_months - need.max_contract_months <= NEAR_CONTRACT_MONTHS))
    if need.max_weekly_wage is not None and p.weekly_wage is not None and p.weekly_wage > need.max_weekly_wage:
        over = p.weekly_wage - need.max_weekly_wage
        out.append(Miss("wage", f"Wage €{p.weekly_wage:,}, €{over:,} over your limit",
                        over <= need.max_weekly_wage * NEAR_WAGE_SHARE))
    if need.preferred_foot and p.preferred_foot not in (need.preferred_foot, "BOTH", None):
        out.append(Miss("preferred foot", f"{p.preferred_foot.capitalize()}-footed", False))
    if need.min_height_cm and p.height_cm is not None and p.height_cm < need.min_height_cm:
        out.append(Miss("height", f"{p.height_cm} cm tall, your minimum is {need.min_height_cm} cm",
                        need.min_height_cm - p.height_cm <= NEAR_HEIGHT_CM))
    return out


def filter_pool(ws: Workspace) -> str:
    wanted = set(ROLE_POSITIONS[ws.need.role])
    ws.pool = [p for p in ws.data.players if wanted & set(p.positions)]
    ws.misses = {p.id: limits_missed(p, ws.need) for p in ws.pool}
    left = list(ws.pool)
    funnel = [("Players in the database", len(ws.data.players)), (f"Can play as {ws.need.role}", len(left))]
    for limit in ("age", "contract", "wage", "preferred foot", "height"):
        kept = [p for p in left if limit not in {m.limit for m in ws.misses[p.id]}]
        if len(kept) < len(left):
            funnel.append((f"Within your {limit} limit", len(kept)))
        left = kept
    enough = [p for p in left if p.minutes >= (ws.need.min_minutes or 0)]
    funnel.append((f"At least {ws.need.min_minutes} minutes played", len(enough)))
    ws.shortlist.funnel = funnel
    ws.shortlist.unplayed = sum(p.minutes == 0 for p in left)
    return f"{len(left)} of {len(ws.pool)} players in this role meet every limit"


def _adjusted(p: Player, metric: str) -> float | None:
    """Discounts the stat for league strength."""
    value = p.stats.get(metric)
    return None if value is None else value * (1 - METRICS[metric].league_sensitivity * (1 - p.league_strength))


def role_fit(p: Player, need: Need) -> float:
    wanted = ROLE_POSITIONS[need.role]
    if p.primary_position in wanted:
        return 100.0
    return max((p.positions[x] or UNKNOWN_PROFICIENCY) for x in wanted if x in p.positions)


def combine(stats: float, role: float) -> float:
    return round(COMPONENT_WEIGHTS["stats"] * stats + COMPONENT_WEIGHTS["role"] * role, 1)


def weighted_stats(metrics: list[MetricScore], weights: dict[str, float]) -> float:
    total = sum(weights[m.metric] for m in metrics)
    return sum(weights[m.metric] * m.percentile for m in metrics) / total if total else 50.0


def score_fit(ws: Workspace) -> str:
    """Percentile against peers for every stat, then a weighted average."""
    wanted = ROLE_POSITIONS[ws.need.role]
    peers = [p for p in ws.data.players if p.primary_position in wanted and p.minutes >= PEER_MIN_MINUTES]
    scale = {}
    for metric in ws.plan.metric_weights:
        values = [v for p in peers if (v := _adjusted(p, metric)) is not None]
        tries = fmean(p.attempts.get(metric, 0) / p.minutes for p in peers) * SHRINK_MINUTES
        scale[metric] = (fmean(values), pstdev(values) or 1.0, tries)
    for p in ws.pool:
        metrics = []
        for metric, weight in ws.plan.metric_weights.items():
            value = _adjusted(p, metric)
            if value is None:
                continue  # no attempts, so there is nothing to judge
            mean, sd, tries = scale[metric]
            sample, half = (p.attempts[metric], tries) if metric in p.attempts else (p.minutes, SHRINK_MINUTES)
            own = sample / (sample + half)
            settled = own * value + (1 - own) * mean
            z = (settled - mean) / sd * (1 if METRICS[metric].higher_is_better else -1)
            metrics.append(MetricScore(metric=metric, raw=p.stats[metric], adjusted=round(settled, 2), weight=weight,
                                       percentile=min(99, max(1, round(100 * NormalDist().cdf(z))))))
        stats, role = weighted_stats(metrics, ws.plan.metric_weights), role_fit(p, ws.need)
        ws.scored[p.id] = Candidate(player=p, score=combine(stats, role), stats_score=round(stats, 1),
                                    role_score=round(role, 1), metrics=metrics)
    return f"{len(ws.scored)} players scored against {len(peers)} peers"


def flag_risks(ws: Workspace) -> str:
    wanted = ROLE_POSITIONS[ws.need.role]
    for c in ws.scored.values():
        p, flags = c.player, []
        if p.minutes < (ws.need.min_minutes or 0):
            flags.append(f"Limited data: {p.minutes} minutes")
        if p.league_strength < WEAK_LEAGUE_BELOW:
            flags.append(f"Weaker league: {p.league}, stats discounted")
        if p.primary_position not in wanted:
            flags.append(f"Main position is {p.primary_position}")
        elif len(p.positions) > 1:
            flags.append("Also plays " + ", ".join(x for x in p.positions if x != p.primary_position))
        if p.contract_months <= CONTRACT_SOON_MONTHS:
            flags.append(f"Contract ends {p.contract_end:%b %Y}")
        if p.injury_status == "ONGOING":
            flags.append("Currently injured")
        elif p.injury_status == "UNKNOWN":
            flags.append("Injury with no recovery date")
        if p.injury_days >= LONG_INJURY_DAYS:
            flags.append(f"Long injury history: {p.injury_days} days out in two years")
        if p.weekly_wage is None:
            flags.append("Wage not recorded")
        if ws.need.preferred_foot and p.preferred_foot is None:
            flags.append("Preferred foot not recorded")
        if ws.need.min_height_cm and p.height_cm is None:
            flags.append("Height not recorded")
        if p.id in ws.past_decisions:
            flags.append(f"You marked this player {ws.past_decisions[p.id]}")
        c.flags = flags
    return f"{sum(bool(c.flags) for c in ws.scored.values())} players have at least one flag"


def build_shortlist(ws: Workspace) -> str:
    eligible = [c for c in ws.scored.values() if not ws.misses[c.player.id] and c.player.minutes > 0]
    eligible.sort(key=lambda c: (-c.score, c.player.contract_months, c.player.id))
    enough = [c for c in eligible if c.player.minutes >= (ws.need.min_minutes or 0)]
    ranked = enough[:ws.size]
    for i, c in enumerate(ranked):
        c.rank = i + 1
        c.level_with_previous = i > 0 and ranked[i - 1].score - c.score < LEVEL_SCORE_GAP
    ws.shortlist.ranked = ranked
    ws.shortlist.limited_data = [c for c in eligible if c not in enough][:LIMITED_DATA_SIZE]
    return f"{len(ranked)} ranked, {len(ws.shortlist.limited_data)} listed as limited data"


def find_near_misses(ws: Workspace) -> str:
    """Players just outside exactly one limit. Shown apart: only the scout relaxes a limit."""
    near = [c for c in ws.scored.values()
            if [m.close for m in ws.misses[c.player.id]] == [True] and c.player.minutes >= (ws.need.min_minutes or 0)]
    near.sort(key=lambda c: -c.score)
    for c in near[:NEAR_MISS_SIZE]:
        c.blocked_by = ws.misses[c.player.id][0].detail
    ws.shortlist.near_misses = near[:NEAR_MISS_SIZE]
    return f"{len(near)} players are just outside one limit"


TOOLS: dict[str, Callable[[Workspace], str]] = {
    "filter_pool": filter_pool,
    "score_fit": score_fit,
    "flag_risks": flag_risks,
    "build_shortlist": build_shortlist,
    "find_near_misses": find_near_misses,
}
