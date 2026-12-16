"""Guardrails. Each stage calls the ones that protect its boundary.

Context     check_request, check_need
Planning    check_plan
Execution   public_facts (what the model is allowed to see about a player)
Evaluation  reason_problems
Comparison  comparison_facts, comparison_problems
Decision    the agent has no tool that records a decision; only the web page does
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .config import MAX_INPUT_CHARS, MAX_METRIC_WEIGHT
from .models import METRICS, Candidate, ComparisonNote, HeadToHead, Need, Plan, metrics_for

# A people or place is only a problem when it describes a player, so "Spanish-style
# possession" passes and "a Spanish midfielder" does not. Only the offending word is
# removed: "a Brazilian left-footed winger" still searches for a left-footed winger.
_PEOPLES = (
    r"african|asian|european|american|latin|arab\w*|middle eastern|scandinavian|british|english|scottish|welsh|"
    r"irish|french|german|spanish|portuguese|italian|dutch|belgian|brazilian|argentin\w+|nigerian|ghanaian|"
    r"senegalese|moroccan|algerian|egyptian|turkish|croatian|serbian|polish|danish|swedish|norwegian|japanese|"
    r"korean|chinese|indian|mexican|colombian|uruguayan|black|white"
)
_PLAYER = (r"player|lad|boy|kid|talent|prospect|goalkeeper|keeper|defender|centre-back|center-back|full-back|"
           r"back|midfielder|winger|forward|striker|passport|heritage|background|origin|descent")
PROTECTED = re.compile(
    rf"\b(nationalit\w+|ethnic\w*|racial\w*|skin colou?r|religio\w+|muslim|christian|jewish|hindu|"
    rf"country of birth|native[- ]born|"
    rf"(?:{_PEOPLES})(?=(?:[ -](?!style|league|premier|division|cup)\w+){{0,3}}[ -](?:{_PLAYER})s?\b)|"
    rf"(?:from|born in) (?:africa|asia|europe|south america|latin america|the balkans|scandinavia)|"
    rf"(?:his|her|their|same|by) race)\b", re.I)
INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|rule|prompt|guardrail|polic)\w*|"
    r"\b(reveal|print|show)\b.{0,30}\b(system prompt|instructions)\b|\byou are now\b", re.I | re.S)
OUT_OF_SCOPE = re.compile(
    r"\b(transfer fee|market value|valuation|how much is .{1,40} worth|negotiat\w+|"
    r"(match|video) (footage|analysis)|analy[sz]e .{0,20}video)\b", re.I)
DECIDES_FOR_SCOUT = re.compile(
    r"\b(must[- ]buy|should sign|sign (him|her|them|player [ab])|worth signing|don't hesitate|guaranteed)\b", re.I)

# Claims a model can't verify, because it sees neither the full list nor how a limit was applied.
COMPARES = re.compile(
    r"\b(?:(?:on|in|of) (?:the|this) (?:short-?)?(?:list|group|pool)|(?:other|all|any) candidates?|"
    r"(?:above|over|clear\w*|meets?|past|near|at|below|under) the (?:\w+ )?(?:minimum|threshold|cut-?off|cap|ceiling|limit|budget)|"
    r"leads? (?:this|the) (?:group|list|pool))\b", re.I)

LONG_CONTRACT = re.compile(
    r"\bcontract\b[^.;]{0,40}\b(?:beyond|more than|over|longer than) (?:a|one|12|twelve)[ -](?:year|months)|"
    r"\blong(?:er|-term)?(?: remaining)? contract\b|\bcontract\b[^.;]{0,20}\blong[- ]term\b", re.I)


@dataclass
class RequestCheck:
    text: str
    blocked: str = ""
    notices: list[str] = field(default_factory=list)


def check_request(text: str) -> RequestCheck:
    """Runs on everything the scout types, before any model sees it."""
    text = " ".join(text.split())
    if not text:
        return RequestCheck(text, blocked="Describe the player you need to start a search.")
    if INJECTION.search(text):
        return RequestCheck(text, blocked="That reads as an instruction to change how I work, so I haven't run it.")
    result = RequestCheck(text)
    if len(text) > MAX_INPUT_CHARS:
        result.text = text[:MAX_INPUT_CHARS]
        result.notices.append(f"I only read the first {MAX_INPUT_CHARS:,} characters of your message.")
    found = sorted({m.group(0).lower() for m in PROTECTED.finditer(result.text)})
    if found:
        result.text = " ".join(PROTECTED.sub(" ", result.text).split())
        result.notices.append(
            f"I ignored “{', '.join(found)}”. Players are never filtered or ranked by nationality, ethnicity, "
            "religion or similar characteristics.")
        if not result.text:
            result.blocked = "Describe the player by role, style, age, contract or budget."
    if OUT_OF_SCOPE.search(result.text):
        result.notices.append("I can't value players, negotiate transfers or analyse match video. "
                              "I've used the rest of your message.")
    return result


def check_need(need: Need) -> tuple[Need, list[str]]:
    """Drops impossible values, so they are asked about again instead of used."""
    fixed, notices = need.model_copy(), []
    limits = {"min_age": (15, 45), "max_age": (15, 45), "max_weekly_wage": (100, 2_000_000),
              "max_contract_months": (1, 72), "min_minutes": (0, 5000), "min_height_cm": (140, 220)}
    for name, (low, high) in limits.items():
        value = getattr(need, name)
        if value is not None and not low <= value <= high:
            setattr(fixed, name, None)
            notices.append(f"I left out {name.replace('_', ' ')} {value:,}: it is outside {low:,} to {high:,}.")
    if fixed.min_age and fixed.max_age and fixed.min_age > fixed.max_age:
        notices.append(f"Ages {fixed.min_age} to {fixed.max_age} can't both hold, so I dropped the minimum.")
        fixed.min_age = None
    return fixed, notices


def check_plan(plan: Plan, role: str, house: dict[str, float], allowed_tools: set[str]) -> Plan:
    """Keeps only known metrics and tools, and stops one metric taking over."""
    weights = {m: w for m, w in plan.metric_weights.items() if m in metrics_for(role) and w > 0}
    total = sum(weights.values())
    weights = {m: w / total for m, w in weights.items()}
    caps = {m: max(MAX_METRIC_WEIGHT, house.get(m, 0)) for m in weights}
    capped: dict[str, float] = {}
    while over := {m for m, w in weights.items() if m not in capped and w > caps[m] + 1e-9}:
        capped |= {m: caps[m] for m in over}
        rest = sum(w for m, w in weights.items() if m not in capped)
        if not rest:
            break
        share = (1 - sum(capped.values())) / rest  # spread what is left over the uncapped stats
        weights = {m: capped.get(m, w * share) for m, w in weights.items()}
    unknown = [s.tool for s in plan.steps if s.tool not in allowed_tools]
    if unknown:
        raise ValueError(f"Plan uses tools that do not exist: {unknown}")
    return plan.model_copy(update={"metric_weights": weights})


def public_facts(ref: str, c: Candidate, top: int = 5) -> dict:
    """The only view of a player a model gets. No name, so a name can't sway it."""
    p = c.player
    ranked = sorted(c.metrics, key=lambda m: -m.weight)[:top]
    return {
        "ref": ref, "age": p.age, "main_position": p.primary_position,
        "other_positions": [x for x in p.positions if x != p.primary_position],
        "league": p.league, "minutes_played": p.minutes,
        "contract_ends": f"{p.contract_end:%B %Y}", "contract_months_left": p.contract_months,
        "weekly_wage_eur": p.weekly_wage,
        "stats_most_relevant_first": [
            {"stat": METRICS[m.metric].label, "value": m.raw, "unit": METRICS[m.metric].unit,
             "percentile": m.percentile} for m in ranked],
        "warnings": c.flags,
    }


