"""Look of the web page: one style sheet and small HTML builders.

Every value that comes from the data or a model goes through `esc`, so a name or a
reason can never add markup to the page.
"""

from __future__ import annotations

import re
from html import escape

from .config import SKIPPED
from .models import METRICS, Answer, Candidate, Comparison, HeadToHead

CSS = """
<style>
[data-testid="stMainBlockContainer"] { padding-top: 2.5rem; max-width: 1180px; }
[data-testid="stSidebarNav"] { padding-top: .25rem; }

/* page heading */
.ss-head h1 { font-size: 2rem; font-weight: 700; margin: 0 0 .15rem; padding: 0; color: #12312f; }
.ss-head p { color: #5b7472; margin: 0 0 .5rem; }

/* start page banner */
.ss-hero {
  position: relative; overflow: hidden; border-radius: 18px; padding: 2.4rem 2.4rem 2rem; color: #fff;
  background:
    radial-gradient(circle at 88% 50%, transparent 74px, rgba(255,255,255,.13) 75px, rgba(255,255,255,.13) 77px, transparent 78px),
    linear-gradient(90deg, transparent calc(88% - 1px), rgba(255,255,255,.13) calc(88% - 1px), rgba(255,255,255,.13) calc(88% + 1px), transparent calc(88% + 1px)),
    linear-gradient(135deg, #0b4b46 0%, #12766f 55%, #1a9a8d 100%);
}
.ss-hero .ss-eyebrow { color: #a9e6dd; }
.ss-hero h1 { color: #fff; font-size: 2.4rem; font-weight: 700; margin: .3rem 0 .5rem; padding: 0; }
.ss-hero p { max-width: 640px; font-size: 1.05rem; line-height: 1.55; color: #e3f4f1; margin: 0; }
.ss-steps { display: flex; flex-wrap: wrap; gap: .6rem; margin-top: 1.6rem; }
.ss-step { display: flex; align-items: center; gap: .55rem; padding: .45rem .85rem .45rem .45rem; border-radius: 999px;
  background: rgba(255,255,255,.12); font-size: .9rem; color: #f2fbfa; }
.ss-step b { display: grid; place-items: center; width: 1.6rem; height: 1.6rem; border-radius: 50%;
  background: #fff; color: #0f5f59; font-size: .8rem; }
.ss-eyebrow { text-transform: uppercase; letter-spacing: .08em; font-size: .75rem; font-weight: 600; color: #14877f; }
.ss-label { font-weight: 600; color: #12312f; margin: 1.6rem 0 .1rem; }

/* example buttons as cards */
[class*="st-key-example-"] button { min-height: 4.2rem; border-radius: 12px; border-color: #d6e6e4;
  justify-content: flex-start; padding-left: 1.1rem; font-weight: 600; }
[class*="st-key-example-"] button:hover { border-color: #14877f; background: #f1f8f7; }

/* the plan, under the brief */
.ss-plan { border-left: 3px solid #14877f; background: #f4f9f9; border-radius: 0 10px 10px 0;
  padding: .8rem 1.1rem; margin: .2rem 0 .9rem; color: #1f2d33; line-height: 1.55; }
.ss-plan .ss-chip { margin: 0 .3rem .45rem 0; }
.ss-plan ul { margin: .45rem 0 0; padding-left: 1.1rem; color: #5b7472; font-size: .88rem; }
.ss-chip { display: inline-block; padding: .15rem .6rem; border-radius: 999px; background: #dff0ee;
  color: #0f5f59; font-size: .82rem; font-weight: 600; }

/* summary tiles */
.ss-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .75rem; margin: .4rem 0 1rem; }
.ss-tile { border: 1px solid #e0ebea; border-radius: 12px; padding: .8rem 1rem; background: #fff; }
.ss-tile span { display: block; font-size: .8rem; color: #5b7472; }
.ss-tile b { font-size: 1.6rem; color: #12312f; }
.ss-tile.ok b { color: #14877f; }
.ss-tile.warn b { color: #b45f06; }

/* player cards */
[class*="st-key-card-"] { background: #fff; border-color: #e0ebea !important; border-radius: 14px !important;
  transition: box-shadow .15s ease, border-color .15s ease; }
[class*="st-key-card-"]:hover { box-shadow: 0 6px 22px rgba(18, 49, 47, .08); border-color: #c9dfdc !important; }
[class*="st-key-card-selected-"] { border-left: 4px solid #14877f !important; }
[class*="st-key-card-watchlist-"] { border-left: 4px solid #d99a2b !important; }
[class*="st-key-card-not-selected-"] { opacity: .72; }

.ss-score { text-align: center; }
.ss-rank { display: inline-block; font-size: .78rem; font-weight: 700; color: #0f5f59; background: #dff0ee;
  border-radius: 999px; padding: .05rem .55rem; margin-bottom: .45rem; }
.ss-rank.prov { color: #5b7472; background: #edf1f1; }
.ss-ring { --c: #14877f; width: 70px; height: 70px; margin: 0 auto; border-radius: 50%; display: grid; place-items: center;
  background: conic-gradient(var(--c) calc(var(--p) * 1%), #e4eeed 0); }
.ss-ring.prov { --c: #9fb3b1; }
.ss-ring span { width: 56px; height: 56px; border-radius: 50%; background: #fff; display: grid; place-items: center;
  font-size: 1.35rem; font-weight: 700; color: #12312f; }
.ss-level { font-size: .72rem; color: #5b7472; margin-top: .4rem; line-height: 1.3; }

.ss-name { font-size: 1.12rem; font-weight: 700; color: #12312f; }
.ss-name small { font-weight: 400; color: #5b7472; font-size: .92rem; margin-left: .35rem; }
.ss-meta { font-size: .84rem; color: #5b7472; margin: .1rem 0 .55rem; }
.ss-reason { color: #1f2d33; line-height: 1.55; margin-bottom: .7rem; }
.ss-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: .55rem 1.1rem; margin-bottom: .35rem; }
.ss-stat div { display: flex; justify-content: space-between; align-items: baseline; gap: .5rem; font-size: .76rem;
  color: #5b7472; white-space: nowrap; }
.ss-stat div b { color: #1f2d33; font-weight: 600; overflow: hidden; text-overflow: ellipsis; }
.ss-stat small { display: block; font-size: .72rem; color: #5b7472; margin-top: .2rem; }
.ss-bar { height: 6px; border-radius: 999px; background: #e4eeed; margin-top: .25rem; overflow: hidden; }
.ss-bar i { display: block; height: 100%; border-radius: 999px; background: linear-gradient(90deg, #6cc5b9, #14877f); }

/* comparing two players */
.ss-vs { border: 1px solid #e0ebea; border-radius: 14px; background: #fff; padding: 1.1rem 1.2rem; margin: .3rem 0 .8rem; }
.ss-vs-row { display: grid; grid-template-columns: 1fr minmax(120px, 170px) 1fr; gap: 1rem; align-items: center; }
.ss-vs-row + .ss-vs-row { margin-top: .7rem; }
.ss-vs-who { text-align: center; }
.ss-vs-who .ss-name { margin-top: .4rem; overflow-wrap: anywhere; }
.ss-vs-mid { text-align: center; font-size: .82rem; color: #1f2d33; line-height: 1.3; }
.ss-vs-mid small { display: block; color: #5b7472; font-size: .72rem; }
.ss-vs-side { display: flex; align-items: center; gap: .6rem; font-size: .85rem; color: #5b7472; }
.ss-vs-side.left { flex-direction: row-reverse; }
.ss-vs-side .ss-bar { flex: 1; margin: 0; }
.ss-vs-side.left .ss-bar i { margin-left: auto; }
.ss-vs-side .ss-bar i { background: #b5c7c5; }
.ss-vs-side.best .ss-bar i { background: #14877f; }
.ss-vs-side.best b { color: #0f5f59; }
.ss-vs-side b { min-width: 2.2rem; text-align: center; font-weight: 600; }
.ss-ai { border-left: 3px solid #14877f; background: #f4f9f9; border-radius: 0 10px 10px 0; padding: .9rem 1.1rem;
  margin: .2rem 0 .9rem; color: #1f2d33; line-height: 1.55; }
.ss-ai-verdict { font-size: 1.05rem; font-weight: 600; color: #12312f; }
.ss-ai-cases { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: .8rem 1.4rem; margin: .7rem 0; }
.ss-ai h4 { font-size: .85rem; font-weight: 700; color: #0f5f59; margin: 0 0 .1rem; padding: 0; }
.ss-ai p { margin: 0 0 .6rem; }
.ss-ai p:last-of-type { margin-bottom: 0; }
.ss-ai small { display: block; color: #5b7472; margin-top: .6rem; }

/* conversation */
.ss-thread { display: flex; flex-direction: column; gap: .85rem; margin: .4rem 0 .9rem; }
.ss-msg { display: flex; gap: 1rem; align-items: flex-start; max-width: 82%; }
.ss-msg.user { align-self: flex-end; flex-direction: row-reverse; gap: .7rem; }
.ss-av { flex: none; width: 32px; height: 32px; border-radius: 50%; display: grid; place-items: center;
  font-size: .7rem; font-weight: 700; letter-spacing: .02em; }
.ss-av.bot { background: #0e2f2c; color: #6fd6c8; }
.ss-av.user { background: #dff0ee; color: #0f5f59; }
.ss-bubble { padding: .7rem 1rem; line-height: 1.5; overflow-wrap: anywhere; }
.user .ss-bubble { background: #14877f; color: #fff; border-radius: 16px 4px 16px 16px;
  box-shadow: 0 2px 8px rgba(20, 135, 127, .18); }
.bot .ss-bubble, [class*="st-key-bot-"] { background: #fff; color: #1f2d33; border: 1px solid #e0ebea;
  border-radius: 4px 16px 16px 16px; box-shadow: 0 2px 10px rgba(18, 49, 47, .05); }
[class*="st-key-bot-"] { padding: .9rem 1.1rem 1rem; }
.ss-who { font-size: .72rem; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; color: #14877f;
  margin-bottom: .15rem; }
.user .ss-who { color: #bdeee7; text-align: right; }
.ss-qa + .ss-qa { margin-top: .45rem; }
.ss-qa span { display: block; font-size: .78rem; color: #c8eee9; }
.ss-qa b { font-weight: 600; }
.ss-qa b.skip { font-weight: 400; font-style: italic; color: #d4f1ed; }
.bot .ss-bubble.note { background: #fffaf0; border-color: #f2dfb5; }
.ss-note { display: flex; gap: .5rem; font-size: .9rem; }
.ss-note + .ss-note { margin-top: .4rem; }
.ss-note i { flex: none; width: .45rem; height: .45rem; border-radius: 50%; background: #d99a2b; margin-top: .5rem; }
.ss-event { align-self: center; font-size: .78rem; color: #5b7472; background: #edf3f3; border-radius: 999px;
  padding: .25rem .8rem; }
/* chat field */
[data-testid="stChatInput"] > div { background: #fff; border: 1.5px solid #cfe2df; border-radius: 18px;
  box-shadow: 0 6px 24px rgba(18, 49, 47, .08); transition: border-color .15s ease, box-shadow .15s ease; }
[data-testid="stChatInput"] > div:hover { border-color: #9fcfc8; }
[data-testid="stChatInput"] > div:focus-within { border-color: #14877f;
  box-shadow: 0 0 0 4px rgba(20, 135, 127, .14), 0 6px 24px rgba(18, 49, 47, .08); }
[data-testid="stChatInputTextArea"] { font-size: 1rem; color: #12312f; }
[data-testid="stChatInputTextArea"]::placeholder { color: #8aa3a1; }
[data-testid="stChatInputSubmitButton"] { background: #14877f !important; color: #fff !important; border-radius: 12px;
  transition: background .15s ease, transform .1s ease; }
[data-testid="stChatInputSubmitButton"]:hover:not(:disabled) { background: #0f6d66 !important; transform: translateY(-1px); }
[data-testid="stChatInputSubmitButton"]:disabled { background: #e4eeed !important; color: #9fb3b1 !important; }

/* the chat field pinned to the bottom of the page */
/* (the wrapper Streamlit puts round the container is what has to stick) */
[data-testid="stLayoutWrapper"]:has(> .st-key-chatbar), .st-key-chatbar:not([data-testid="stLayoutWrapper"] > *) {
  position: sticky; bottom: 0; z-index: 50; }
.st-key-chatbar { padding: 1rem 0 1.3rem; background: linear-gradient(180deg, rgba(255,255,255,0) 0%, #fff 30%); }
[data-testid="stBottomBlockContainer"] { padding-top: .9rem; padding-bottom: 1.4rem;
  background: linear-gradient(180deg, rgba(255,255,255,0) 0%, #fff 32%); }
.ss-hints { display: flex; flex-wrap: wrap; align-items: center; gap: .4rem; margin: 1rem 0 0;
  font-size: .8rem; color: #5b7472; }
.ss-hints b { font-weight: 600; color: #0f5f59; background: #eef7f6; border: 1px solid #d6e9e6; border-radius: 999px;
  padding: .1rem .6rem; }

/* refine card on the results */
.st-key-refine { background: linear-gradient(180deg, #f5fbfa 0%, #fff 100%); border-color: #d6e9e6 !important;
  border-radius: 16px !important; }
[class*="st-key-suggest-"] button { border-radius: 999px; min-height: 2rem; padding: .1rem .85rem; font-size: .85rem;
  border-color: #cfe2df; background: #fff; color: #0f5f59; }
[class*="st-key-suggest-"] button:hover { border-color: #14877f; background: #e9f5f3; color: #0b4b46; }
.ss-try { font-size: .78rem; color: #5b7472; align-self: center; }

/* decisions */
.ss-dgrid { display: grid; grid-template-columns: repeat(auto-fill, minmax(270px, 1fr)); gap: .85rem; margin: .6rem 0 1rem; }
.ss-dcard { border: 1px solid #e0ebea; border-left: 4px solid #9fb3b1; border-radius: 12px; padding: .85rem 1rem;
  background: #fff; display: flex; flex-direction: column; gap: .3rem; }
.ss-dcard.selected { border-left-color: #14877f; }
.ss-dcard.watchlist { border-left-color: #d99a2b; }
.ss-dcard .ss-name { font-size: 1.02rem; }
.ss-dfacts { display: flex; flex-wrap: wrap; gap: .3rem; margin: .15rem 0; }
.ss-dfacts span { font-size: .76rem; background: #f1f6f6; color: #1f2d33; border-radius: 6px; padding: .1rem .45rem; }
.ss-dnote { font-size: .86rem; color: #1f2d33; background: #fbf8ef; border-radius: 8px; padding: .4rem .6rem; }
.ss-dnote.empty { background: none; padding: 0; color: #8aa3a1; font-style: italic; }
.ss-dwhen { font-size: .74rem; color: #5b7472; margin-top: auto; padding-top: .25rem; }
.ss-empty { border: 1px dashed #c9dfdc; border-radius: 14px; padding: 2rem; text-align: center; background: #f8fbfb; }
.ss-empty b { display: block; font-size: 1.1rem; color: #12312f; margin-bottom: .3rem; }
.ss-empty span { color: #5b7472; }

/* measures */
.ss-mgrid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: .85rem; margin: .4rem 0 1.2rem; }
.ss-mcard { border: 1px solid #e0ebea; border-radius: 14px; padding: 1rem 1.1rem; background: #fff;
  display: flex; flex-direction: column; gap: .35rem; }
.ss-mcard .ss-mtop { display: flex; justify-content: space-between; align-items: center; gap: .5rem; }
.ss-mcard .ss-mlabel { font-size: .85rem; font-weight: 600; color: #1f2d33; }
.ss-mvalue { font-size: 1.9rem; font-weight: 700; color: #12312f; line-height: 1.15; }
.ss-mvalue.none { font-size: 1.1rem; font-weight: 600; color: #8aa3a1; padding: .45rem 0; }
.ss-mtarget { font-size: .8rem; color: #5b7472; }
.ss-mbar { height: 6px; border-radius: 999px; background: #e4eeed; overflow: hidden; }
.ss-mbar i { display: block; height: 100%; border-radius: 999px; background: #14877f; }
.ss-mcard.miss .ss-mbar i { background: #c2410c; }
.ss-mbased { font-size: .74rem; color: #8aa3a1; }
.ss-pill { font-size: .72rem; font-weight: 700; border-radius: 999px; padding: .12rem .55rem; white-space: nowrap; }
.ss-pill.met { background: #dff3ee; color: #0b6b5f; }
.ss-pill.miss { background: #fde8e0; color: #9a3412; }
.ss-pill.none { background: #edf1f1; color: #5b7472; }
.ss-section { font-weight: 700; color: #12312f; font-size: 1.05rem; margin: .4rem 0 .1rem; }
.ss-sub { color: #5b7472; font-size: .86rem; margin-bottom: .3rem; }

/* sidebar */
.ss-engine { display: flex; gap: .55rem; align-items: flex-start; font-size: .82rem; line-height: 1.4;
  padding: .65rem .75rem; border-radius: 10px; background: rgba(255,255,255,.06); color: #cfe3e1; }
.ss-engine i { flex: none; width: .55rem; height: .55rem; border-radius: 50%; margin-top: .35rem; background: #4fd1c1;
  box-shadow: 0 0 0 3px rgba(79,209,193,.2); }
.ss-engine.off i { background: #f0b44c; box-shadow: 0 0 0 3px rgba(240,180,76,.2); }
.ss-foot { font-size: .75rem; color: #8fb0ad; margin-top: .6rem; }
</style>
"""


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def page_head(title: str, subtitle: str = "") -> str:
    return f'<div class="ss-head"><h1>{esc(title)}</h1>{f"<p>{esc(subtitle)}</p>" if subtitle else ""}</div>'


