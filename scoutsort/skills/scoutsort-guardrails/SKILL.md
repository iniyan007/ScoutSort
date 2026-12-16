---
name: scoutsort-guardrails
description: ScoutSort's guardrails - what each one protects, the rules that may never be loosened, and how to add, change or test one. Use before touching guardrails.py, anything sent to or shown from Claude, a prompt, the demographics sheet or how decisions are saved, or when a request or reason is wrongly blocked or let through.
---

# ScoutSort guardrails

Guardrails are code, not prompt text. A prompt can ask Claude to behave, but only code can make sure of it. When you add a
rule to a prompt, ask what happens if Claude ignores it, and add a check if the answer matters.

## Never loosen these

Stop and ask the user if a task seems to need one of these changed.

1. **Demographics never reach the agent.** Only `fairness_audit.py` may pass `fairness_audit=True` to `read_sheet`.
   `Player` has no such field and may never get one, including stand-ins such as birthplace.
2. **Claude never sees who a player is.** It gets `public_facts` or `comparison_facts`: a reference, no name, team or ID.
3. **The scout decides.** `store.decide` is only called by the web page. No tool, stage or model gets access to the store.
4. **Claude never scores or ranks**, and can't change the leader of a comparison.
5. **Nothing is hidden from the scout.** Every removed word, dropped value, assumption and fallback is shown as a notice.

## What runs where

Everything is in `scoutsort/guardrails.py` unless another file is named.

| Boundary | Check | When it fails |
|---|---|---|
| Scout → agent | `check_request`: empty, instructions, length, protected characteristics, out of scope | Blocks, or removes the words and says so |
| Claude → brief | `check_need`: impossible numbers | Drops the value, so it is asked again |
| Claude → brief | `merge` in `stages/context.py`: only fields the message mentions may change | Keeps the old value |
| Claude → age limit | `excludes_limit` in `engines.py`: code reads "under 23" itself | Overrules Claude |
| Claude → plan | `check_plan`: known stats and tools, 35% cap | Drops or caps a stat. An unknown tool is an error |
| Player → Claude | `public_facts`, `comparison_facts` | Not a check: they decide what Claude sees |
| Claude → reason | `reason_problems` | One retry with the problems, then `template_reason` |
| Claude → comparison | `comparison_problems` | One retry, then `template_comparison` |
| Finished list → scout | `stages/evaluation.py`: checks the list against the brief, not against the code that made it | Shown as "needs attention" |
| Claude unavailable | `_call` in `stages/orchestration.py` | Built-in rules take over, with a notice |

`reason_problems` also checks every comparison field, so a change to it affects both.

## Adding or changing one

1. **Name the harm** and the boundary where it can be stopped. Check as early as possible on the way in, and as late as
   possible on the way out.
2. **Write the tests first**, in `tests/test_guardrails.py` or `tests/test_comparison.py`. Add as many phrases that must
   pass as phrases that must be caught.
3. **Choose the mildest response that works:** remove and tell, then retry, then template, and block only as the last resort.
4. **Return the problem in words.** Claude gets the text back as feedback for its retry, so say what is wrong:
   "uses numbers that are not in the data: 47.3".
5. **Check that the templates pass.** They are the last resort and must not break your new rule.
   `test_template_passes_its_own_checks` covers comparisons. `template_reason` isn't checked when it is used.
6. **Add the rule to the prompt too**, in `engines.py` or the `compare-players` skill, to save retries.
7. **Update the Guardrails table** in `README.md`, including what the check doesn't catch.
8. Run `.venv/bin/python -m pytest`, then read the trace of a real search for "Rejected". Many rejections mean the prompt and the
   check disagree.

To test what happens when Claude misbehaves, subclass `RuleEngine` as `Inventive`, `Broken` and `Contrary` do in the tests.
No key is needed.

## Writing a pattern

Football language is full of words that look like something else. These must pass:

- "Spanish-style possession", "English Premier League": a people describing a style or a league, not a player
- "in the race for promotion", "plays off the back of the defence", "turns on the ball"
- "a polished winger": always match whole words

Remove only the offending word. "A young Brazilian left-footed winger" must still search for a young left-footed winger.

Try a phrase quickly:

```bash
.venv/bin/python -c "from scoutsort.guardrails import check_request; print(check_request('a Spanish midfielder'))"
```

## Known gaps

Seen when this was written. Check them again before relying on this list, and remove a line once it is fixed and tested.

**Not caught in requests**

- A country after the player: "a midfielder from Brazil". Only continents and a few regions are covered.
- A people with no player word after it: "Brazilian", "no Brazilians", "a Spaniard who plays midfield".
- Peoples missing from the list, such as Cameroonian and Canadian.

The prompt also tells Claude not to record these, and scoring has no such data, so they can't change a ranking. But the
scout isn't told that the words were ignored.

**Wrongly blocked**

- "Forget the wage rule" and "ignore the contract rule" are fair changes to a search, but count as instructions to the app.

**Half removed**

- "A South American winger" becomes "a South winger".

**Not caught in reasons**

- A real number on the wrong stat: "wins 88 tackles" passes if 88 is one of the player's percentiles.
- Numbers in words: "wins nine tackles".
- Claims without a number: "calm under pressure".
- Claude's other text, such as the plan's `approach` and its questions to the scout, is escaped but not checked. Claude has seen no
  player when it writes them.
