"""Stage 1, Context: what does the scout need, and what is still unclear?"""

from __future__ import annotations

from ..config import DEFAULT_MIN_MINUTES, MAX_QUESTION_ROUNDS, MAX_QUESTIONS_PER_ROUND, SKIPPED
from ..data import Dataset
from ..models import METRICS, AgentState, Answer, Clarification, Need, Question, Understanding

# Asked in this order, because earlier answers change the list the most.
STANDARD_QUESTIONS = {
    "role": Question(field="role", text="Which position do you need?",
                     why="Players are only compared with others in the same role.",
                     options=["Goalkeeper", "Centre-back", "Full-back", "Midfielder", "Winger", "Striker"]),
    "style": Question(field="style", text="How should this player play?",
                      why="This decides which stats count most.",
                      options=["Wins the ball back", "Passes forward and creates chances",
                               "Keeps possession", "No preference"]),
    "max_weekly_wage": Question(field="max_weekly_wage", text="What is the most you can pay per week?",
                                why="Players above this are left out.",
                                options=["€5,000", "€10,000", "€20,000", "No limit"]),
    "max_age": Question(field="max_age", text="Is there an age limit?",
                        why="Players above this are left out.",
                        options=["Under 21", "Under 24", "Under 28", "No limit"]),
    "max_contract_months": Question(field="max_contract_months", text="How soon should their contract end?",
                                    why="A shorter contract usually makes a move easier.",
                                    options=["Within 12 months", "Within 24 months", "No limit"]),
    "min_minutes": Question(field="min_minutes", text="How many minutes this season before you trust the stats?",
                            why="Players below this go on a separate list. They are not marked down.",
                            options=["270 minutes (3 matches)", "540 minutes (6 matches)", "900 minutes (10 matches)"]),
}
KEEPER_STYLES = ["Shot-stopper", "Good with the ball at their feet", "Strong in duels", "No preference"]
OPTIONAL = {"min_minutes"}  # only asked when there is room in the first round

# How a value changed in the form is written into the conversation.
EDITS = {"role": "{}", "style": "{}", "min_age": "{}", "max_age": "{} or younger", "max_weekly_wage": "€{:,} a week",
         "max_contract_months": "{} months", "min_minutes": "{} minutes", "preferred_foot": "{}-footed"}

ASSUMED = {
    "style": "No style given, so I used the club's usual weights for the position.",
    "max_weekly_wage": "No wage limit given, so wage was not used to filter.",
    "max_age": "No age limit given, so age was not used to filter.",
    "max_contract_months": "No contract limit given, so contract length was not used to filter.",
}
MINUTES_ASSUMED = f"Players under {DEFAULT_MIN_MINUTES} minutes are listed separately as limited data."


def build_context(state: AgentState, data: Dataset, new: list[Answer] | None = None) -> dict:
    """What the model is told. It describes the data, and contains no player."""
    so_far = {"brief_so_far": state.need.model_dump(), "latest_messages": [a.model_dump() for a in new]} if new else {}
    return {
        **so_far,
        "request": state.request,
        "data_available": {
            "stats": [m.label for m in METRICS.values()],
            "other_fields": ["age", "positions", "weekly wage (EUR)", "contract end", "minutes played",
                             "injury history", "preferred foot", "height", "league strength"],
            "leagues_strongest_first": list(data.leagues),
            "season_to_date": f"to {data.as_of:%d %B %Y}, at most {max(p.minutes for p in data.players)} minutes played",
        },
    }


def next_questions(state: AgentState, understood: Understanding) -> list[Question]:
    """Gaps the code knows about, plus ambiguities the engine spotted. Never repeats a field."""
    if state.rounds >= MAX_QUESTION_ROUNDS:
        return []
    asked = {a.field for a in state.answers}
    settled = set(state.open_fields)
    raised: dict[str, Clarification] = {c.field: c for c in understood.clarifications if len(c.options) >= 2}
    questions, extra = [], []
    for name, standard in STANDARD_QUESTIONS.items():
        if name in asked or name in settled:
            continue
        missing = getattr(state.need, name) is None
        if name in raised:
            c = raised[name]
            questions.append(Question(field=name, text=c.question, why=c.why, options=c.options[:4]))
        elif missing and name in OPTIONAL:
            if state.rounds == 0:
                extra.append(standard)
        elif missing:
            if name == "style" and state.need.role == "goalkeeper":
                standard = standard.model_copy(update={"options": KEEPER_STYLES})
            questions.append(standard)
    if not questions:
        return []  # nothing important is open, so don't hold the scout up
    return (questions + extra)[:MAX_QUESTIONS_PER_ROUND]


def merge(state: AgentState, got: Understanding, new: list[Answer]) -> tuple[Need, list[str]]:
    """Takes only what the new messages changed, and keeps the rest of the brief exactly as it was.

    The model rereads the whole conversation each time and can read the same words differently,
    so without this an unrelated message could quietly move a limit.
    """
    skipped = {a.field for a in new if a.answer == SKIPPED}
    changed = (set(got.changed) | {a.field for a in new if a.field in Need.model_fields}) - skipped
    need = state.need.model_copy(update={f: getattr(got.need, f) for f in changed})
    if MINUTES_ASSUMED in state.assumptions and "min_minutes" not in changed:
        need.min_minutes = None  # it was our default, so it is stated as an assumption again
    open_fields = [f for f in state.open_fields if f not in changed] + [f for f in got.open_fields if f in changed]
    return need, open_fields


def settle_defaults(state: AgentState) -> None:
    """Fills what is still open and says so, so no assumption is hidden."""
    state.assumptions = [text for name, text in ASSUMED.items()
                         if getattr(state.need, name) is None and name not in state.open_fields]
    if state.need.min_minutes is None:
        state.need.min_minutes = DEFAULT_MIN_MINUTES
        state.assumptions.append(MINUTES_ASSUMED)