def hero() -> str:
    steps = ["Describe who you need", "Answer a few questions", "Review a ranked shortlist", "You decide"]
    return (
        '<div class="ss-hero"><div class="ss-eyebrow">ScoutSort</div><h1>Find your next player</h1>'
        "<p>Describe who you need in your own words. I'll ask about anything unclear, then suggest players "
        "with reasons. You decide who makes the list.</p><div class=\"ss-steps\">"
        + "".join(f'<div class="ss-step"><b>{i}</b>{esc(s)}</div>' for i, s in enumerate(steps, 1))
        + "</div></div>"
    )


def hints() -> str:
    things = ["position", "playing style", "age limit", "weekly wage", "contract end", "preferred foot"]
    return '<div class="ss-hints"><span>Type in the box below. It helps to mention</span>' + "".join(f"<b>{t}</b>" for t in things) + "</div>"


def plan_note(style: str | None, approach: str, assumptions: list[str]) -> str:
    chip = f'<span class="ss-chip">Style: {esc(style)}</span><br>' if style else ""
    assumed = "".join(f"<li>Assumed: {esc(a)}</li>" for a in assumptions)
    return f'<div class="ss-plan">{chip}{esc(approach)}{f"<ul>{assumed}</ul>" if assumed else ""}</div>'


def tiles(items: list[tuple[str, object, str]]) -> str:
    """(label, value, tone) where tone is "", "ok" or "warn"."""
    return '<div class="ss-tiles">' + "".join(
        f'<div class="ss-tile {tone}"><span>{esc(label)}</span><b>{esc(value)}</b></div>'
        for label, value, tone in items) + "</div>"