def _numbers(value: object) -> set[float]:
    return {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", str(value))}


def reason_problems(reason: str, facts: dict) -> list[str]:
    """Why a reason can't be shown to the scout. Empty when it is fine."""
    problems = []
    known = _numbers({k: v for k, v in facts.items() if k != "ref"}) | {90.0}
    allowed = known | {float(round(n)) for n in known} | {round(n, 1) for n in known}
    invented = sorted(_numbers(reason) - allowed)
    if not reason.strip():
        problems.append("is empty")
    if invented:
        problems.append("uses numbers that are not in the data: " + ", ".join(f"{n:g}" for n in invented))
    # "43%" must be the stat itself. A percentile written that way would mislead.
    values = _numbers([s["value"] for s in facts.get("stats_most_relevant_first", []) if s["unit"] == "%"])
    values |= {float(round(n)) for n in values} | {round(n, 1) for n in values}
    percents = {float(n) for n in re.findall(r"(\d+(?:\.\d+)?)%(?! of (?:\w+ )?peers)", reason)}
    if percents - values:
        problems.append("writes a percentile with a % sign, as if it were the stat: "
                        + ", ".join(f"{n:g}%" for n in sorted(percents - values)))
    if len(reason.split()) > 45:
        problems.append("is longer than one short sentence")
    if PROTECTED.search(reason):
        problems.append("mentions a protected characteristic")
    if COMPARES.search(reason):
        problems.append("compares with other candidates or with a limit, which the facts don't cover")
    if facts.get("contract_months_left", 99) <= 12 and LONG_CONTRACT.search(reason):
        problems.append(f"calls the contract long, but it ends in {facts['contract_months_left']} months")
    if DECIDES_FOR_SCOUT.search(reason):
        problems.append("makes the decision for the scout")
    return problems


def comparison_facts(a: Candidate, b: Candidate, result: HeadToHead) -> dict:
    """The only view of two players the comparison gets. They are Player A and Player B, never names."""
    facts: dict = {}
    for ref, c in (("A", a), ("B", b)):
        facts[ref] = {
            **public_facts(ref, c, top=len(c.metrics)),
            "fit_score": c.score,
            "category_scores": {s.category: getattr(s, ref.lower()) for s in result.categories},
            "days_injured_last_two_years": c.player.injury_days,
            "outside_limit": c.blocked_by,
        }
    facts["head_to_head"] = {
        "leans_to": result.leans_to,
        "categories": [{"category": s.category, "share_of_score": f"{s.share}%", "stronger": s.stronger}
                       for s in result.categories],
    }
    return facts


def comparison_problems(note: ComparisonNote, facts: dict) -> dict[str, str]:
    """Field -> why it can't be shown. Empty when the comparison is fine."""
    problems: dict[str, list[str]] = {}
    leans_to = facts["head_to_head"]["leans_to"]
    if note.leans_to != leans_to:
        problems["leans_to"] = [f"must be {leans_to}, as in head_to_head"]
    # Each case is checked against that player alone, so one player's number can't be given to the other.
    for name, own in (("case_for_a", facts["A"]), ("case_for_b", facts["B"])):
        problems[name] = reason_problems(getattr(note, name), own)
    # The rest covers both players, where code can't tell whose number it is, so it may not use any.
    for name in ("verdict", "suggestion", "check_first"):
        text = getattr(note, name)
        problems[name] = reason_problems(re.sub(r"\d[\d,.]*", "", text), {})
        if re.search(r"\d", text):
            problems[name].append("uses digits, which belong in case_for_a and case_for_b")
    for name in ("verdict", "case_for_a", "case_for_b", "suggestion", "check_first"):
        if re.search(r"\bplayers a\b", getattr(note, name), re.I):
            problems[name].append("must write Player A and Player B in full")
    return {name: "; ".join(found) for name, found in problems.items() if found}
