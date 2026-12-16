"""ScoutSort web interface. Run with: streamlit run app.py"""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from scoutsort.config import DEFAULT_SHORTLIST_SIZE, ROOT, TARGETS
from scoutsort.data import load_dataset
from scoutsort.engines import RuleEngine, make_engine
from scoutsort.guardrails import check_request
from scoutsort.jobs import Job, Jobs
from scoutsort.models import METRICS, ROLE_POSITIONS, AgentState, Candidate, Decision, Need, Phase
from scoutsort.stages.comparison import head_to_head
from scoutsort.stages.orchestration import ScoutAgent
from scoutsort.store import Store
from scoutsort import ui

load_dotenv(ROOT / ".env")
st.set_page_config(page_title="ScoutSort", page_icon=":material/sports_soccer:", layout="wide")
st.html(ui.CSS)
st.logo(str(ROOT / "assets" / "logo.svg"), icon_image=str(ROOT / "assets" / "icon.svg"), size="large")

EXAMPLE_ICONS = [":material/shield:", ":material/sports_handball:", ":material/bolt:"]
EXAMPLES = {
    "Ball-winning midfielder": "The coach wants a midfielder under twenty-four who wins the ball and passes forward, "
                               "with a contract ending within a year and a wage within budget.",
    "Backup goalkeeper": "We need a backup goalkeeper under 25, good with the ball at their feet, up to €9k a week.",
    "Young left-footed winger": "Looking for a young left-footed winger who beats a defender and creates chances.",
}
SERIOUS = ("Limited data", "Currently injured", "Long injury", "Injury with", "Wage not", "Preferred foot not",
           "Height not")


# When a file changes, Streamlit reloads all of our code but keeps cached objects made from the old code.
# The class is a new one after a reload, so using it as the cache key makes new objects too.
CODE = id(Store)


@st.cache_resource
def _agent(code: int) -> ScoutAgent:
    return ScoutAgent(make_engine(), load_dataset())


@st.cache_resource
def _store(code: int) -> Store:
    return Store()


@st.cache_resource
def _jobs(code: int) -> Jobs:
    return Jobs(get_store(), get_agent().engine.name)


def get_agent() -> ScoutAgent:
    return _agent(CODE)


def get_store() -> Store:
    return _store(CODE)


def get_jobs() -> Jobs:
    return _jobs(CODE)


# --------------------------------------------------------------------- state
#
# The store holds everything that matters. The session only knows which search is open.
# Streamlit forgets a widget's value as soon as its page is left, so widgets go through
# `remember`, which saves each change and puts it back, also after a refresh or a restart.


def remember(key: str, default=None, options: Iterable | None = None) -> dict:
    """Arguments for a widget that keeps its value. A saved choice that is no longer offered is dropped."""
    value = st.session_state[key] if key in st.session_state else get_store().get_view(key, default)
    if options is not None:
        options = list(options)
        if isinstance(value, list):
            value = [v for v in value if v in options]
        elif value is not None and value not in options:
            value = default
    if key not in st.session_state or st.session_state[key] != value:
        st.session_state[key] = value
    return {"key": key, "on_change": save_view, "args": (key,)}


def save_view(key: str) -> None:
    get_store().set_view(key, st.session_state[key])


def current_search() -> tuple[AgentState | None, Job | None]:
    """The open search and the job working on it, if any.

    The job comes first: it saves its result before it disappears, so the store is up to date without one.
    """
    sid = st.session_state.get("search_id")
    if job := get_jobs().running(sid):
        return job.before, job
    return (get_store().load_search(sid) if sid else None), None


# ------------------------------------------------------------------- actions


def shortlist_length() -> int:
    return int(get_store().get_setting("shortlist_length", str(DEFAULT_SHORTLIST_SIZE)))


@contextmanager
def bot_turn(name: str) -> Iterator[None]:
    """A ScoutSort message that holds widgets, lined up with the bubbles in `ui.conversation`."""
    with st.container(horizontal=True, gap="small"):
        st.html(ui.avatar("bot"), width=32)
        with st.container(key=f"bot-{name}"):
            yield


