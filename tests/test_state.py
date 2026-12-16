"""Nothing the scout typed, picked or started is lost by changing page, refreshing or restarting."""

import sys
from threading import Event

import pytest
from streamlit.testing.v1 import AppTest
from test_app import app, finished_search  # noqa: F401  (app is a fixture)

from scoutsort.jobs import Jobs
from scoutsort.models import AgentState, Phase
from scoutsort.store import Store


def go(at, path):
    at._page_hash = next(h for h, p in at._registered_pages.items() if p["url_pathname"] == path)
    return at.run()


def away_and_back(at):
    go(at, "decisions")
    assert not at.exception and not at.chat_input
    return go(at, "")


def refresh(_):
    return AppTest.from_file("../app.py", default_timeout=120).run()


def named(widgets, label):
    return next(w for w in widgets if w.label == label)


leaving = pytest.mark.parametrize("leave", [away_and_back, refresh])


@leaving
def test_half_finished_answers_are_kept(app, leave):  # noqa: F811
    app.run().chat_input[0].set_value("A midfielder under 24 who wins the ball").run()
    app.button_group[0].set_value("Central midfielder").run()
    app.text_input[1].set_value("12,000").run()
    at = leave(app)
    assert not at.exception and at.text_input[1].value == "12,000"
    next(b for b in at.button if b.label == "Continue").click().run()
    need = Store().load_search(at.session_state.search_id).need
    assert (need.role, need.max_weekly_wage) == ("central midfielder", 12000)


@leaving
def test_compared_players_rating_and_brief_edits_are_kept(app, leave):  # noqa: F811
    finished_search(app.run())
    second = named(app.selectbox, "Second player")
    pick = second.options[3]
    named(app.selectbox, "Second player").select(pick).run()
    named(app.number_input, "Oldest age").set_value(20).run()
    named(app.text_input, "Playing style").set_value("quick passer").run()
    at = leave(app)
    assert not at.exception
    box = named(at.selectbox, "Second player")
    assert box.options[box.index] == pick
    assert named(at.number_input, "Oldest age").value == 20
    assert named(at.text_input, "Playing style").value == "quick passer"
    assert Store().load_search(at.session_state.search_id).need.max_age == 23  # a draft changes nothing


def test_a_used_brief_edit_does_not_come_back_later(app):  # noqa: F811
    finished_search(app.run())
    named(app.number_input, "Oldest age").set_value(20).run()
    next(b for b in app.button if b.label == "Update shortlist").click().run()
    assert not app.exception and named(app.number_input, "Oldest age").value == 20
    app.chat_input[0].set_value("make it under 24").run()
    assert named(app.number_input, "Oldest age").value == 23


def test_a_player_who_left_the_list_is_not_kept_in_the_comparison(app):  # noqa: F811
    finished_search(app.run())
    sid = app.session_state.search_id
    Store().set_view(f"compare-a-{sid}", "no-such-player")
    at = refresh(app)
    assert not at.exception and named(at.selectbox, "First player").index == 0


@leaving
def test_decision_filters_are_kept(app, leave):  # noqa: F811
    finished_search(app.run())
    app.segmented_control[0].set_value("Watchlist").run()
    go(app, "decisions")
    app.text_input(key="decisions-find").set_value("zzz").run()
    app.multiselect(key="decisions-role").set_value(["midfielder"]).run()
    at = go(leave(app), "decisions")
    assert not at.exception
    assert at.text_input(key="decisions-find").value == "zzz"
    assert at.multiselect(key="decisions-role").value == ["midfielder"]


def test_rating_is_shown_again(app):  # noqa: F811
    finished_search(app.run())
    sid = app.session_state.search_id
    Store().rate(sid, 4)
    at = refresh(app)
    assert at.session_state[f"rating-{sid}"] == 3  # the fourth star


# ------------------------------------------------------------ background work


@pytest.fixture
def jobs(tmp_path):
    store = Store(tmp_path / "jobs.db")
    return Jobs(store, "test"), store


STATE = AgentState(request="a winger", shortlist_size=8)


def test_work_finishes_and_is_saved_with_nobody_watching(jobs):
    jobs, store = jobs
    release = Event()

    def step(state, progress):
        progress("working")
        release.wait(10)
        state.phase = Phase.NEEDS_ANSWERS
        return state
    job = jobs.start("s", STATE, "Reading", step)
    assert jobs.running("s") is job and job.before.phase is Phase.READY
    assert jobs.start("s", STATE, "Again", lambda s, p: pytest.fail("ran twice")) is job
    release.set()
    job.future.result(10)
    assert jobs.running("s") is None and job.progress == ["working"]
    assert store.load_search("s").phase is Phase.NEEDS_ANSWERS
    assert STATE.phase is Phase.READY  # it worked on a copy


def test_a_failure_waits_to_be_shown_and_keeps_the_saved_search(jobs):
    jobs, store = jobs
    store.save_search("s", STATE, "test")

    def step(state, progress):
        raise RuntimeError("boom")
    job = jobs.start("s", STATE, "Reading", step)
    with pytest.raises(RuntimeError, match="boom"):
        job.future.result(10)
    assert jobs.running("s") is job and store.load_search("s") == STATE
    jobs.clear("s", job)
    assert jobs.running("s") is None


def test_an_update_while_the_app_is_running_replaces_the_old_objects(app, tmp_path, monkeypatch):  # noqa: F811
    """Streamlit reloads the code when a file changes, but keeps what st.cache_resource made from the old code."""
    monkeypatch.setenv("SCOUTSORT_DB", str(tmp_path / "test.db"))
    assert not app.run().exception  # the search page, so nothing on the other pages is in the session yet
    monkeypatch.delattr(Store, "get_view")  # as if the running app was started before get_view was written
    ours = [m for m in sys.modules if m.split(".")[0] == "scoutsort"]
    for name in ours:
        monkeypatch.delitem(sys.modules, name)  # what Streamlit does; put back after the test
    for path in ("measures", "decisions", ""):
        assert not go(app, path).exception