def score_badge(c: Candidate, level: bool = True) -> str:
    provisional = c.rank is None
    tip = "Fit out of 100: 85% stats, 15% position." + (" Provisional, because of the few minutes played."
                                                         if provisional else "")
    rank = '<span class="ss-rank prov">Not ranked</span>' if provisional else f'<span class="ss-rank">#{c.rank}</span>'
    note = '<div class="ss-level">Level with the player above</div>' if level and c.level_with_previous else ""
    score = max(0, min(100, round(c.score)))
    return (f'<div class="ss-score" title="{esc(tip)}">{rank}'
            f'<div class="ss-ring{" prov" if provisional else ""}" style="--p:{score}"><span>{score}</span></div>'
            f"{note}</div>")


def player_body(c: Candidate, wage: str, top: int = 3) -> str:
    p = c.player
    others = [x for x in p.positions if x != p.primary_position]
    position = p.primary_position + (f" ({', '.join(others)})" if others else "")
    meta = " · ".join([p.team, p.league, f"{p.minutes:,} minutes", wage, f"Contract to {p.contract_end:%b %Y}"])
    stats = ""
    for m in sorted(c.metrics, key=lambda m: -m.weight)[:top]:
        metric = METRICS[m.metric]
        value = f"{m.raw:g}%" if metric.unit == "%" else f"{m.raw:g} {metric.unit}"
        stats += (f'<div class="ss-stat"><div><b>{esc(metric.label.capitalize())}</b>'
                  f"<span>{ordinal(m.percentile)} pct</span></div>"
                  f'<div class="ss-bar"><i style="width:{m.percentile}%"></i></div>'
                  f"<small>{esc(value)}</small></div>")
    return (f'<div class="ss-name">{esc(p.name)}<small>{p.age} · {esc(position)}</small></div>'
            f'<div class="ss-meta">{esc(meta)}</div>'
            f'<div class="ss-reason">{esc(c.reason)}</div>'
            + (f'<div class="ss-stats" title="Top weighted stats: value, then percentile against peers">{stats}</div>'
               if stats else ""))


