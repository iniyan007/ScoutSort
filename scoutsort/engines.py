"""Language work: understanding, planning and explaining.

ClaudeEngine is the real one and calls Claude directly or through a gateway.
RuleEngine is a small deterministic stand-in. It takes over if Claude can't be
reached, and lets the tests run without a key. Neither engine scores or ranks.
"""

from __future__ import annotations

import json
import os
import re
from typing import Protocol, TypeVar, get_args

import anthropic
from pydantic import BaseModel, Field, ValidationError

from .config import DEFAULT_MODEL, SKIPPED
from .models import (
    METRICS,
    Answer,
    Clarification,
    ComparisonNote,
    MetricPriority,
    Need,
    NeedField,
    PlanDraft,
    Reason,
    ReasonSet,
    Understanding,
)
from .skills import load_skill

T = TypeVar("T", bound=BaseModel)


class EngineError(RuntimeError):
    """The engine could not produce a usable answer."""


class Engine(Protocol):
    name: str

    def understand(self, context: dict, answers: list[Answer]) -> Understanding: ...
    def plan(self, need: Need, metrics: dict[str, str]) -> PlanDraft: ...
    def explain(self, need: Need, facts: list[dict], feedback: dict[str, str]) -> ReasonSet: ...
    def compare(self, need: Need, facts: dict, feedback: dict[str, str]) -> ComparisonNote: ...


# -------------------------------------------------------------------- Claude

UNDERSTAND = """You help a football club scout turn a rough need into a precise search brief.
Read the request, any answers the scout has given, and the description of the available data.

Record only what the scout has said. Leave a field null when they have not settled it, even if a
typical value seems obvious: the scout will be asked, and a guess would hide a decision from them.
- Put the upper age limit in age_limit_number exactly as said, and say whether it excludes that number.
  If it was changed later, use the latest one.
- "Contract ending within a year" means max_contract_months 12.
- "Young" or "within budget" without a number is not settled, so leave the field null.
- Wages are EUR per week. Convert yearly or monthly wages, and "k".
- `style` keeps the scout's own words about how the player should play.
- If the scout says a field does not matter or has no limit, leave it null and list it in open_fields.
- When `latest_messages` is there, `brief_so_far` is what was settled before them. List in `changed` only the
  fields those messages are about. Nonsense, small talk or anything unrelated to the search changes nothing.
- Later messages override earlier ones. A skipped question changes nothing: keep what was said before it,
  and leave the field null, not open, if nothing was.
- When several roles are asked for, put the first one in need.role and the others in other_roles.
- List requirements the data cannot answer in cannot_check, such as leadership or speed.
- Never record nationality, ethnicity, race or religion anywhere.

Use `clarifications` for up to three points where different readings would lead to different
players: vague numbers, a broad role such as "midfielder", a style that pulls two ways. Do not ask
about something the scout has already settled, and ask only about need.role: every other role gets its
own search later. Ask in football terms, never which stat to use, because that is worked out for them.
Each question must be about the field it is filed under. A budget applies to need.role. Write "the player",
not he or she. Give each two to four short options that answer the
question directly, and one sentence in `why` on what the answer changes.

Set in_scope to false only when the message is not about finding players for a club."""

PLAN = """You decide how to judge players for a football scout's need. House weights for the position
are already applied, so choose only the stats that the scout's words make more important than usual.

Pick three to six stats from the list you are given. Use importance 3 for the stats that define the
request, 2 for clear support and 1 for minor support. In `because`, tie each one to the scout's words.
Where the data has no direct measure of something they asked for, use the closest stat and say that it
is a stand-in. For example there is no forward-pass count, so key passes and progressive carries stand in.
`approach` is one plain sentence, addressed to the scout."""

EXPLAIN = """You write one-line reasons for a football scout's shortlist. For each candidate, write one
sentence of at most 30 words saying why they fit this need, and include the main drawback when there is one.

Use only the facts given for that candidate. Copy numbers exactly as they appear and do not work out new
ones. `value` is the stat itself and `percentile` is how it ranks against peers: write "43rd percentile",
never "43%", for a percentile. A percentile under 50 is below average, so do not call it a strength. Lead with what separates this player from the others instead of repeating the same opening.
Judge each player only against their peers, using the percentages given. Do not compare them with other
candidates ("cheapest on the list") or with the scout's limits ("just above the minimum"): you cannot see
enough to get that right. A "Limited data" warning means too few minutes to rank, so say the sample is small.
Describe fit and leave the decision to the scout. Do not mention the ref, a name, or where anyone is from.
Write about "the player" or omit the subject, without he or she. Return one reason per ref."""


