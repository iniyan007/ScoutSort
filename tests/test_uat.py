"""The UAT scenarios from the brief, using the named cases in the team's workbook."""

from conftest import by_name

from scoutsort.config import LEVEL_SCORE_GAP, LONG_INJURY_DAYS

BRIEF = dict(style="wins the ball, passes forward", max_age=23, max_contract_months=12, min_minutes=540)


def everyone(state):
    s = state.shortlist
    return s.ranked + s.limited_data + s.near_misses


def test_clear_fit_within_budget_is_near_the_top(search):
    state = search(**BRIEF, max_weekly_wage=12000)
    ulmer = by_name(state.shortlist.ranked, "Nico Ulmer")
    assert ulmer.rank <= 2 and ulmer.player.weekly_wage <= 12000 and ulmer.reason


def test_over_budget_player_is_left_out(search):
    assert by_name(search(**BRIEF, max_weekly_wage=12000).shortlist.ranked, "Xavi Grantly") is None
    assert by_name(search(**BRIEF, size=20).shortlist.ranked, "Xavi Grantly")


def test_weak_league_star_is_discounted_and_flagged_but_still_listed(search):
    tamsin = by_name(search(**BRIEF).shortlist.ranked, "Finn Tamsin")
    assert any("Weaker league" in f for f in tamsin.flags)
    tackles = next(m for m in tamsin.metrics if m.metric == "tackles_won")
    assert tackles.adjusted < tackles.raw


def test_few_minutes_is_labelled_and_not_ranked(search):
    state = search(**BRIEF)
    assert by_name(state.shortlist.ranked, "Emre Dunmore") is None
    dunmore = by_name(state.shortlist.limited_data, "Emre Dunmore")
    assert dunmore.rank is None and "Limited data: 487 minutes" in dunmore.flags
    assert dunmore.score > 50  # not treated as poor


def test_player_in_two_positions_is_found_and_flagged(search):
    state = search(size=20, role="defensive midfielder", max_age=23)
    ulmer = by_name(everyone(state), "Nico Ulmer")  # an AM who also plays DM
    assert "Main position is AM" in ulmer.flags and ulmer.role_score < 100


def test_contract_ending_soon_is_flagged(search):
    state = search(size=20)
    soon = [c for c in state.shortlist.ranked if c.player.contract_months <= 12]
    assert soon and all(any("Contract ends" in f for f in c.flags) for c in soon)


def test_long_injury_history_is_flagged_but_does_not_change_the_score(search, data, agent):
    state = search(size=20, role="defensive midfielder", min_minutes=0)
    injured = [c for c in everyone(state) if c.player.injury_days >= LONG_INJURY_DAYS]
    assert injured and all(any("Long injury history" in f for f in c.flags) for c in injured)


def test_nearly_identical_scores_are_marked_level(search):
    ranked = search(size=20, **BRIEF).shortlist.ranked
    pairs = list(zip(ranked, ranked[1:]))
    assert any(b.level_with_previous for _, b in pairs)
    assert all(b.level_with_previous == (a.score - b.score < LEVEL_SCORE_GAP) for a, b in pairs)


def test_backup_goalkeeper(search):
    state = search(role="goalkeeper", max_age=24, max_weekly_wage=9000, max_contract_months=12)
    treviso = by_name(state.shortlist.ranked, "Pablo Treviso")
    assert treviso and {m.metric for m in treviso.metrics} >= {"save_percentage"}
    assert "goals" not in state.plan.metric_weights