def head_to_head(a: Candidate, b: Candidate, result: HeadToHead) -> str:
    """Both fit scores, then every category with the stronger side coloured."""
    middle = {"A": f"{a.player.name} fits better", "B": f"{b.player.name} fits better",
              "level": "Level: too close to separate", "too_early": "Too early to call: few minutes played"}

    def who(c: Candidate) -> str:
        return f'<div class="ss-vs-who">{score_badge(c, level=False)}<div class="ss-name">{esc(c.player.name)}</div></div>'

    def side(score: float | None, place: str, best: bool) -> str:
        shown = "n/a" if score is None else f"{score:.0f}"
        return (f'<div class="ss-vs-side {place}{" best" if best else ""}"><b>{shown}</b>'
                f'<div class="ss-bar"><i style="width:{score or 0:.0f}%"></i></div></div>')

    rows = "".join(
        f'<div class="ss-vs-row">{side(s.a, "left", s.stronger == "A")}'
        f'<div class="ss-vs-mid">{esc(s.category)}<small>{s.share}% of the stats score</small></div>'
        f'{side(s.b, "right", s.stronger == "B")}</div>' for s in result.categories)
    return (f'<div class="ss-vs"><div class="ss-vs-row">{who(a)}'
            f'<div class="ss-vs-mid"><b>{esc(middle[result.leans_to])}</b></div>{who(b)}</div>{rows}</div>')