def begin(request: str) -> None:
    sid, size, agent = uuid.uuid4().hex, shortlist_length(), get_agent()
    before = AgentState(request=request, as_typed=request, shortlist_size=size)
    get_jobs().start(sid, before, "Reading your request", lambda _, __: agent.start(request, size))
    open_search(sid)


def open_search(search_id: str) -> None:
    st.session_state.search_id = search_id
    get_store().set_setting("open_search", search_id)


def reset() -> None:
    open_search("")


def watch(job: Job) -> None:
    """Shows progress until the job is done. Leaving the page only stops the watching."""
    with st.status(job.label, expanded=bool(job.progress) or job.label == BUILDING) as status:
        shown, pulse = 0, st.empty()
        while True:
            done = job.future.done()  # read before the progress, so the last line isn't missed
            for line in job.progress[shown:]:
                st.write(line)
                shown += 1
            if done:
                break
            pulse.empty()  # gives Streamlit a moment to stop this run when the scout moves on
            time.sleep(0.1)
        if job.future.exception():
            get_jobs().clear(st.session_state.search_id, job)
        job.future.result()
        status.update(state="complete", expanded=False)


BUILDING = "Building your shortlist"


def run_search(state: AgentState) -> Job:
    agent, sid = get_agent(), st.session_state.search_id
    past = get_store().past_decisions(except_search=sid)
    return get_jobs().start(sid, state, BUILDING, lambda s, progress: agent.run(s, past, progress))


def change(step: Callable[[AgentState], AgentState], doing: str = "Updating the brief", inline: bool = False) -> None:
    if earlier := get_jobs().running(st.session_state.search_id):
        watch(earlier)  # so this change builds on its result
    watch(get_jobs().start(st.session_state.search_id, current_search()[0], doing, lambda s, _: step(s), inline))
    st.rerun()


def save_decision(player_id: str) -> None:
    sid = st.session_state.search_id
    choice = st.session_state.get(f"decision-{sid}-{player_id}")
    note = st.session_state.get(f"note-{sid}-{player_id}", "")
    get_store().decide(sid, player_id, Decision(choice) if choice else None, note)


def save_rating(search_id: str) -> None:
    if (stars := st.session_state[f"rating-{search_id}"]) is not None:
        get_store().rate(search_id, stars + 1)


# ------------------------------------------------------------------- display


def wage(value: int | None) -> str:
    return "not recorded" if value is None else f"€{value:,} a week"


def brief_line(state: AgentState) -> str:
    n = state.need
    parts = [n.role.capitalize()]
    if n.min_age and n.max_age:
        parts.append(f"aged {n.min_age} to {n.max_age}")
    elif n.max_age:
        parts.append(f"{n.max_age} or younger")
    elif n.min_age:
        parts.append(f"{n.min_age} or older")
    if n.max_weekly_wage:
        parts.append(f"up to €{n.max_weekly_wage:,} a week")
    if n.max_contract_months:
        parts.append(f"contract ending within {n.max_contract_months} months")
    if n.preferred_foot:
        parts.append(f"{n.preferred_foot.lower()}-footed")
    if n.min_height_cm:
        parts.append(f"at least {n.min_height_cm} cm tall")
    return ", ".join(parts)


def badges(flags: list[str]) -> str:
    return " ".join(f":{'orange' if f.startswith(SERIOUS) else 'gray'}-badge[{f}]" for f in flags)


def player_card(c: Candidate, decided: dict) -> None:
    p, sid = c.player, st.session_state.search_id
    key, note_key = f"decision-{sid}-{p.id}", f"note-{sid}-{p.id}"
    if key not in st.session_state:
        saved = decided.get(p.id)
        st.session_state[key] = saved["decision"] if saved else None
        st.session_state[note_key] = saved["note"] if saved else ""
    # The container's key carries the decision, so the style sheet can mark the card.
    state = (st.session_state[key] or "open").lower().replace(" ", "-")
    with st.container(border=True, key=f"card-{state}-{p.id}"):
        score, about, choose = st.columns([1.1, 5.4, 3.6], vertical_alignment="top")
        with score:
            st.html(ui.score_badge(c))
        with about:
            st.html(ui.player_body(c, f"Wage {wage(p.weekly_wage)}"))
            if c.blocked_by:
                st.markdown(f":red-badge[{c.blocked_by}]")
            if c.flags:
                st.markdown(badges(c.flags))
        with choose:
            st.segmented_control(f"Your decision on {p.name}", [d.value for d in Decision], key=key,
                                 label_visibility="collapsed", on_change=save_decision, args=(p.id,))
            st.text_input(f"Note on {p.name}", key=note_key, placeholder="Add a note", label_visibility="collapsed",
                          on_change=save_decision, args=(p.id,))


