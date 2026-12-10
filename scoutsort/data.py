"""Loads the team's synthetic workbook into Player records.

`player_demographics` is restricted to fairness testing. `read_sheet` refuses to
open it, so no agent stage can see it even by mistake.
"""

from __future__ import annotations

import os
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import openpyxl

from .config import DATA_FILE
from .models import Player

RESTRICTED_SHEETS = {"player_demographics"}


class RestrictedDataError(PermissionError):
    pass


@dataclass(frozen=True)
class Dataset:
    players: tuple[Player, ...]
    leagues: dict[str, float]  # name -> relative strength, strongest first
    category_weights: dict[str, dict[str, float]]  # position type -> category -> percent
    as_of: date


def read_sheet(workbook, name: str, *, fairness_audit: bool = False) -> list[dict]:
    if name in RESTRICTED_SHEETS and not fairness_audit:
        raise RestrictedDataError(f"{name} may only be read by the fairness audit")
    rows = workbook[name].iter_rows(values_only=True)
    header = next(rows)
    width = header.index(None) if None in header else len(header)  # ignore side notes
    return [dict(zip(header[:width], r)) for r in rows if r[0] is not None]


def _ratio(total: dict, top: str, bottom: str) -> float | None:
    return round(100 * total[top] / total[bottom], 2) if total[bottom] else None


# The count each percentage is a share of.
DENOMINATORS = {
    "shot_accuracy": "total_shots", "goal_conversion": "total_shots", "dribble_success": "dribbles_attempted",
    "pass_accuracy": "passes_attempted", "tackle_success": "tackles_attempted", "duel_success": "duels_total",
    "save_percentage": "shots_on_target_faced",
}


def _stats(match: dict, season: dict, cards: dict, minutes: int) -> dict[str, float | None]:
    """Follows the formulas in `kpi_definitions`: ratios use summed counts."""
    if not minutes:
        return {}

    def p90(value: float | None) -> float:
        return round((value or 0) * 90 / minutes, 2)

    return {
        "goals": p90(match["goals"]),
        "shot_accuracy": _ratio(match, "shots_on_target", "total_shots"),
        "goal_conversion": _ratio(match, "goals", "total_shots"),
        "dribble_success": _ratio(match, "dribbles_completed", "dribbles_attempted"),
        "assists": p90(match["assists"]),
        "key_passes": p90(match["key_passes"]),
        "pass_accuracy": _ratio(match, "passes_completed", "passes_attempted"),
        "passes_completed": p90(match["passes_completed"]),
        "progressive_carries": p90(season.get("progressive_carries")),
        "tackles_won": p90(match["tackles_won"]),
        "tackle_success": _ratio(match, "tackles_won", "tackles_attempted"),
        "interceptions": p90(match["interceptions"]),
        "duel_success": _ratio(match, "duels_won", "duels_total"),
        "distance": p90(match["distance_covered_km"]),
        "save_percentage": _ratio(match, "saves", "shots_on_target_faced"),
        "yellow_cards": p90(cards["yellow_cards"]),
        "red_cards": p90((cards["red_cards"] or 0) + (cards["second_yellow_red_cards"] or 0)),
        "fouls": p90(cards["fouls_committed"]),
    }


def _age(born: date, on: date) -> int:
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


def _months_until(end: date, start: date) -> int:
    """Whole months, rounded up, so 30 June is 7 months from 7 December."""
    months = (end.year - start.year) * 12 + end.month - start.month
    return max(0, months + (end.day > start.day))


@lru_cache(maxsize=1)
def load_dataset(path: Path | None = None) -> Dataset:
    wb = openpyxl.load_workbook(path or os.environ.get("SCOUTSORT_DATA") or DATA_FILE,
                                read_only=True, data_only=True)
    leagues = {r["id"]: r for r in read_sheet(wb, "leagues")}
    top = max(float(r["league_strength"]) for r in leagues.values())
    teams = {r["id"]: r for r in read_sheet(wb, "teams")}
    contracts = {r["player_id"]: r for r in read_sheet(wb, "player_contracts")}
    cards = {r["player_id"]: r for r in read_sheet(wb, "player_disciplinary_stats")}
    seasons = {r["player_id"]: r
               for sheet in ("player_performance", "goalkeeper_performance") for r in read_sheet(wb, sheet)}
    as_of = max(r["period_end_date"] for r in seasons.values()).date()

    matches: dict[str, dict] = defaultdict(lambda: defaultdict(float))
    for row in read_sheet(wb, "player_match_stats"):
        for key, value in row.items():
            if isinstance(value, (int, float)):
                matches[row["player_id"]][key] += value

    positions: dict[str, dict[str, float | None]] = defaultdict(dict)
    for row in read_sheet(wb, "player_positions"):
        positions[row["player_id"]][row["position_code"]] = row["position_proficiency"]

    injury_days: dict[str, int] = defaultdict(int)
    injury_status: dict[str, str] = {}
    for row in read_sheet(wb, "player_injuries"):
        if row["injury_date"].date() >= as_of - timedelta(days=730):
            injury_days[row["player_id"]] += row["days_unavailable"] or 0
        if row["injury_status"] != "RECOVERED" and injury_status.get(row["player_id"]) != "ONGOING":
            injury_status[row["player_id"]] = row["injury_status"]

    players = []
    for row in read_sheet(wb, "players"):
        pid = row["id"]
        season, contract = seasons[pid], contracts[pid]
        end = contract["contract_end_date"].date()
        wage = contract["estimated_weekly_wage"]
        players.append(Player(
            id=pid, name=row["player_name"], age=_age(row["date_of_birth"].date(), as_of),
            positions=positions[pid], primary_position=row["primary_position"],
            league=leagues[row["league_id"]]["league_name"],
            league_strength=round(float(leagues[row["league_id"]]["league_strength"]) / top, 3),
            team=teams[row["team_id"]]["team_name"], team_style=teams[row["team_id"]]["team_style"],
            preferred_foot=row["preferred_foot"], height_cm=row["height_cm"],
            contract_end=end, contract_months=_months_until(end, as_of),
            weekly_wage=None if wage is None else round(wage),
            minutes=season["minutes_played"], matches=season["matches_played"],
            injury_days=injury_days[pid], injury_status=injury_status.get(pid, ""),
            stats=_stats(matches[pid], season, cards[pid], season["minutes_played"]),
            attempts={m: round(matches[pid][d]) for m, d in DENOMINATORS.items()}))

    weights: dict[str, dict[str, float]] = defaultdict(dict)
    for row in read_sheet(wb, "performance_thresholds"):
        weights[row["position_type"]][row["performance_category"]] = float(row["weight_percentage"])

    ordered = sorted(leagues.values(), key=lambda r: -r["league_strength"])
    return Dataset(tuple(players), {r["league_name"]: round(float(r["league_strength"]) / top, 3) for r in ordered},
                   dict(weights), as_of)