def comparison_note(comparison: Comparison, a: Candidate, b: Candidate) -> str:
    """The skill's answer. The model only knows Player A and Player B, so the names go in here.

    `a` and `b` are in the order on screen, which may be the other way round from when it was written.
    """
    note = comparison.note
    letters = {comparison.a: "A", comparison.b: "B"}
    names = {letters[c.player.id]: c.player.name for c in (a, b)}

    def say(text: str) -> str:
        # In one pass, so a name that happens to contain "Player B" isn't replaced again.
        return esc(re.sub(r"\bplayer ([AB])\b", lambda m: names[m[1].upper()], text, flags=re.I))

    cases = {"A": note.case_for_a, "B": note.case_for_b}
    shown = "".join(f"<div><h4>The case for {esc(c.player.name)}</h4>{say(cases[letters[c.player.id]])}</div>" for c in (a, b))
    plain = "<small>Written by the built-in rules, not by Claude.</small>" if comparison.plain else ""
    return (f'<div class="ss-ai"><div class="ss-ai-verdict">{say(note.verdict)}</div>'
            f'<div class="ss-ai-cases">{shown}</div>'
            f"<h4>Suggestion</h4><p>{say(note.suggestion)}</p>"
            f"<h4>Check first</h4><p>{say(note.check_first)}</p>{plain}</div>")