def comparison(state: AgentState, players: list[Candidate]) -> None:
    st.subheader("Compare two players")
    if len(players) < 2:
        st.caption("You need at least two players on the list to compare.")
        return
    by_id = {c.player.id: c for c in players}
    left, right = st.columns(2)
    ids, sid = list(by_id), st.session_state.search_id
    a = by_id[left.selectbox("First player", ids, format_func=lambda i: by_id[i].player.name,
                             **remember(f"compare-a-{sid}", ids[0], ids))]
    b = by_id[right.selectbox("Second player", ids, format_func=lambda i: by_id[i].player.name,
                              **remember(f"compare-b-{sid}", ids[1], ids))]
    if a is b:
        st.caption("Pick two different players.")
        return

    st.html(ui.head_to_head(a, b, head_to_head(a, b, state.plan.metric_weights, state.need.min_minutes or 0)))
    agent, pair = get_agent(), {a.player.id, b.player.id}
    if job := get_jobs().running(st.session_state.search_id):
        watch(job)  # started before the scout left the page, or clicked something else
    state, _ = current_search()
    if done := next((c for c in state.comparisons if {c.a, c.b} == pair), None):
        st.html(ui.comparison_note(done, a, b))
    elif st.button("Explain and suggest", key="compare", type="primary", icon=":material/compare_arrows:",
                   help="Explains these scores for your brief and suggests who to look at first. You decide."):
        change(lambda s: agent.compare(s, a, b), "Comparing the two players", inline=True)
    st.caption("Category scores run from 0 to 100, and 50 is average for the role. They use the same weights as the shortlist.")

    # Two players can share a first name or surname, so the columns use full names.
    name_a, name_b = a.player.name, b.player.name

    def facts(c: Candidate) -> list[str]:
        p = c.player
        return [f"{c.score:.1f}", str(p.age), ", ".join(p.positions), f"{p.league} ({p.league_strength:.0%} strength)",
                f"{p.team} ({p.team_style})", f"{p.minutes:,}", wage(p.weekly_wage), f"{p.contract_end:%b %Y}",
                f"{p.injury_days} days", (p.preferred_foot or "not recorded").capitalize(),
                f"{p.height_cm} cm" if p.height_cm else "Not recorded", "; ".join(c.flags) or "None"]
    labels = ["Fit score", "Age", "Positions", "League", "Team", "Minutes", "Wage", "Contract end",
              "Injured, last two years", "Preferred foot", "Height", "Flags"]
    st.table(pd.DataFrame({name_a: facts(a), name_b: facts(b)}, index=labels))

    ma, mb = ({m.metric: m for m in c.metrics} for c in (a, b))
    rows = [{
        "Stat": f"{METRICS[k].label.capitalize()} ({METRICS[k].unit})",
        "Weight": max(m.weight for m in (ma.get(k), mb.get(k)) if m) * 100,
        f"{name_a} value": ma[k].raw if k in ma else None, f"{name_a} percentile": ma[k].percentile if k in ma else None,
        f"{name_b} value": mb[k].raw if k in mb else None, f"{name_b} percentile": mb[k].percentile if k in mb else None,
    } for k in METRICS if k in ma or k in mb]
    bar = {f"{n} percentile": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d")
           for n in (name_a, name_b)}
    st.dataframe(pd.DataFrame(rows).sort_values("Weight", ascending=False), hide_index=True, width="stretch",
                 column_config={"Weight": st.column_config.NumberColumn(format="%.0f%%"), **bar})
    st.caption("Values are as recorded. Percentiles compare with others in the role, after adjusting for league "
               "strength and sample size. Higher is always better, so a high percentile for fouls means few fouls.")


