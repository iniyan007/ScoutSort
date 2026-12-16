"""Shared types. Anything that crosses a stage boundary is defined here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

# ---------------------------------------------------------------- vocabulary

RoleName = Literal[
    "goalkeeper", "centre-back", "full-back", "defensive midfielder", "central midfielder",
    "attacking midfielder", "midfielder", "winger", "striker",
]

ROLE_POSITIONS: dict[str, list[str]] = {
    "goalkeeper": ["GK"],
    "centre-back": ["CB"],
    "full-back": ["LB", "RB", "LWB", "RWB"],
    "defensive midfielder": ["DM"],
    "central midfielder": ["CM"],
    "attacking midfielder": ["AM"],
    "midfielder": ["DM", "CM", "AM"],
    "winger": ["LW", "RW", "LM", "RM"],
    "striker": ["ST", "CF"],
}

# Which row group of `performance_thresholds` applies to a role.
ROLE_GROUP: dict[str, str] = {
    "goalkeeper": "Goalkeeper",
    "centre-back": "Defender",
    "full-back": "Defender",
    "defensive midfielder": "Midfielder",
    "central midfielder": "Midfielder",
    "attacking midfielder": "Midfielder",
    "midfielder": "Midfielder",
    "winger": "Forward",
    "striker": "Forward",
}


@dataclass(frozen=True)
class Metric:
    label: str
    unit: str  # "per 90", "%" or "km per 90"
    category: str  # a performance category from `performance_thresholds`
    applies_to: Literal["All", "Outfield", "Goalkeeper"]
    league_sensitivity: float
    higher_is_better: bool = True
    kpi_code: str | None = None  # None: not in the team's KPI sheet, added from the brief


PASSING, ATTACKING, DEFENDING = "Passing and creativity", "Attacking", "Defending"
PHYSICAL, DISCIPLINE, KEEPING = "Physical performance", "Discipline", "Goalkeeping"

METRICS: dict[str, Metric] = {
    "goals": Metric("goals", "per 90", ATTACKING, "Outfield", 0.5, kpi_code="GOALS"),
    "shot_accuracy": Metric("shot accuracy", "%", ATTACKING, "Outfield", 0.1, kpi_code="SHOT_ACC"),
    "goal_conversion": Metric("goal conversion", "%", ATTACKING, "Outfield", 0.1, kpi_code="GOAL_CONV"),
    "dribble_success": Metric("dribble success", "%", ATTACKING, "Outfield", 0.1, kpi_code="DRIBBLE_SR"),
    "assists": Metric("assists", "per 90", PASSING, "Outfield", 0.5, kpi_code="ASSISTS"),
    "key_passes": Metric("key passes", "per 90", PASSING, "Outfield", 0.5, kpi_code="KEY_PASSES"),
    "pass_accuracy": Metric("pass accuracy", "%", PASSING, "All", 0.1, kpi_code="PASS_ACC"),
    "passes_completed": Metric("passes completed", "per 90", PASSING, "All", 0.2),
    "progressive_carries": Metric("progressive carries", "per 90", PASSING, "Outfield", 0.5),
    "tackles_won": Metric("tackles won", "per 90", DEFENDING, "Outfield", 0.5),
    "tackle_success": Metric("tackle success", "%", DEFENDING, "Outfield", 0.1, kpi_code="TACKLE_SR"),
    "interceptions": Metric("interceptions", "per 90", DEFENDING, "All", 0.5, kpi_code="INTERCEPT"),
    "duel_success": Metric("duel success", "%", PHYSICAL, "All", 0.1, kpi_code="DUEL_SR"),
    "distance": Metric("distance covered", "km per 90", PHYSICAL, "All", 0.0, kpi_code="DISTANCE"),
    "save_percentage": Metric("save percentage", "%", KEEPING, "Goalkeeper", 0.1, kpi_code="SAVE_PCT"),
    "yellow_cards": Metric("yellow cards", "per 90", DISCIPLINE, "All", 0.0, False, "YELLOW_P90"),
    "red_cards": Metric("red cards", "per 90", DISCIPLINE, "All", 0.0, False, "RED_P90"),
    "fouls": Metric("fouls committed", "per 90", DISCIPLINE, "All", 0.0, False, "FOULS_P90"),
}

MetricName = Literal[
    "goals", "shot_accuracy", "goal_conversion", "dribble_success", "assists", "key_passes",
    "pass_accuracy", "passes_completed", "progressive_carries", "tackles_won", "tackle_success",
    "interceptions", "duel_success", "distance", "save_percentage", "yellow_cards", "red_cards", "fouls",
]


def metrics_for(role: str) -> list[str]:
    group = "Goalkeeper" if role == "goalkeeper" else "Outfield"
    return [k for k, m in METRICS.items() if m.applies_to in (group, "All")]


# --------------------------------------------------------------- player pool


class Player(BaseModel):
    """One player. Has no demographic field, and must never gain one."""

    id: str
    name: str
    age: int
    positions: dict[str, float | None]  # position code -> proficiency
    primary_position: str
    league: str
    league_strength: float  # relative to the strongest league, 0 to 1
    team: str
    team_style: str | None
    preferred_foot: str | None
    height_cm: int | None
    contract_end: date
    contract_months: int
    weekly_wage: int | None  # EUR
    minutes: int
    matches: int
    injury_days: int  # over the last 24 months
    injury_status: str  # "", "ONGOING" or "UNKNOWN"
    stats: dict[str, float | None]
    attempts: dict[str, int]  # sample behind each percentage, such as shots for shot accuracy


# ------------------------------------------------------------------ the need


class Need(BaseModel):
    """What the scout wants. None means "not stated", see `open_fields`."""

    role: RoleName | None = None
    style: str | None = Field(None, description="Playing style wanted, in the scout's own words")
    min_age: int | None = None
    max_age: int | None = Field(None, description="Inclusive. 'under 24' means 23")
    max_weekly_wage: int | None = Field(None, description="EUR per week")
    max_contract_months: int | None = Field(None, description="Contract must end within this many months")
    min_minutes: int | None = Field(None, description="Minutes played needed for a full ranking")
    preferred_foot: Literal["LEFT", "RIGHT"] | None = None
    min_height_cm: int | None = None


NeedField = Literal[
    "role", "style", "max_age", "max_weekly_wage", "max_contract_months", "min_minutes"
]


BriefField = Literal[
    "role", "style", "min_age", "max_age", "max_weekly_wage", "max_contract_months", "min_minutes", "preferred_foot",
    "min_height_cm"
]


class Clarification(BaseModel):
    """A question the engine wants to ask about something said ambiguously."""

    field: NeedField
    question: str
    why: str
    options: list[str]


class Understanding(BaseModel):
    """Structured reading of the conversation so far (output of the LLM)."""

    in_scope: bool
    scope_note: str = Field(description="One sentence if out of scope, otherwise empty")
    need: Need
    changed: list[BriefField] = Field(
        description="Fields of need that latest_messages set, change or lift. Empty if there are no latest_messages, "
                    "or they say nothing about the search"
    )
    open_fields: list[NeedField] = Field(
        description="Fields the scout explicitly said do not matter or have no limit"
    )
    other_roles: list[RoleName] = Field(
        description="Further roles mentioned that need their own search"
    )
    cannot_check: list[str] = Field(
        description="Requirements the data has no field for, e.g. 'leadership'"
    )
    clarifications: list[Clarification]


class Question(BaseModel):
    field: str
    text: str
    why: str
    options: list[str]


class Answer(BaseModel):
    field: str
    question: str
    answer: str


# ------------------------------------------------------------------ the plan


class MetricPriority(BaseModel):
    metric: MetricName
    importance: Literal[1, 2, 3] = Field(description="3 = essential, 1 = nice to have")
    because: str = Field(description="Short link back to what the scout asked for")


class PlanDraft(BaseModel):
    priorities: list[MetricPriority]
    approach: str = Field(description="One sentence telling the scout how players will be judged")


class PlanStep(BaseModel):
    tool: str
    purpose: str


class Plan(BaseModel):
    metric_weights: dict[str, float]
    because: dict[str, str]
    approach: str
    steps: list[PlanStep]


# --------------------------------------------------------------- the results


class MetricScore(BaseModel):
    metric: str
    raw: float
    adjusted: float  # after the league discount and the small-sample pull
    weight: float
    percentile: int  # against everyone in the pool at this role


class Candidate(BaseModel):
    player: Player
    score: float
    rank: int | None = None
    level_with_previous: bool = False
    stats_score: float
    role_score: float
    metrics: list[MetricScore]
    flags: list[str] = []
    reason: str = ""
    blocked_by: str = ""  # near misses only


class Reason(BaseModel):
    ref: str = Field(description="The candidate ref, e.g. C3")
    reason: str = Field(description="One sentence, at most 30 words")


class ReasonSet(BaseModel):
    reasons: list[Reason]


Lean = Literal["A", "B", "level", "too_early"]


class CategoryScore(BaseModel):
    category: str
    share: int  # percent of the stats score
    a: float | None  # 0 to 100, None when the player has nothing to judge here
    b: float | None
    stronger: Literal["A", "B", "even", "unknown"]


class HeadToHead(BaseModel):
    """Two players scored against each other. Worked out in code, never by a model."""

    leans_to: Lean
    categories: list[CategoryScore]


class ComparisonNote(BaseModel):
    """What the compare-players skill writes. The players are only known as Player A and Player B."""

    leans_to: Lean = Field(description="Copied from head_to_head")
    verdict: str
    case_for_a: str
    case_for_b: str
    suggestion: str
    check_first: str


class Comparison(BaseModel):
    a: str  # player ids
    b: str
    note: ComparisonNote
    plain: bool = False  # written by the built-in template


class Check(BaseModel):
    name: str
    passed: bool
    detail: str


class Shortlist(BaseModel):
    ranked: list[Candidate]
    limited_data: list[Candidate]
    near_misses: list[Candidate]
    funnel: list[tuple[str, int]]
    unplayed: int = 0  # fit the need but have no minutes this season
    checks: list[Check] = []


# --------------------------------------------------------------- agent state


class Phase(StrEnum):
    NEEDS_ANSWERS = "needs_answers"
    READY = "ready"
    DONE = "done"
    DECLINED = "declined"


class TraceEvent(BaseModel):
    stage: Literal["Context", "Planning", "Orchestration", "Execution", "Evaluation", "Guardrail"]
    message: str
    ms: int | None = None


class AgentState(BaseModel):
    """Everything about one search. Serialisable, so a run can be saved and replayed."""

    request: str
    as_typed: str = ""  # the scout's own words, before the guardrails, for showing back to them
    phase: Phase = Phase.READY
    shortlist_size: int
    need: Need = Need()
    open_fields: list[str] = []
    other_roles: list[str] = []
    answers: list[Answer] = []
    questions: list[Question] = []
    rounds: int = 0
    notices: list[str] = []  # guardrail messages shown to the scout
    assumptions: list[str] = []
    message: str = ""
    plan: Plan | None = None
    shortlist: Shortlist | None = None
    comparisons: list[Comparison] = []
    trace: list[TraceEvent] = []

    def log(self, stage: str, message: str, ms: int | None = None) -> None:
        self.trace.append(TraceEvent(stage=stage, message=message, ms=ms))

    def notice(self, text: str) -> None:
        if text not in self.notices:
            self.notices.append(text)
            self.log("Guardrail", text)


class Decision(StrEnum):
    SELECTED = "Selected"
    WATCH = "Watchlist"
    REJECTED = "Not selected"