def avatar(who: str) -> str:
    return f'<div class="ss-av {who}">{"SS" if who == "bot" else "You"}</div>'


def _msg(who: str, body: str, extra: str = "") -> str:
    label = '<div class="ss-who">ScoutSort</div>' if who == "bot" else ""
    return f'<div class="ss-msg {who}">{avatar(who)}<div class="ss-bubble {extra}">{label}{body}</div></div>'


def conversation(request: str, answers: list[Answer], notices: list[str], closing: str = "") -> str:
    """The search so far as chat bubbles: the scout on the right, ScoutSort on the left.

    Answers to one round of questions share a bubble. A change made in the brief form shows as a
    small line in the middle, because it wasn't typed.
    """
    parts = [_msg("user", esc(request))]
    round_: list[Answer] = []

    def close_round() -> None:
        if round_:
            parts.append(_msg("user", "".join(
                f'<div class="ss-qa"><span>{esc(a.question)}</span>'
                + ('<b class="skip">Skipped</b>' if a.answer == SKIPPED else f"<b>{esc(a.answer)}</b>") + "</div>"
                for a in round_)))
            round_.clear()

    for a in answers:
        if a.field == "follow_up":
            close_round()
            parts.append(_msg("user", esc(a.answer)))
        elif a.question.startswith("You changed"):
            close_round()
            parts.append(f'<div class="ss-event">{esc(a.question)} {esc(a.answer)}</div>')
        else:
            round_.append(a)
    close_round()
    if notices:
        parts.append(_msg("bot", "".join(f'<div class="ss-note"><i></i><span>{esc(n)}</span></div>' for n in notices),
                          "note"))
    if closing:
        parts.append(_msg("bot", esc(closing)))
    return '<div class="ss-thread">' + "".join(parts) + "</div>"


