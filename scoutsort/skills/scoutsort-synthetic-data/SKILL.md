---
name: scoutsort-synthetic-data
description: Generates and checks ScoutSort's synthetic player workbook (leagues, teams, players, matches, match stats, contracts, injuries, cards, demographics), including every edge case and the named UAT players. Use when asked to create, regenerate, extend, fix or validate test data, add an edge case or scenario, or check a new workbook before using it.
---

# ScoutSort synthetic data

Two scripts do the work. Run them instead of writing rows by hand: the sheets depend on each other, and one changed
number breaks several totals. Run everything from the repository root.

```bash
S=scoutsort/skills/scoutsort-synthetic-data/scripts
.venv/bin/python $S/generate.py --out data/ScoutSort_Synthetic_Data_v6.xlsx --seed 7   # make a workbook
.venv/bin/python $S/check.py data/ScoutSort_Synthetic_Data_v6.xlsx                     # check any workbook
```

- The same seed always gives the same data. Change the seed for different players.
- `generate.py` never overwrites a file, and saves nothing if a rule is broken.
- Leagues, seasons, teams, category weights, KPIs and formatting are copied from the v5 workbook (`--template`).

## Steps

1. Generate to a **new** file name. Never edit or replace the team's current workbook unless the user asks.
2. Read the summary. All rules must hold and no case may be missing.
3. Run the app's own tests on it. They include every UAT scenario:
   `SCOUTSORT_DATA=data/<file>.xlsx .venv/bin/python -m pytest`
4. Run the fairness audit on it: `SCOUTSORT_DATA=data/<file>.xlsx .venv/bin/python -m scoutsort.fairness_audit`.
   A gap that chance gives less than 5% of the time needs a look. With many seeds, a few will show one by luck.
5. Tell the user the file, the seed and the results. The app uses the file once `SCOUTSORT_DATA` in `.env` points to it
   and the app is restarted. Old searches and decisions refer to players who aren't in the new file, so suggest a
   separate `SCOUTSORT_DB` too.

## What the data must satisfy

`check.py` has the full list. The ones that are easy to break:

| Area | Rule |
|---|---|
| Size | 5 leagues, 25 teams, 500 players, 400 matches (230 completed), 100 to 150 injuries, 650 to 750 positions |
| Squad | 2 goalkeepers, 6 defenders, 7 midfielders, 5 forwards |
| Date | Season 2026/2027, data up to 2026-12-07. Later matches have no score |
| Matches | A team's score is the sum of its players' goals. A keeper concedes what the opponent scored. One keeper per match, at most 990 player-minutes and 16 players, and no more assists than goals |
| Season totals | Equal to the sum of the player's match rows |
| Percentages | Worked out from the counts. Empty, not 0, when there were no attempts |
| Injuries | Nobody plays while injured. Ongoing and unknown injuries have no recovery date or days |
| Cards | A suspension follows a red card, a second yellow or five yellows, and nothing else |
| Leagues | Volume stats are inflated in weaker leagues, so the app's league discount can be tested |
| Demographics | Neutral "Synthetic … category" labels, drawn at random and linked to nothing. For the fairness audit only |
| People | Every name is invented. Names are unique, because the comparison table uses them as column headings |

## Edge cases

Each is counted by `check.py`, which prints `MISSING` if there is none:

- **Minutes:** none, under 270, 270 to 539, exactly 540
- **Limits:** birthday on the data date and the day after, contract ending in exactly 12 months and one day later,
  contract about to run out, wage of exactly €10,000
- **Not recorded:** wage, contract start, foot, height, proficiency, keeper's shots faced, demographics
- **Nothing to judge:** played but never shot, never dribbled, or a keeper who hasn't played
- **Positions:** one, two or three, some in another position group
- **Availability:** injured now, no recovery date, 60 or more days out, several injuries, all three suspension reasons
- **Text:** accents, apostrophes, hyphens, shared surnames

The generator also plants a goalkeeper one year over the UAT's age limit, so a short search has a near miss to show.

## Named scenarios

The UAT looks these five up by name. All are under 24 with contracts ending 2027-06-30.

| Player | Position, league | What they test |
|---|---|---|
| Nico Ulmer | AM, B | Clear fit within budget, and plays in several positions |
| Xavi Grantly | CM, A | Strong fit, but over budget |
| Finn Tamsin | CM, E | Star of a weaker league: discounted and flagged, still listed |
| Emre Dunmore | DM, C | 487 minutes after a knee injury: limited data, not marked down |
| Pablo Treviso | GK, B | Backup goalkeeper |

Their stats are fixed in `SCENARIOS` and have no random luck, so the tests pass whatever the seed.

## Changing the data

- **New edge case:** plant it in the step of `generate.py` that owns that sheet, then add a line to `cases` in `check.py`.
- **New rule:** add it to `check.py` first, see it fail, then change the generator.
- **New named player:** add them to `SCENARIOS` in both scripts, and add a UAT test.
- **Keep the order of steps in `Generator.run`.** Injuries come before line-ups, shots before goals, and goals before
  what the keeper faced. That order is why the sheets agree.
- **Try several seeds** after any change. One that passes can be luck.
- `tests/test_synthetic_data.py` covers the scripts.

## Known limits

- The v5 workbook breaks three of these rules: 133 team-matches have more assists than goals, 14 players appear while
  injured, and one team has more than 990 minutes. Five edge cases are missing from it. Don't "fix" v5 by hand.
- Line-ups are thinner than in real football, as in v5: about 700 of 990 player-minutes per match are recorded.
