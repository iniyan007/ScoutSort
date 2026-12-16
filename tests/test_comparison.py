"""Comparing two players: the scores come from code, and the skill's answer is checked against them."""

import json

import pytest

from scoutsort import ui
from scoutsort.engines import RuleEngine, template_comparison
from scoutsort.guardrails import comparison_facts, comparison_problems
from scoutsort.models import ComparisonNote
from scoutsort.skills import load_skill
from scoutsort.stages.comparison import head_to_head
from scoutsort.stages.orchestration import ScoutAgent


@pytest.fixture
def state(search):
    return search(style="wins the ball", max_age=24)


def result_for(state, a, b):
    return head_to_head(a, b, state.plan.metric_weights, state.need.min_minutes)


def scored(c, score, **player):
    return c.model_copy(update={"score": score, "player": c.player.model_copy(update=player)})


def test_leader_follows_the_fit_score(state):
    a, b = state.shortlist.ranked[:2]
    assert result_for(state, scored(a, 70.0), scored(b, 60.0)).leans_to == "A"
    assert result_for(state, scored(a, 60.0), scored(b, 70.0)).leans_to == "B"
    assert result_for(state, scored(a, 60.0), scored(b, 60.9)).leans_to == "level"


def test_few_minutes_means_too_early(state):
    a, b = state.shortlist.ranked[:2]
    assert result_for(state, scored(a, 90.0), scored(b, 40.0, minutes=100)).leans_to == "too_early"


def test_category_scores_add_up_to_the_stats_score(state):
    a, b = state.shortlist.ranked[0], state.shortlist.ranked[-1]
    result = result_for(state, a, b)
    assert sum(c.share for c in result.categories) == pytest.approx(100, abs=3)
    assert sum(c.share * c.a for c in result.categories) / 100 == pytest.approx(a.stats_score, abs=2)
    swapped = {c.category: c.stronger for c in result_for(state, b, a).categories}
    flip = {"A": "B", "B": "A"}
    assert all(swapped[c.category] == flip.get(c.stronger, c.stronger) for c in result.categories)


def test_a_missing_category_is_not_scored_as_zero(state):
    a, b = state.shortlist.ranked[:2]
    result = result_for(state, a, b.model_copy(update={"metrics": []}))
    assert all(c.b is None and c.stronger == "unknown" for c in result.categories)


def test_model_never_sees_a_name_team_or_id(state):
    a, b = state.shortlist.ranked[:2]
    sent = json.dumps(comparison_facts(a, b, result_for(state, a, b)))
    for p in (a.player, b.player):
        assert p.name not in sent and p.team not in sent and p.id not in sent


def test_template_passes_its_own_checks(state, search):
    for s in (state, search(max_age=19, max_weekly_wage=5000), search(min_minutes=1500)):
        listed = s.shortlist.ranked + s.shortlist.limited_data + s.shortlist.near_misses
        for a, b in zip(listed, listed[1:]):
            facts = comparison_facts(a, b, result_for(s, a, b))
            assert comparison_problems(template_comparison(facts), facts) == {}


@pytest.mark.parametrize(("field", "text", "problem"), [
    ("verdict", "Player A fits better by 12 points.", "digits"),
    ("suggestion", "You should sign Player A.", "decision"),
    ("suggestion", "Sign Player B instead.", "decision"),
    ("suggestion", "Players A and B both suit this.", "in full"),
    ("case_for_a", "Wins 987.6 tackles per 90.", "not in the data"),
    ("check_first", "Ask about the player's nationality.", "protected"),
    ("check_first", " ", "empty"),
])
def test_bad_notes_are_rejected(state, field, text, problem):
    a, b = state.shortlist.ranked[:2]
    facts = comparison_facts(a, b, result_for(state, a, b))
    note = template_comparison(facts).model_copy(update={field: text})
    assert problem in comparison_problems(note, facts)[field]


def test_one_players_number_cannot_be_given_to_the_other(state):
    a, b = state.shortlist.ranked[:2]
    b = scored(b, b.score, minutes=1234)
    facts = comparison_facts(a, b, result_for(state, a, b))
    good = template_comparison(facts)
    text = "Has played 1,234 minutes."
    assert comparison_problems(good.model_copy(update={"case_for_b": text}), facts) == {}
    assert "case_for_a" in comparison_problems(good.model_copy(update={"case_for_a": text}), facts)


class Contrary(RuleEngine):
    """Picks the wrong leader for the first `wrong` attempts."""

    def __init__(self, wrong):
        self.wrong, self.feedback = wrong, []

    def compare(self, need, facts, feedback):
        self.feedback.append(feedback)
        note = template_comparison(facts).model_copy(update={"check_first": "Watch both players."})
        return note.model_copy(update={"leans_to": "level"}) if len(self.feedback) <= self.wrong else note


@pytest.mark.parametrize(("wrong", "plain"), [(0, False), (1, False), (2, True)])
def test_contradicting_the_scores_gets_one_retry_then_the_template(state, data, wrong, plain):
    engine = Contrary(wrong)
    a, b = state.shortlist.ranked[0], state.shortlist.ranked[-1]
    assert result_for(state, a, b).leans_to == "A"
    ScoutAgent(engine, data).compare(state, a, b)
    assert len(engine.feedback) == min(wrong + 1, 2)
    assert wrong == 0 or "leans_to" in engine.feedback[1]
    assert state.comparisons[0].plain is plain and state.comparisons[0].note.leans_to == "A"


def test_a_new_run_drops_old_comparisons(agent, state):
    agent.compare(state, *state.shortlist.ranked[:2])
    assert state.comparisons
    agent.revise(state, state.need.model_copy(update={"max_age": 22}))
    assert agent.run(state).comparisons == []


def test_skill_file_is_sent_without_its_header():
    from test_claude_engine import engine
    note = ComparisonNote(leans_to="A", verdict="v", case_for_a="a", case_for_b="b", suggestion="s", check_first="c")
    e, seen = engine((200, note.model_dump_json(), "end_turn"))
    from scoutsort.models import Need
    assert e.compare(Need(role="winger"), {"A": {}, "B": {}}, {}) == note
    assert seen[0]["system"] == load_skill("compare-players")
    assert seen[0]["system"].startswith("You compare two players") and "description:" not in seen[0]["system"]


def test_names_are_put_back_on_the_right_player_and_escaped(agent, state):
    a, b = state.shortlist.ranked[:2]
    a = a.model_copy(update={"player": a.player.model_copy(update={"name": "<b>Player B</b>"})})
    b = b.model_copy(update={"player": b.player.model_copy(update={"name": "Second"})})
    agent.compare(state, a, b)
    done = state.comparisons[0]
    done.note.verdict, done.note.case_for_a, done.note.case_for_b = "Player A over Player B.", "First case", "Other case"
    for left, right in ((a, b), (b, a)):  # the scout may swap the two boxes
        html = ui.comparison_note(done, left, right)
        assert "&lt;b&gt;Player B&lt;/b&gt; over Second." in html and "<b>Player" not in html
        assert "The case for Second</h4>Other case" in html
    assert "<b>Player" not in ui.head_to_head(a, b, result_for(state, a, b))