class ReadByModel(Understanding):
    """Adds the age limit as it was said. Models often read "under 23" as 23, so code does the subtraction."""

    age_limit_number: int | None = Field(description="The upper age limit exactly as said: 23 for 'under 23'")
    age_limit_excludes_number: bool = Field(
        description="True for 'under 23', 'below 23' or 'U23'. False for '23 or younger', 'up to 23' or 'max 23'")


def excludes_limit(number: int, messages: list[str]) -> bool | None:
    """Whether the age limit leaves its own number out, going by the last message that gives the number.

    None means it isn't said in plain words, so the model's reading is used.
    """
    end = rf"{number}\b(?![,.]\d|\s*(?:months?|weeks?|matches|minutes|goals?|%))"
    or_younger = rf"\b{number} (?:or|and) (?:younger|under|below)\b"
    for text in reversed(messages):
        if re.search(rf"{or_younger}|\b(?:up to|max(?:imum)?(?: age)?(?: of)?|at most) {end}", text, re.I):
            return False
        if re.search(rf"\b(?:under|below|younger than|less than)(?: the age of)? {end}|\bu-?{end}", text, re.I):
            return True
        if re.search(rf"\b{end}", text):
            return None
    return None


class ClaudeEngine:
    def __init__(self, client: anthropic.Anthropic | None = None, model: str | None = None):
        self.model = model or os.environ.get("SCOUTSORT_MODEL") or DEFAULT_MODEL
        self.client = client or anthropic.Anthropic(
            base_url=os.environ.get("ANTHROPIC_BASE_URL") or None, timeout=90.0)
        self.name = f"Claude ({self.model})"
        # Some gateways and older models reject or drop structured outputs. After the
        # first sign of that, the schema goes in the prompt instead.
        self._schema_in_prompt = False

    def _ask(self, system: str, payload: dict, schema: type[T]) -> T:
        content = json.dumps(payload, ensure_ascii=False, default=str)
        try:
            if not self._schema_in_prompt:
                try:
                    response = self.client.messages.parse(
                        model=self.model, max_tokens=16000, system=system, output_format=schema,
                        output_config={"effort": "low"}, messages=[{"role": "user", "content": content}])
                    self._check_stop(response)
                    if response.parsed_output is not None:
                        return response.parsed_output
                except (anthropic.BadRequestError, ValidationError):
                    pass
                self._schema_in_prompt = True
            response = self.client.messages.create(
                model=self.model, max_tokens=16000,
                system=f"{system}\n\nReply with one JSON object and nothing else. It must match this JSON schema:\n"
                       f"{json.dumps(schema.model_json_schema())}",
                messages=[{"role": "user", "content": content}])
            self._check_stop(response)
            text = "".join(b.text for b in response.content if b.type == "text")
            return schema.model_validate_json(text[text.find("{"): text.rfind("}") + 1])
        except ValidationError as e:
            raise EngineError("the reply did not match the expected format") from e
        except anthropic.AuthenticationError as e:
            raise EngineError("the API key was rejected") from e
        except anthropic.NotFoundError as e:
            raise EngineError(f"the model “{self.model}” was not found at this address") from e
        except anthropic.RateLimitError as e:
            raise EngineError("the rate limit was reached") from e
        except anthropic.APIStatusError as e:
            raise EngineError(f"the API returned error {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise EngineError("the API could not be reached") from e

    @staticmethod
    def _check_stop(response) -> None:
        if response.stop_reason == "refusal":
            raise EngineError("the model declined the request")
        if response.stop_reason == "max_tokens":
            raise EngineError("the reply was cut off")

    def understand(self, context: dict, answers: list[Answer]) -> Understanding:
        got = self._ask(UNDERSTAND, {**context, "answers_so_far": [a.model_dump() for a in answers]}, ReadByModel)
        got.need.max_age = limit = got.age_limit_number
        if limit is not None:
            said = excludes_limit(limit, [context["request"], *(a.answer for a in answers)])
            got.need.max_age -= got.age_limit_excludes_number if said is None else said
        return got

    def plan(self, need: Need, metrics: dict[str, str]) -> PlanDraft:
        return self._ask(PLAN, {"need": need.model_dump(), "available_stats": metrics}, PlanDraft)

    def explain(self, need: Need, facts: list[dict], feedback: dict[str, str]) -> ReasonSet:
        payload: dict = {"need": need.model_dump(), "candidates": facts}
        if feedback:
            payload["fix_these_problems_from_your_last_attempt"] = feedback
        return self._ask(EXPLAIN, payload, ReasonSet)

    def compare(self, need: Need, facts: dict, feedback: dict[str, str]) -> ComparisonNote:
        payload: dict = {"need": need.model_dump(), **facts}
        if feedback:
            payload["fix_these_problems_from_your_last_attempt"] = feedback
        return self._ask(load_skill("compare-players"), payload, ComparisonNote)


# --------------------------------------------------------------------- rules

_ROLE_WORDS = [  # most specific first
    ("goalkeeper", r"goal-?keepers?|keepers?|\bgk\b"),
    ("centre-back", r"cent(?:re|er)[- ]?(?:back|half)s?|\bcb\b"),
    ("full-back", r"(?:full|wing|left|right)[- ]?backs?"),
    ("defensive midfielder", r"defensive mid\w*|holding mid\w*|\bdm\b|number 6"),
    ("attacking midfielder", r"attacking mid\w*|playmaker|\bam\b|number 10"),
    ("central midfielder", r"central mid\w*|box[- ]to[- ]box|\bcm\b|number 8"),
    ("winger", r"wingers?|wide (?:player|forward)s?"),
    ("striker", r"strikers?|cent(?:re|er)[- ]?forwards?|number 9"),
    ("midfielder", r"midfielders?"),
]
_STYLE_WORDS: list[tuple[str, dict[str, int]]] = [
    (r"win\w* (?:the |it |back )?(?:ball|possession)|ball[- ]winn\w*|tackl\w*|press\w*|aggressive",
     {"tackles_won": 3, "interceptions": 2, "tackle_success": 1}),
    (r"(?:pass\w*|play\w*) (?:it |the ball )?forward|progressive|through balls?|line[- ]breaking",
     {"key_passes": 3, "progressive_carries": 2, "pass_accuracy": 1}),
    (r"creat\w*|chances?|assists?|final ball", {"key_passes": 3, "assists": 2}),
    (r"possession|keeps? the ball|tidy|short pass\w*|distribut\w*|(?:with|at) (?:his|her|their) feet|on the ball|build",
     {"pass_accuracy": 3, "passes_completed": 2}),
    (r"carr(?:y|ies|ying)|runs? with the ball|driv(?:e|es|ing)", {"progressive_carries": 3}),
    (r"dribbl\w*|one[- ]on[- ]one|beat\w* (?:a )?(?:man|player|defender)s?", {"dribble_success": 3, "progressive_carries": 2}),
    (r"goals?\b(?!-?keeper)|scor\w*|finish\w*", {"goals": 3, "goal_conversion": 2, "shot_accuracy": 1}),
    (r"duels?|strong|physical\w*|aerial", {"duel_success": 3}),
    (r"energy|engine|stamina|work[- ]?rate|distance", {"distance": 3}),
    (r"disciplin\w*|clean|cards?", {"fouls": 3, "yellow_cards": 2}),
    (r"shot[- ]?stopp\w*|saves?|reflex\w*", {"save_percentage": 3}),
    (r"reads? the game|intercept\w*|position(?:ing|ally)", {"interceptions": 3}),
]
_CANNOT_CHECK = r"leader\w*|captain\w*|character|mentality|personality|pace|speed|quick|fast|video|language|agent"
_NO_LIMIT = re.compile(r"\b(no (?:limit|preference|maximum|minimum)|any(?:thing|one)?|doesn'?t matter|don'?t mind|open)\b", re.I)


def _money(text: str) -> int | None:
    m = re.search(r"(?:€|eur|£|\$)?\s*(\d[\d,.]*)\s*(k|thousand)?", text, re.I)
    if not m:
        return None
    number = float(re.sub(r"[,.](?=\d{3}\b)", "", m[1]).rstrip(".,"))
    return round(number * (1000 if m[2] else 1))


class RuleEngine:
    """Keyword matching and templates. Predictable, but only follows plain phrasing."""

    name = "Built-in rules"

    def understand(self, context: dict, answers: list[Answer]) -> Understanding:
        need, open_fields, others, texts = Need(), [], [], []
        # In the order they were said, so a later message replaces an earlier one.
        for a in [Answer(field="follow_up", question="", answer=context["request"]), *answers]:
            if a.field == "follow_up":
                texts.append(a.answer)
                found, roles = self._read(a.answer)
                need = need.model_copy(update=found)
                open_fields = [f for f in open_fields if f not in found]
                if roles:
                    need.role, others = roles[0], roles[1:]
            elif a.answer == SKIPPED:
                continue
            elif _NO_LIMIT.search(a.answer) and a.field != "role":
                setattr(need, a.field, None)
                if a.field in get_args(NeedField):
                    open_fields.append(a.field)
            elif (value := self._read_answer(a)) is not None:
                setattr(need, a.field, value)
        clarifications = []
        if need.role == "midfielder":
            clarifications.append(Clarification(
                field="role", question="What kind of midfielder?",
                why="Each type is compared with different players.",
                options=["Defensive midfielder", "Central midfielder", "Attacking midfielder", "Any midfielder"]))
        all_text = " ".join(texts)
        changed: set[str] = set()
        for a in context.get("latest_messages", []):
            found, roles = self._read(a["answer"]) if a["field"] == "follow_up" else ({a["field"]: None}, [])
            changed |= set(found) | ({"role"} if roles else set())
        return Understanding(
            in_scope=bool(need.role or need.style or any(
                v is not None for v in need.model_dump().values()) or re.search(r"player|need|find|look", all_text, re.I)),
            scope_note="", need=need, changed=sorted(changed), open_fields=open_fields, other_roles=others,
            cannot_check=sorted({m.group(0).lower() for m in re.finditer(rf"\b(?:{_CANNOT_CHECK})\b", all_text, re.I)}),
            clarifications=clarifications)

    def _read(self, text: str) -> tuple[dict, list[str]]:
        t, found = text.lower(), {}
        roles, rest = [], t
        hits = []
        for role, pattern in _ROLE_WORDS:
            for m in re.finditer(pattern, rest):
                hits.append((m.start(), role))
            rest = re.sub(pattern, lambda m: " " * len(m.group(0)), rest)
        for _, role in sorted(hits):
            if role not in roles:
                roles.append(role)
        words = {"twenty": 20, "twenty-one": 21, "twenty-two": 22, "twenty-three": 23, "twenty-four": 24,
                 "twenty-five": 25, "thirty": 30}
        num = r"(\d{2}|" + "|".join(sorted(words, key=len, reverse=True)) + r")\b(?!\s*(?:k\b|months?|,\d|matches|minutes|cm))"

        def number(s: str) -> int:
            return words.get(s) or int(s)

        if m := re.search(rf"(?:under|below|younger than)[- ]?(?:the age of )?{num}|\bu-?(\d{{2}})\b", t):
            found["max_age"] = number(m[1] or m[2]) - 1
        elif m := re.search(rf"{num}\s*(?:or (?:younger|under)|and under)|(?:up to|max(?:imum)?) (?:age )?{num}(?: years)", t):
            found["max_age"] = number(m[1] or m[2])
        if m := re.search(rf"(?:aged?|between) {num}\s*(?:-|to|and)\s*{num}", t):
            found["min_age"], found["max_age"] = number(m[1]), number(m[2])
        elif m := re.search(rf"(?:over|older than) {num}", t):
            found["min_age"] = number(m[1]) + 1
        if m := re.search(r"(?:€|eur|£)\s*\d[\d,.]*\s*k?|\b\d[\d,.]*\s*k\b|\d[\d,.]*\s*(?:€|eur|a week|per week|pw)", t):
            found["max_weekly_wage"] = _money(m[0])
        if re.search(r"contract", t):
            if m := re.search(r"(\d+|a|one|two|six|twelve|eighteen)\s*(months?|years?)", t[t.index("contract"):]):
                n = {"a": 1, "one": 1, "two": 2, "six": 6, "twelve": 12, "eighteen": 18}.get(m[1]) or int(m[1])
                found["max_contract_months"] = n * (12 if m[2].startswith("year") else 1)
        if m := re.search(r"(\d[\d,]*)\+?\s*minutes", t):
            found["min_minutes"] = int(m[1].replace(",", ""))
        if m := re.search(r"\b(left|right)[- ]foot", t):
            found["preferred_foot"] = m[1].upper()
        if m := re.search(r"\b(1\d{2}|2[01]\d)\s*cm|\b([12])[.](\d{2})\s*m\b", t):
            found["min_height_cm"] = int(m[1] or m[2] + m[3])
        phrases = [m.group(0) for p, _ in _STYLE_WORDS if (m := re.search(p, t))]
        if phrases:
            found["style"] = ", ".join(phrases)
        return found, roles

    def _read_answer(self, a: Answer):
        found, roles = self._read(a.answer)
        if a.field == "role":
            return roles[0] if roles else None
        if a.field == "style":
            return a.answer
        if a.field in found:
            return found[a.field]
        if a.field == "max_weekly_wage":
            return _money(a.answer)
        if m := re.search(r"\d[\d,]*", a.answer):
            n = int(m[0].replace(",", ""))
            return n * 12 if a.field == "max_contract_months" and "year" in a.answer.lower() else n
        return None

    def plan(self, need: Need, metrics: dict[str, str]) -> PlanDraft:
        chosen: dict[str, tuple[int, str]] = {}
        for pattern, emphasis in _STYLE_WORDS:
            if m := re.search(pattern, need.style or "", re.I):
                for metric, level in emphasis.items():
                    if metric in metrics and level > chosen.get(metric, (0, ""))[0]:
                        chosen[metric] = (level, f"You asked for “{m.group(0)}”")
        top = [METRICS[m].label for m, (level, _) in chosen.items() if level == 3]
        approach = (f"I'll put most weight on {' and '.join(top)}, on top of the club's usual weights for the position."
                    if top else "I'll use the club's usual weights for the position.")
        if re.search(r"forward", need.style or "", re.I) and "key_passes" in chosen:
            approach += " The data has no forward-pass count, so key passes and progressive carries stand in."
        return PlanDraft(priorities=[MetricPriority(metric=m, importance=i, because=b) for m, (i, b) in chosen.items()],
                         approach=approach)

    def explain(self, need: Need, facts: list[dict], feedback: dict[str, str]) -> ReasonSet:
        return ReasonSet(reasons=[Reason(ref=f["ref"], reason=template_reason(f)) for f in facts])

    def compare(self, need: Need, facts: dict, feedback: dict[str, str]) -> ComparisonNote:
        return template_comparison(facts)


def template_reason(facts: dict) -> str:
    """A plain sentence built only from facts. Also the last resort for a rejected reason."""
    stats = sorted(facts["stats_most_relevant_first"], key=lambda s: -s["percentile"])
    if not stats:
        return "Meets your requirements, but has no stats for this season."

    def say(s: dict) -> str:
        unit = "%" if s["unit"] == "%" else f" {s['unit']}"
        return f"{s['stat']} {s['value']:g}{unit} (better than {s['percentile']}% of peers)"

    best = [s for s in stats[:2] if s["percentile"] >= 50]
    weakest = stats[-1]
    text = f"Strongest on {' and '.join(say(s) for s in best)}" if best else f"Below average on most priorities; best is {say(stats[0])}"
    if weakest not in stats[:2] and weakest["percentile"] < 45:
        text += f"; weaker on {weakest['stat']}"
    return text + "."


def template_comparison(facts: dict) -> ComparisonNote:
    """A plain comparison built only from facts. Also the last resort for a rejected one."""
    result = facts["head_to_head"]
    leans_to = result["leans_to"]
    best = {ref: " and ".join([c["category"].lower() for c in result["categories"] if c["stronger"] == ref][:2])
            for ref in "AB"}

    if leans_to in ("A", "B"):
        other = "B" if leans_to == "A" else "A"
        verdict = f"Player {leans_to} fits this need better overall" + (
            f", and is stronger in {best[leans_to]}." if best[leans_to] else ".")
        suggestion = f"Look at Player {leans_to} first. " + (
            f"Player {other} is the better choice if {best[other]} matters more to you." if best[other]
            else f"Player {other} is not clearly stronger in any category.")
    else:
        verdict = ("The two fit this need equally well overall." if leans_to == "level" else
                   "It is too early to call, because the sample of minutes is too small.")
        pulls = [f"Player {ref} is stronger in {best[ref]}." for ref in "AB" if best[ref]]
        suggestion = " ".join(["It depends on what matters more to you.", *pulls] if pulls
                              else ["The stats don't separate them, so watch both play."])
    for ref in "AB":
        if facts[ref]["outside_limit"]:
            suggestion += f" Player {ref} misses one of your limits."

    flagged = " and ".join(f"Player {ref}" for ref in "AB" if facts[ref]["warnings"])
    return ComparisonNote(
        leans_to=leans_to, verdict=verdict, suggestion=suggestion,
        case_for_a=template_reason(facts["A"]), case_for_b=template_reason(facts["B"]),
        check_first=f"Read the flags on {flagged} before you decide." if flagged
        else "Neither player has a flag, so watching them play is the next step.")


def make_engine() -> Engine:
    """Claude when credentials are set, otherwise the built-in rules."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return ClaudeEngine()
    return RuleEngine()