def how_it_was_made(state: AgentState) -> None:
    with st.expander("How this list was made", **remember("how-open", False)):
        names = ["Checks", "Weights", "Agent steps"]
        checks, weights, steps = st.tabs(names, **remember("how-tab", names[0], names))
        with checks:
            for c in state.shortlist.checks:
                icon = ":green[:material/check_circle:]" if c.passed else ":orange[:material/warning:]"
                st.markdown(f"{icon} **{c.name}**. {c.detail}.")
            st.dataframe(pd.DataFrame(state.shortlist.funnel, columns=["Filter", "Players left"]), hide_index=True)
        with weights:
            st.dataframe(pd.DataFrame([
                {"Stat": METRICS[m].label.capitalize(), "Weight": w * 100,
                 "Why": state.plan.because.get(m, "Club's usual weight for the position")}
                for m, w in sorted(state.plan.metric_weights.items(), key=lambda x: -x[1])]),
                hide_index=True, width="stretch", column_config={"Weight": st.column_config.NumberColumn(format="%.0f%%")})
        with steps:
            st.dataframe(pd.DataFrame([{"Stage": t.stage, "What happened": t.message, "Time (ms)": t.ms}
                                       for t in state.trace]), hide_index=True, width="stretch")


def edit_brief(state: AgentState) -> None:
    n, agent = state.need, get_agent()
    # Every change to the brief adds an answer, so a half-finished edit is kept until the brief moves on.
    draft = f"edit-{st.session_state.search_id}-{len(state.answers)}"
    feet = [None, "LEFT", "RIGHT"]
    with st.expander("Change the brief", **remember(f"{draft}-open", False)):
        st.caption("Leave a box empty for no limit. Nothing changes until you update the shortlist.")
        a, b, c = st.columns(3)
        role = a.selectbox("Role", list(ROLE_POSITIONS), **remember(f"{draft}-role", n.role, ROLE_POSITIONS))
        max_age = b.number_input("Oldest age", 15, 45, None, **remember(f"{draft}-age", n.max_age))
        max_wage = c.number_input("Highest weekly wage (€)", 100, 2_000_000, None, step=500,
                                  **remember(f"{draft}-wage", n.max_weekly_wage))
        months = a.number_input("Contract ends within (months)", 1, 72, None,
                                **remember(f"{draft}-months", n.max_contract_months))
        minutes = b.number_input("Minutes needed for a ranking", 0, 5000, None, step=90,
                                 **remember(f"{draft}-minutes", n.min_minutes))
        foot = c.selectbox("Preferred foot", feet, format_func=lambda x: x.capitalize() if x else "Either",
                           **remember(f"{draft}-foot", n.preferred_foot, feet))
        style = st.text_input("Playing style", **remember(f"{draft}-style", n.style or ""))
        if st.button("Update shortlist", type="primary", key="update-brief"):
            checked = check_request(style) if style.strip() else None
            need = n.model_copy(update={
                "role": role, "max_age": max_age, "max_weekly_wage": max_wage, "max_contract_months": months,
                "min_minutes": minutes, "preferred_foot": foot,
                "style": checked.text if checked and not checked.blocked else None})

            def revise(s: AgentState) -> AgentState:
                for notice in checked.notices if checked else []:
                    s.notice(notice)
                return agent.revise(s, need)
            change(revise)


# --------------------------------------------------------------------- pages


def ask_questions(state: AgentState) -> None:
    # Not a form: a form keeps what is typed in the browser, and loses it when the page is left.
    agent, given = get_agent(), {}
    with bot_turn("questions"):
        st.html('<div class="ss-who">ScoutSort</div>')
        st.markdown("Before I search, help me settle this." if len(state.questions) == 1
                    else f"Before I search, help me settle {len(state.questions)} things.")
        for q in state.questions:
            key = f"q-{st.session_state.search_id}-{state.rounds}-{q.field}"
            picked = st.pills(f"**{q.text}**", q.options, help=q.why, **remember(key, None, q.options))
            typed = st.text_input(q.text, placeholder="Or type your own answer", label_visibility="collapsed",
                                  **remember(key + "-own", ""))
            given[q.field] = typed or picked or ""
        go, skip, _ = st.columns([1, 1, 3])
        sent = go.button("Continue", type="primary", width="stretch", key="questions-continue")
        skipped = skip.button("Skip these", width="stretch", key="questions-skip",
                              help="I'll search without these limits and list what I assumed.")
    if sent or skipped:
        change(lambda s: agent.answer(s, {} if skipped else given))