def decision_cards(items: list[dict]) -> str:
    """Each item: decision, name, age, positions, team, league, wage, contract, note, search, when."""
    cards = []
    for d in items:
        tone = d["decision"].lower().replace(" ", "-")
        note = (f'<div class="ss-dnote">“{esc(d["note"])}”</div>' if d["note"]
                else '<div class="ss-dnote empty">No note</div>')
        facts = "".join(f"<span>{esc(f)}</span>" for f in (d["league"], d["wage"], f"Contract to {d['contract']}"))
        cards.append(
            f'<div class="ss-dcard {tone}"><div class="ss-name">{esc(d["name"])}'
            f'<small>{d["age"]} · {esc(d["positions"])}</small></div>'
            f'<div class="ss-meta" style="margin:0">{esc(d["team"])}</div>'
            f'<div class="ss-dfacts">{facts}</div>{note}'
            f'<div class="ss-dwhen">From a {esc(d["search"] or "earlier")} search · {esc(d["when"])}</div></div>')
    return '<div class="ss-dgrid">' + "".join(cards) + "</div>"


def empty_state(title: str, text: str) -> str:
    return f'<div class="ss-empty"><b>{esc(title)}</b><span>{esc(text)}</span></div>'


def measure_cards(items: list[dict]) -> str:
    """Each item: label, value (text or None), target, met (True, False or None), progress (0 to 1), based_on, help."""
    cards = []
    for m in items:
        tone = "none" if m["met"] is None else "met" if m["met"] else "miss"
        pill = {"none": "No data yet", "met": "✓ Met", "miss": "✕ Not met"}[tone]
        value = (f'<div class="ss-mvalue">{esc(m["value"])}</div>' if m["value"] is not None
                 else '<div class="ss-mvalue none">Waiting for data</div>')
        bar = (f'<div class="ss-mbar"><i style="width:{round(100 * max(0.0, min(1.0, m["progress"])))}%"></i></div>'
               if m["met"] is not None else '<div class="ss-mbar"></div>')
        cards.append(
            f'<div class="ss-mcard {tone}" title="{esc(m["help"])}"><div class="ss-mtop">'
            f'<span class="ss-mlabel">{esc(m["label"])}</span><span class="ss-pill {tone}">{pill}</span></div>'
            f'{value}<div class="ss-mtarget">Target: {esc(m["target"])}</div>{bar}'
            f'<div class="ss-mbased">Based on {esc(m["based_on"])}</div></div>')
    return '<div class="ss-mgrid">' + "".join(cards) + "</div>"


def engine_status(connected: bool, name: str) -> str:
    text = (f"Using {esc(name)}" if connected else
            "Claude is not connected, so built-in rules are reading your requests. Add your API key to .env and restart.")
    return (f'<div class="ss-engine{"" if connected else " off"}"><i></i><span>{text}</span></div>'
            '<div class="ss-foot">All player data is synthetic.</div>')
