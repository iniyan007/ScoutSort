"""Stage 3, Orchestration: moves a search through the stages.

One AgentState goes in and comes out. The agent stops and waits in two places:
when the need is unclear, and when the shortlist is ready for the scout to decide.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from ..config import SKIPPED
from ..data import Dataset
from ..engines import Engine, EngineError, RuleEngine, template_comparison, template_reason
from ..guardrails import (
    check_need,
    check_plan,
    check_request,
    comparison_facts,
    comparison_problems,
    public_facts,
    reason_problems,
)
from ..models import METRICS, AgentState, Answer, Candidate, Comparison, Need, Phase, PlanStep, metrics_for
from . import context, evaluation, planning
from .comparison import head_to_head
from .execution import TOOLS, Workspace

Progress = Callable[[str], None]
CANNOT_CHECK = "The data can't tell me about:"


class ScoutAgent:
    def __init__(self, engine: Engine, data: Dataset):
        self.engine, self.data, self.rules = engine, data, RuleEngine()

    # ---------------------------------------------------------- entry points

    def start(self, request: str, size: int) -> AgentState:
        state = AgentState(request=request, as_typed=request, shortlist_size=size)
        checked = check_request(request)
        state.request = checked.text
        for n in checked.notices:
            state.notice(n)
        if checked.blocked:
            state.phase, state.message = Phase.DECLINED, checked.blocked
            state.log("Guardrail", checked.blocked)
            return state
        return self._understand(state)

    def answer(self, state: AgentState, answers: dict[str, str]) -> AgentState:
        new = []
        for q in state.questions:
            given = answers.get(q.field, "").strip()
            checked = check_request(given or SKIPPED)
            for n in checked.notices:
                state.notice(n)
            text = SKIPPED if checked.blocked else checked.text
            new.append(Answer(field=q.field, question=q.text, answer=text))
        state.rounds += 1
        return self._understand(state, new)

    def follow_up(self, state: AgentState, text: str) -> AgentState:
        """A change typed after the shortlist is shown, such as "make it under 21"."""
        checked = check_request(text)
        for n in checked.notices:
            state.notice(n)
        if checked.blocked:
            state.message = checked.blocked
            state.log("Guardrail", checked.blocked)
            return state
        before = state.model_copy(deep=True)
        self._understand(state, [Answer(field="follow_up", question="Change to the search", answer=checked.text)], ask=False)
        if before.shortlist and (state.phase is Phase.DECLINED or state.need == before.need):
            return self._keep_list(state, before, checked.text)
        return state

    def _keep_list(self, state: AgentState, before: AgentState, text: str) -> AgentState:
        """The follow-up changed nothing, so the scout keeps their list and can rephrase."""
        new_roles = [r for r in state.other_roles if r not in before.other_roles]
        if state.phase is Phase.DECLINED or not new_roles:
            state.message = (f"I couldn't find a change to the search in “{text}”, so your list is the same. "
                             "Try something like “under 21”, “up to €8k a week” or “better at passing”.")
            state.other_roles = before.other_roles
        else:
            state.message = (f"Your list is the same. The {' and '.join(new_roles)} needs its own search: "
                             "use the button at the bottom of the page.")
        state.phase, state.need, state.answers = before.phase, before.need, before.answers
        state.open_fields, state.assumptions = before.open_fields, before.assumptions
        state.log("Context", "The follow-up didn't change the search")
        return state

    def retry(self, state: AgentState, text: str) -> AgentState:
        """Another go after a request I couldn't use. Builds on anything already understood."""
        if state.need == Need():
            return self.start(text, state.shortlist_size)
        return self.follow_up(state, text)

    def revise(self, state: AgentState, need: Need) -> AgentState:
        """The scout edited the brief directly, so there is nothing to interpret."""
        before, state.message = state.need, ""
        state.need, notices = check_need(need)
        for n in notices:
            state.notice(n)
        # Kept as part of the conversation, so a later follow-up builds on the edit.
        for name, say in context.EDITS.items():
            value = getattr(state.need, name)
            if value != getattr(before, name):
                state.answers.append(Answer(field=name, question=f"You changed {name.replace('_', ' ')} to:",
                                            answer="No limit" if value is None else say.format(value)))
        state.open_fields = [f for f in context.ASSUMED if getattr(state.need, f) is None]
        state.log("Context", "Brief edited by the scout")
        context.settle_defaults(state)
        state.phase = Phase.READY
        return state

    # ------------------------------------------------------- stage 1: context

    def _understand(self, state: AgentState, new: list[Answer] | None = None, ask: bool = True) -> AgentState:
        started = time.perf_counter()
        told = context.build_context(state, self.data, new)
        state.answers += new or []
        got = self._call(state, "understand", told, state.answers)
        state.questions, state.message = [], ""
        if not got.in_scope:
            state.phase = Phase.DECLINED
            state.message = got.scope_note or "I can only help with finding players."
            state.log("Context", "Request is outside what the agent does")
            return state
        need, state.open_fields = context.merge(state, got, new) if new else (got.need, list(got.open_fields))
        state.need, notices = check_need(need)
        roles = dict.fromkeys([*state.other_roles, *got.other_roles])  # in order, without repeats
        state.other_roles = [r for r in roles if r != state.need.role]
        for n in notices:
            state.notice(n)
        state.notices = [n for n in state.notices if not n.startswith(CANNOT_CHECK)]  # this round replaces the last
        if got.cannot_check:
            state.notice(f"{CANNOT_CHECK} {', '.join(got.cannot_check)}. Check that yourself.")
        state.log("Context", "Read the request", _ms(started))

        state.questions = context.next_questions(state, got) if ask else []
        if state.questions:
            state.phase = Phase.NEEDS_ANSWERS
            state.log("Context", f"Asked about {', '.join(q.field.replace('_', ' ') for q in state.questions)}")
        elif state.need.role is None:
            state.phase = Phase.DECLINED
            state.message = "I still need a position before I can search. Which one is it?"
        else:
            context.settle_defaults(state)
            state.phase = Phase.READY
        return state

    # -------------------------------------------------------- stages 2 to 5

    def run(self, state: AgentState, past_decisions: dict[str, str] | None = None,
            progress: Progress = lambda _: None) -> AgentState:
        assert state.phase is Phase.READY and state.need.role
        role = state.need.role
        state.comparisons = []  # they describe the old list and weights

        progress("Planning how to judge players")
        started = time.perf_counter()
        house = planning.house_weights(role, self.data.category_weights)
        available = {m: f"{METRICS[m].label} ({METRICS[m].unit})" for m in metrics_for(role) if m in house}
        draft = self._call(state, "plan", state.need, available)
        state.plan = check_plan(planning.build_plan(draft, house), role, house, set(TOOLS) | {"explain"})
        state.log("Planning", state.plan.approach, _ms(started))

        ws = Workspace(need=state.need, plan=state.plan, data=self.data, size=state.shortlist_size,
                       past_decisions=past_decisions or {})
        queue, replaced = list(state.plan.steps), 0
        state.log("Orchestration", f"Running {len(queue)} steps: {', '.join(s.tool for s in queue)}")
        while queue:
            step = queue.pop(0)
            progress(step.purpose)
            started = time.perf_counter()
            if step.tool == "explain":
                replaced = self._explain(state, ws)
                result = "Reasons written and checked"
            else:
                result = TOOLS[step.tool](ws)
            state.log("Execution", f"{step.purpose}: {result}", _ms(started))
            if step.tool == "build_shortlist" and len(ws.shortlist.ranked) < ws.size:
                extra = PlanStep(tool="find_near_misses", purpose="Look for players just outside one limit")
                queue.insert(0, extra)
                state.plan.steps.insert(-1, extra)
                state.log("Orchestration", f"Only {len(ws.shortlist.ranked)} players fit, so I added a step to the plan")

        progress("Checking the shortlist")
        ws.shortlist.checks = evaluation.evaluate(ws, replaced)
        for c in ws.shortlist.checks:
            state.log("Evaluation", f"{c.name}: {'passed' if c.passed else 'needs attention'}. {c.detail}")
        state.shortlist, state.phase = ws.shortlist, Phase.DONE
        state.log("Orchestration", "Waiting for the scout's decisions")
        return state

    def _explain(self, state: AgentState, ws: Workspace) -> int:
        """Writes reasons, rejects any the data doesn't support, retries once, then uses a template."""
        s = ws.shortlist
        waiting = {f"C{i}": c for i, c in enumerate(s.ranked + s.limited_data + s.near_misses, 1)}
        facts = {ref: public_facts(ref, c) for ref, c in waiting.items()}
        feedback: dict[str, str] = {}
        for attempt in range(2):
            if not waiting:
                break
            got = self._call(state, "explain", ws.need, [facts[r] for r in waiting], feedback)
            written = {r.ref: r.reason.strip() for r in got.reasons}
            feedback = {}
            for ref in list(waiting):
                problems = reason_problems(written.get(ref, ""), facts[ref])
                if problems:
                    feedback[ref] = "; ".join(problems)
                else:
                    waiting.pop(ref).reason = written[ref]
            if feedback:
                state.log("Guardrail", f"Rejected {len(feedback)} reasons on attempt {attempt + 1}: "
                                       + " | ".join(sorted(set(feedback.values()))))
        for ref, c in waiting.items():
            c.reason = template_reason(facts[ref])
        return len(waiting)

    # ------------------------------------------------------ after the shortlist

    def compare(self, state: AgentState, a: Candidate, b: Candidate) -> AgentState:
        """Explains two listed players side by side. Checked like the reasons: one retry, then a template."""
        assert state.plan
        started = time.perf_counter()
        result = head_to_head(a, b, state.plan.metric_weights, state.need.min_minutes or 0)
        facts = comparison_facts(a, b, result)
        plain, problems = template_comparison(facts), {}
        for attempt in range(2):
            note = self._call(state, "compare", state.need, facts, problems)
            problems = comparison_problems(note, facts)
            if not problems:
                break
            state.log("Guardrail", f"Rejected the comparison on attempt {attempt + 1}: "
                                   + " | ".join(f"{k} {v}" for k, v in problems.items()))
        else:
            note = plain
        state.comparisons.append(Comparison(a=a.player.id, b=b.player.id, note=note, plain=note == plain))
        state.log("Execution", f"Compared {a.player.name} with {b.player.name}", _ms(started))
        return state

    def _call(self, state: AgentState, method: str, *args):
        """Calls the engine, and falls back to the rules if it fails."""
        try:
            return getattr(self.engine, method)(*args)
        except EngineError as e:
            state.notice(f"Claude was not available ({e}), so built-in rules did part of this search.")
            return getattr(self.rules, method)(*args)


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