def try_again(state: AgentState) -> None:
    """After a request the agent couldn't use: say why, show what works, and take another."""
    agent = get_agent()
    with bot_turn("retry"):
        st.html('<div class="ss-who">ScoutSort</div>')
        st.markdown(state.message)
        st.markdown("Type it again below. It helps to include the position, how they should play, and any limit on "
                    "age, wage or contract. Or start from an example:")
        example_buttons()
    if text := st.chat_input("For example: a striker under 25, strong, up to €10k a week"):  # pinned to the bottom
        change(lambda s: agent.retry(s, text))


def example_buttons() -> None:
    for i, (col, (label, text)) in enumerate(zip(st.columns(3), EXAMPLES.items())):
        col.button(label, help=text, on_click=begin, args=(text,), width="stretch", icon=EXAMPLE_ICONS[i],
                   key=f"example-{i}")


def show_results(state: AgentState) -> None:
    s, store, sid, agent = state.shortlist, get_store(), st.session_state.search_id, get_agent()
    decided = store.decisions_for(sid)
    st.subheader(brief_line(state))
    st.html(ui.plan_note(state.need.style, state.plan.approach, state.assumptions))
    passed = sum(c.passed for c in s.checks)
    st.html(ui.tiles([
        ("Ranked", len(s.ranked), "ok" if s.ranked else "warn"),
        ("Limited data", len(s.limited_data), ""),
        ("Just outside one limit", len(s.near_misses), ""),
        ("Checks passed", f"{passed} of {len(s.checks)}", "ok" if passed == len(s.checks) else "warn"),
    ]))
    refine(state)

    if s.ranked:
        st.subheader(f"Shortlist ({len(s.ranked)})")
        for c in s.ranked:
            player_card(c, decided)
    else:
        st.info("No player with enough minutes meets every limit. Look at the groups below, or loosen a limit in the brief.")
    if s.limited_data:
        st.subheader(f"Limited data ({len(s.limited_data)})")
        st.caption(f"They meet your limits but have played under {state.need.min_minutes} minutes, so they are not ranked. "
                   "Their scores are provisional.")
        for c in s.limited_data:
            player_card(c, decided)
    if s.unplayed:
        st.caption(f"{s.unplayed} more met your limits but haven't played this season, so there is nothing to judge them on.")
    if s.near_misses:
        st.subheader(f"Just outside one limit ({len(s.near_misses)})")
        st.caption("The list was short, so here are players who miss a single limit by a little.")
        for c in s.near_misses:
            player_card(c, decided)

    if s.ranked or s.limited_data or s.near_misses:
        comparison(state, s.ranked + s.limited_data + s.near_misses)
        st.markdown("**How confident are you in these reasons?**")
        stars = f"rating-{sid}"
        if stars not in st.session_state and (saved := store.rating(sid)):
            st.session_state[stars] = saved - 1
        st.feedback("stars", key=stars, on_change=save_rating, args=(sid,))
    how_it_was_made(state)
    for role in state.other_roles:
        st.button(f"You also mentioned a {role}. Search for one now", key=f"other-{role}",
                  on_click=begin, args=(f"We need a {role}.",))
    # Last on the page and sticky, so it stays at the bottom of the screen. A plain pinned chat field would
    # scroll the page to the bottom on every update and hide the shortlist.
    with st.container(key="chatbar"):
        if text := st.chat_input("Tell me what to change, for example: make it under 21"):
            change(lambda s: agent.follow_up(s, text))


def suggestions(n: Need) -> list[str]:
    """One-click changes worded the way the agent reads them, so even the built-in rules follow them."""
    out = [f"Make it under {n.max_age}" if n.max_age and n.max_age > 17 else "Make it under 23"]
    if n.max_weekly_wage:
        lower = max(500, round(n.max_weekly_wage * 0.75 / 500) * 500)
        if lower < n.max_weekly_wage:
            out.append(f"Up to €{lower:,} a week")
    else:
        out.append("Up to €10,000 a week")
    if (n.min_minutes or 0) < 900:
        out.append("At least 900 minutes")
    if not n.preferred_foot:
        out.append("Left-footed")
    return out[:4]


