---
name: scoutsort-ui
description: ScoutSort's frontend design - colours, shapes, components, wording, and how to build Streamlit UI that keeps its state. Use before adding, changing or restyling anything the scout sees in app.py or scoutsort/ui.py, including new pages, cards, charts, buttons and interface text.
---

# ScoutSort UI

A working tool for football scouts who compare players all day. It should feel calm and quick to scan. The look is
settled, so extend it and don't redesign it unless the user asks. The one bold element is the green pitch banner on the
start page. Keep everything else quiet.

## Where things go

| What | Where |
|---|---|
| Page flow, widgets, actions | `app.py` |
| The style sheet and all HTML | `scoutsort/ui.py`: the `CSS` string and one small function per component |
| Theme for Streamlit's own widgets | `.streamlit/config.toml` |
| Logo and icon | `assets/` |

Use a Streamlit widget for anything the scout operates, and an HTML builder in `ui.py` for anything they only read.
Reuse a builder before writing a new one:

- `page_head`: title at the top of a page
- `tiles`: a row of summary numbers
- `score_badge`, `player_body`: a player's score ring and details
- `head_to_head`, `comparison_note`: two players side by side
- `conversation`, `avatar`: chat bubbles
- `decision_cards`, `measure_cards`: card grids
- `empty_state`: nothing to show yet

## Colours

Take colours from this table. A new colour needs a new meaning.

| Hex | Use |
|---|---|
| `#14877f` | Teal: main buttons, progress bars, selected, the stronger player. Slightly too light for small text |
| `#0f5f59` | Small teal text and headings, on white or on the chip colour `#dff0ee` |
| `#12312f` | Headings, names, large numbers |
| `#1f2d33` | Body text |
| `#5b7472` | Secondary text |
| `#8aa3a1` | Placeholders only: too faint for text that has to be read |
| `#e0ebea` border, `#e4eeed` bar track | Lines and empty bars |
| `#f4f9f9` | Background of a note or explanation |
| `#d99a2b` | Amber: watchlist, notes. Never as text on white |
| `#b45f06` | Warning text |
| `#9a3412` on `#fde8e0` | A missed target |
| `#9fb3b1` | Provisional scores, undecided |
| `#0e2f2c` | Sidebar |

- Never show a state by colour alone. Pair it with a word, as in "✓ Met" or "Not ranked".
- A player isn't good or bad, so don't colour one red. Use teal for the stronger side and grey for the other.
- Charts use `COVERED` and `NEW` from `app.py`, which were checked for colour blindness.
- The app has a light theme only.

## Shape and type

- Corners: 12 to 14px for cards, 18px for the banner and chat field, fully round for chips, bars and pills.
- Cards have a thin border, and a soft shadow only on hover. Chat bubbles and the chat field always have one. A left edge of 3 to 4px marks a decision or an explanation.
- The font comes from Streamlit. Don't add another one. Use weight and size: about 2rem for page titles, 1.1rem for
  names, 1rem for body text, and 0.72rem at the smallest.
- Card grids use `repeat(auto-fit, minmax(…, 1fr))`, so they also work on a narrow window.
- Motion only answers the scout, such as a hover or a spinner. Nothing moves by itself.
- Class names start with `ss-`. Style a Streamlit container through its key: `key="refine"` gives `.st-key-refine`.

## Wording

- Plain football English in sentence case: "Taken forward", not "Conversion rate".
- A button says what it does: "Update shortlist", not "Submit". The same action keeps the same name everywhere.
- The scout decides. The app suggests and never says "sign" or "buy".
- An error or empty screen says what happened and what to do next.
- Say when something is uncertain: "Not ranked", "Too early to call", "not recorded". Never show a missing value as 0.
- Say "percentile" or "pct" for a percentile, never "%". Write wages as "€12,000 a week".

## Rules that prevent bugs

1. **Escape everything.** Each value from the data, the scout or a model goes through `esc()`. Never put one straight
   into `st.html`, and never use `unsafe_allow_html`.
2. **Keep state.** Streamlit forgets a widget when its page is left. Give every input, tab and expander
   `**remember(key, default, options)`. Don't also pass `key`, `on_change`, or a starting
   value or index. The exception is a number box that may be empty, which needs `None` as its value.
3. **Include the search in the key** when the value belongs to one search: `f"compare-a-{sid}"`.
4. **No `st.form`.** It holds typed text in the browser, so that text is lost when the scout changes page.
5. **Run anything that calls Claude as a job**, through `change(...)` or `get_jobs().start(...)`, so it survives a page
   change. Call `get_agent()` before the lambda, not inside it, because the lambda runs in another thread.
6. **Read the open search with `current_search()`.** Don't copy it into `st.session_state`.
7. **The page shows scores and never works them out.** Scoring belongs in `scoutsort/stages/`.

## Before you finish

1. Add a test: `tests/test_ui.py` for a builder, including that it escapes markup, and `tests/test_state.py` for
   anything that must survive a page change or refresh. Then run `.venv/bin/python -m pytest`.
2. Look at it in a browser, using a throwaway database and no key so real searches aren't touched:

   ```bash
   ANTHROPIC_API_KEY= ANTHROPIC_AUTH_TOKEN= SCOUTSORT_DB="$(mktemp -d)/ui.db" \
     .venv/bin/python -m streamlit run app.py --server.port 8599 --server.headless true
   ```

3. Check a long name, a missing wage, a limited-data player, an empty list and a narrow window.
4. Change page and come back, then refresh. Everything should be as you left it.
