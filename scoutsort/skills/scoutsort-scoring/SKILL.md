---
name: scoutsort-scoring
description: How ScoutSort scores and ranks players, and how to change it safely - house weights, style tilt, league discount, small samples, percentiles, position fit, limits and flags. Use before adding, removing or tuning a stat, weight, threshold or flag, or when asked why a score or rank came out as it did.
---

# ScoutSort scoring

Scoring is plain Python. Claude only picks which stats a style points to, and never scores or ranks anyone, so the same
brief, weights and data always give the same list. Keep it that way.

## Where things are

| What | Where |
|---|---|
| Stats per player, from the workbook | `_stats` and `DENOMINATORS` in `scoutsort/data.py` |
| Each stat's unit, category, direction and league sensitivity | `METRICS` in `scoutsort/models.py` |
| House weights and the style tilt | `scoutsort/stages/planning.py` |
| The cap on one stat | `check_plan` in `scoutsort/guardrails.py` |
| Limits, scores, flags and ranking | `scoutsort/stages/execution.py` |
| Comparing two players | `scoutsort/stages/comparison.py`, with the same weights |
| Every threshold, each with its reason | `scoutsort/config.py` |

## How a score is made

1. **House weights.** The `performance_thresholds` sheet gives each category a share per position group. The stats in a
   category split its share equally. Wingers count as forwards.
2. **Style tilt.** A stat the scout's style points to is multiplied by 2, 4 or 6 (importance 1, 2 or 3), then all weights
   are scaled back to 100%.
3. **Cap.** No stat may exceed 35%, unless its house weight is already higher. Save percentage is the one case: 60%.
4. **League discount.** `value × (1 − sensitivity × (1 − league strength))`, with strength relative to the top league.
   Sensitivity is 0.5 for most volume stats, 0.2 for passes completed, 0.1 for percentages, and 0 for distance and cards.
5. **Small samples.** The value is pulled towards the average of peers: `own share = sample ÷ (sample + half)`. The sample is
   minutes, with `half` at 360. For a percentage it is attempts, with `half` at what a peer attempts in 360 minutes.
6. **Percentile.** The distance from the peer average, read off a normal curve and kept between 1 and 99. Peers have their
   main position in the role and at least 270 minutes. Cards and fouls are reversed, so higher is always better.
7. **Fit score.** 85% weighted percentiles and 15% position fit. Position fit is 100 for a main position, otherwise the
   recorded proficiency, or 60 if there is none.

Example from the v5 workbook: Finn Tamsin wins 4.41 tackles per 90 in League E (strength 0.656), in 979 minutes.
The discount gives 4.41 × 0.828 = 3.65. The player's own numbers count for 979 ÷ 1,339 = 73%, which pulls it to 3.27: the 91st
percentile.

Then the list is built:

- Anyone who breaks a limit is left out. An unknown value is flagged and never counts as breaking one.
- Players under the minimum minutes go to limited data, unranked. Players with no minutes are only counted.
- Ties go to the shorter contract, then the player ID. A gap under 1.0 is marked level with the player above.
- If the list is short, players just outside exactly one limit are shown separately as near misses.

## Rules to keep

- **Missing is not zero.** A percentage with no attempts is `None`. That stat is skipped and the other weights fill in.
- **Flags never change a score.** Injuries, contracts and past decisions are shown, and the scout weighs them.
- **Discount, never exclude.** A weaker league or few minutes may not remove a player by itself.
- **Nothing demographic**, and no stand-in for it, such as a name or birthplace.
- **Thresholds go in `config.py`** with a comment giving the reason. Category shares belong to the team and live in the
  workbook, so ask before overriding them in code.
- **`execution.py` makes no model calls.**

## Changing something

Compare rankings before and after, every time:

```bash
R=scoutsort/skills/scoutsort-scoring/scripts/rankings.py
.venv/bin/python $R > "$TMPDIR/before.txt"      # before you edit
.venv/bin/python $R > "$TMPDIR/after.txt"       # after you edit
diff "$TMPDIR/before.txt" "$TMPDIR/after.txt"
```

Then run `.venv/bin/python -m pytest` and `.venv/bin/python -m scoutsort.fairness_audit`. Tell the user which players
moved and why. If a UAT test fails, the change broke something the brief asked for: don't edit the test to fit.

On v5 the audit already reports a 4.6 point ethnicity gap (chance gives it about 3% of the time). Compare with that, and
look for a gap that grew.

### Add a stat

1. Work it out in `_stats`. For a percentage, also add the count it is a share of to `DENOMINATORS`. Without that,
   it is judged on minutes instead of attempts, and nothing warns you.
2. Add it to `METRICS` **and** to the `MetricName` list below it. If they differ, Claude can't choose the stat.
3. Use a category from `performance_thresholds`. Set `kpi_code` only if the stat is in `kpi_definitions`: a test checks
   that both sides match.
4. Choose the league sensitivity from data, as below.
5. Add its words to `_STYLE_WORDS` in `scoutsort/engines.py`, so it also works without a key. Claude is given the list of
   stats automatically.
6. If the workbook needs a new column, use the `scoutsort-synthetic-data` skill.

A new stat takes weight from the others in its category, so expect rankings to move even when no style is given.

### Change a league sensitivity

Compare the average of the stat in the weakest and strongest leagues, for the same role and at least 270 minutes. Pick the
value that cancels the gap. League E midfielders win 20% more tackles per 90, and 0.5 gives 1.20 × 0.828 ≈ 1.

### Add a flag

Add it in `flag_risks`, worded as a fact: "Contract ends Jun 2027", not "Risky contract". Flags are sent to Claude
as `warnings`, so they may not contain a name, team or ID. `evaluation.py` looks for the text "Limited data", so don't
reword that one alone.

### Change a limit or the minimum minutes

Nobody in v5 has played more than 1,710 minutes, so a high minimum empties the list. Check the funnel, not only the top.

## Why is this player there, or missing?

Check in this order, and stop at the first that applies:

1. Can they play the role? `ROLE_POSITIONS` against their positions.
2. Which limits do they break? `limits_missed(player, need)`.
3. Have they played enough? No minutes means counted only. Below the minimum means limited data, which shows four.
4. Are they scored but below the cut? Run it with a size of 20 and compare `metrics`: weight × percentile shows where the
   points come from.
5. Is it close? Look for `level_with_previous`, and the "Ranking steady" check, which moves each key weight by 25%.

Answer with their numbers. If the result is right but surprising, say so and don't tune the weights for one player.