def refine(state: AgentState) -> None:
    """Change the search: type it, pick a suggestion, or edit the brief field by field."""
    agent = get_agent()
    with st.container(border=True, key="refine"):
        st.html('<div class="ss-section">Refine this search</div>'
                '<div class="ss-sub">Type a change in the box at the bottom of the page, or pick one here. '
                'Only what you mention changes.</div>')
        with st.container(horizontal=True, gap="small"):
            st.html('<span class="ss-try">Try</span>', width="content")
            for i, label in enumerate(suggestions(state.need)):
                if st.button(label, key=f"suggest-{i}", icon=":material/tune:"):
                    change(lambda s, t=label: agent.follow_up(s, t))
        edit_brief(state)


def closing(state: AgentState) -> str:
    """ScoutSort's last word once the list is ready, unless a newer message says more."""
    s = state.shortlist
    if state.phase is not Phase.DONE or s is None or state.message:
        return ""
    found = f"{len(s.ranked)} ranked" + (f", {len(s.limited_data)} with limited data" if s.limited_data else "") + (
        f" and {len(s.near_misses)} just outside one limit" if s.near_misses else "")
    return (f"Your shortlist is ready: {found}. Mark each player below, or tell me what to change, "
            "for example “make it under 21”.")


def search_page() -> None:
    state, job = current_search()
    with st.sidebar:
        saved = shortlist_length()
        size = st.number_input("Shortlist length", 3, 20, saved, help="Applies to your next search.")
        if size != saved:
            get_store().set_setting("shortlist_length", str(size))
        if state:
            st.button("New search", on_click=reset, width="stretch", icon=":material/add:")
        earlier = [r for r in get_store().recent_searches() if r["id"] != st.session_state.get("search_id")]
        if earlier:
            st.caption("Earlier searches")
            for r in earlier:
                when = datetime.fromisoformat(r["created_at"])
                st.button(f"{r['role'].capitalize()}, {when:%d %b %H:%M}", key=f"open-{r['id']}", type="tertiary",
                          on_click=open_search, args=(r["id"],), icon=":material/history:")

    if state is None:
        st.html(ui.hero())
        st.html(ui.hints())
        st.html('<div class="ss-label">Or start from an example</div>')
        example_buttons()
        if text := st.chat_input("Describe the player you need, e.g. a centre-back under 26, strong in duels, "
                                 "up to €10k a week"):  # pinned to the bottom
            begin(text)
            st.rerun()
        return

    st.html(ui.page_head("Find a player"))
    st.html(ui.conversation(state.as_typed or state.request, state.answers, state.notices, closing(state)))

    if state.phase is Phase.READY and not job:
        job = run_search(state)
    if job and not job.inline:
        with bot_turn("working"):
            watch(job)
        st.rerun()

    if state.phase is Phase.DECLINED:
        try_again(state)
    elif state.message:
        with bot_turn("message"):
            st.html('<div class="ss-who">ScoutSort</div>')
            st.markdown(state.message)
    if state.phase is Phase.NEEDS_ANSWERS:
        ask_questions(state)
        if text := st.chat_input("Typed the wrong thing? Enter a new request here"):  # pinned to the bottom
            begin(text)
            st.rerun()
    elif state.phase is Phase.DONE:
        show_results(state)


def save_decision_tab() -> None:
    get_store().set_view("decisions-tab", st.session_state["decisions-tab"].rsplit(" (", 1)[0])


def decisions_page() -> None:
    st.html(ui.page_head("Decisions and watchlist", "Every player you have marked on a shortlist, newest first."))
    rows = get_store().all_decisions()
    if not rows:
        st.html(ui.empty_state("No decisions yet",
                               "Mark players Selected, Watchlist or Not selected on a shortlist and they appear here."))
        st.page_link(PAGES["search"], label="Start a search", icon=":material/search:")
        return

    players = {p.id: p for p in load_dataset().players}
    items = [{
        "decision": r["decision"], "name": p.name, "age": p.age, "positions": ", ".join(p.positions), "team": p.team,
        "league": p.league, "wage": wage(p.weekly_wage), "contract": f"{p.contract_end:%b %Y}", "note": r["note"] or "",
        "search": r["role"] or "", "when": datetime.fromisoformat(r["decided_at"]).strftime("%d %b %Y, %H:%M"),
    } for r in rows if (p := players.get(r["player_id"]))]

    st.html(ui.tiles([
        ("Selected", sum(i["decision"] == Decision.SELECTED.value for i in items), "ok"),
        ("Watchlist", sum(i["decision"] == Decision.WATCH.value for i in items), ""),
        ("Not selected", sum(i["decision"] == Decision.REJECTED.value for i in items), ""),
        ("Searches", len({r["search_id"] for r in rows}), ""),
    ]))

    find, roles = st.columns([3, 2], vertical_alignment="bottom")
    text = find.text_input("Find a player", placeholder="Name, team, league or note", **remember("decisions-find", "")).strip().lower()
    searches = sorted({i["search"] for i in items if i["search"]})
    chosen = roles.multiselect("Search", searches, placeholder="All searches",
                               **remember("decisions-role", [], searches))
    shown = [i for i in items if (not text or text in " ".join(str(i[k]) for k in ("name", "team", "league", "note")).lower())
             and (not chosen or i["search"] in chosen)]

    labels = {f"{d.value} ({sum(i['decision'] == d.value for i in shown)})": d.value for d in Decision}
    # The count in a label changes, so the open tab is remembered by its decision.
    opened = get_store().get_view("decisions-tab", Decision.SELECTED.value)
    st.session_state["decisions-tab"] = next(label for label, value in labels.items() if value == opened)
    tabs = st.tabs(list(labels), key="decisions-tab", on_change=save_decision_tab)
    for tab, decision in zip(tabs, Decision):
        group = [i for i in shown if i["decision"] == decision.value]
        with tab:
            if not group:
                st.html(ui.empty_state(f"No players marked {decision.value}",
                                       "Nothing matches the filters." if text or chosen else
                                       "Players you mark this way on a shortlist appear here."))
                continue
            st.html(ui.decision_cards(group))
            table = pd.DataFrame([{
                "Player": i["name"], "Age": i["age"], "Position": i["positions"], "Team": i["team"],
                "League": i["league"], "Wage": i["wage"], "Contract end": i["contract"], "Search": i["search"],
                "Note": i["note"], "Decided": i["when"]} for i in group])
            with st.expander("Show as a table", **remember(f"table-{decision.name}", False)):
                st.dataframe(table, hide_index=True, width="stretch")
            st.download_button("Download as CSV", table.to_csv(index=False),
                               f"{decision.value.lower().replace(' ', '-')}.csv", "text/csv",
                               key=f"csv-{decision.name}", icon=":material/download:")


# Two groups only: leagues the scout covers and the rest. Checked for colour-blind separation and contrast.
COVERED, NEW = "#00998a", "#6a4ce2"


def league_chart(usual: list[str]) -> None:
    """Players taken forward (Selected or Watchlist) per league, so the spread beyond usual leagues shows."""
    rows = [r for r in get_store().all_decisions() if r["decision"] in (Decision.SELECTED.value, Decision.WATCH.value)]
    data = load_dataset()
    league_of = {p.id: p.league for p in data.players}
    counts = {league: {"Selected": 0, "Watchlist": 0} for league in data.leagues}
    for r in rows:
        if league := league_of.get(r["player_id"]):
            counts[league][r["decision"]] += 1
    frame = pd.DataFrame([{
        "League": league, "Players": c["Selected"] + c["Watchlist"], "Selected": c["Selected"],
        "Watchlist": c["Watchlist"], "Group": "Leagues you cover" if league in usual else "Other leagues",
    } for league, c in counts.items()])

    st.html('<div class="ss-section">Players taken forward, by league</div>'
            '<div class="ss-sub">Selected or on the watchlist. Leagues are listed strongest first.</div>')
    if not rows:
        st.caption("No players taken forward yet.")
        return
    order = list(data.leagues)
    base = alt.Chart(frame).encode(
        y=alt.Y("League:N", sort=order, title=None, axis=alt.Axis(labelColor="#1f2d33", ticks=False, domain=False)),
        x=alt.X("Players:Q", title=None, axis=alt.Axis(tickMinStep=1, format="d", gridColor="#edf3f3",
                                                         labelColor="#5b7472", domain=False, ticks=False)),
        tooltip=["League", "Group", "Players", "Selected", "Watchlist"],
    )
    bars = base.mark_bar(height=16, cornerRadiusEnd=4).encode(
        color=alt.Color("Group:N", scale=alt.Scale(domain=["Leagues you cover", "Other leagues"], range=[COVERED, NEW]),
                        legend=alt.Legend(orient="top", title=None, labelColor="#1f2d33", symbolType="square")))
    labels = base.mark_text(align="left", dx=6, color="#1f2d33", fontSize=12).encode(
        text="Players:Q")
    st.altair_chart((bars + labels).properties(height=40 * len(order) + 30).configure_view(stroke=None),
                    width="stretch")


def measures_page() -> None:
    st.html(ui.page_head("Measures", "How the tool is doing against the targets in the brief."))
    store, leagues = get_store(), list(load_dataset().leagues)
    saved = json.loads(store.get_setting("usual_leagues", json.dumps(leagues[:2])))
    got = store.measures(saved)
    rows = [  # short label for the card, full label for the table
        ("Time to a shortlist", "From a new request to a finished list", "minutes_to_shortlist",
         lambda v: f"{v:.1f} min", "or less", ("search", "searches")),
        ("Taken forward", "Listed players you selected or put on the watchlist", "share_taken_forward",
         lambda v: f"{v:.0%}", "or more", ("player shown", "players shown")),
        ("From new leagues", "Of those, players from leagues you don't cover", "share_outside_usual_leagues",
         lambda v: f"{v:.0%}", "or more", ("player taken forward", "players taken forward")),
        ("Confidence in reasons", "Your star rating of the reasons, out of 5", "confidence",
         lambda v: f"{v:.1f} / 5", "or more", ("rating", "ratings")),
    ]
    cards, table = [], []
    for short, label, key, fmt, direction, units in rows:
        value, n = got[key]
        unit = units[0] if n == 1 else units[1]
        target = TARGETS[key]
        met = None if value is None else (value <= target if direction == "or less" else value >= target)
        progress = 0.0 if value is None else (
            (1.0 if value <= target else target / value) if direction == "or less" else value / target)
        cards.append({"label": short, "value": None if value is None else fmt(value),
                      "target": f"{fmt(target)} {direction}", "met": met, "progress": progress,
                      "based_on": f"{n} {unit}", "help": label})
        table.append({"Measure": label, "Result": "No data yet" if value is None else fmt(value),
                      "Target": f"{fmt(target)} {direction}",
                      "Status": "" if met is None else "Met" if met else "Not met", "Based on": f"{n} {unit}"})
    st.html(ui.measure_cards(cards))

    chart, setting = st.columns([3, 2], gap="large")
    with setting, st.container(border=True):
        st.html('<div class="ss-section">Leagues you already cover</div>'
                '<div class="ss-sub">Players from any other league count towards “From new leagues”.</div>')
        usual = st.multiselect("Leagues you already cover", leagues, saved, label_visibility="collapsed")
        if usual != saved:
            store.set_setting("usual_leagues", json.dumps(usual))
            st.rerun()
    with chart:
        league_chart(usual)

    with st.expander("All measures as a table", **remember("measures-table", False)):
        st.dataframe(pd.DataFrame(table), hide_index=True, width="stretch")
        st.caption("The brief's remaining measure, the share of signed players the tool had found, needs signing "
                   "records that the data doesn't have.")


if "restored" not in st.session_state:  # a new session: first visit, refresh, or the app was restarted
    st.session_state.restored = True
    st.session_state.search_id = get_store().get_setting("open_search", "")

PAGES = {
    "search": st.Page(search_page, title="Search", icon=":material/search:", default=True),
    "decisions": st.Page(decisions_page, title="Decisions", icon=":material/fact_check:", url_path="decisions"),
    "measures": st.Page(measures_page, title="Measures", icon=":material/monitoring:", url_path="measures"),
}
page = st.navigation(list(PAGES.values()))
page.run()
with st.sidebar:  # after the page, so it sits below the page's own sidebar controls
    engine = get_agent().engine
    st.html(ui.engine_status(not isinstance(engine, RuleEngine), engine.name))
