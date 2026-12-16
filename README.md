# ScoutSort

An agent that turns a club scout's need into a ranked shortlist with reasons. It asks about anything
unclear, suggests players, and leaves every decision to the scout.

## Set it up

You need Python 3.11 or newer, Git, and access to the team's LiteLLM gateway for an API key. It takes about
ten minutes, most of it waiting for packages to install.

### 1. Get the code

```bash
git clone https://github.com/iniyan007/ScoutSort.git
cd ScoutSort
```

### 2. Install the packages

macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

### 3. Create your API key

Everyone uses their own key. Don't share one.

1. Open the gateway dashboard, <https://litellm.path.app.presidio.com/ui/>, and sign in.
2. Go to **Virtual Keys** and choose **Create New Key**.
3. Give it a name such as `scoutsort`, and allow the model `726701726806/us.claude-sonnet-5`.
4. Copy the key straight away. LiteLLM shows it only once.

If you can't sign in or don't see a button to create a key, ask whoever manages the gateway for one.

### 4. Add the key to the project

Copy the example settings file:

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Open `.env` in a text editor, paste your key after `ANTHROPIC_API_KEY=` and **save the file**. The other two
settings are already filled in:

```ini
ANTHROPIC_API_KEY=paste-your-key-here
ANTHROPIC_BASE_URL=https://litellm.path.app.presidio.com/
SCOUTSORT_MODEL=726701726806/us.claude-sonnet-5
```

Git ignores `.env`, so your key stays on your computer. Never paste a key into `.env.example`, the code or a chat.

### 5. Start the app

```bash
.venv/bin/python -m streamlit run app.py            # Windows: .venv\Scripts\python -m streamlit run app.py
```

Open <http://localhost:8501>. The first start can take half a minute. When the sidebar says **Using Claude**, the
app has found your key: try one of the example searches. Press `Ctrl+C` in the terminal to stop the app.

### If something goes wrong

| What you see | What to do |
|---|---|
| "Claude is not connected" in the sidebar | The app found no key. Check that the file is called `.env`, sits next to `app.py` and is saved, then restart the app: it reads `.env` only when it starts |
| "the API key was rejected" | Copy the key again without spaces or quotes, or create a new one |
| "the API returned error 403" | Your key or organisation doesn't allow that model. On this gateway only Sonnet 5 worked when we tested (December 2026): Opus 5, Opus 4.8, Sonnet 4.6 and Haiku 4.5 were refused |
| "the model … was not found" | `SCOUTSORT_MODEL` must match the name in the gateway's model list exactly, including the number in front |
| "the API could not be reached" | Check `ANTHROPIC_BASE_URL` and your connection. Your company may require its VPN |
| "Port 8501 is already in use" | Add `--server.port 8502` to the start command and open that port instead |
| `object has no attribute …` after updating | Stop the app with `Ctrl+C` and start it again, so it stops using the old code |
| `got an unexpected keyword argument` after updating | Streamlit is too old. Install the packages again (step 2) |

Without a key the app still works on built-in keyword rules, which only follow plain phrasing.

### Settings

| Setting in `.env` | Meaning |
|---|---|
| `ANTHROPIC_API_KEY` | Your gateway key, or a Claude Console key if you call Claude directly |
| `ANTHROPIC_BASE_URL` | The gateway address. Leave empty to call Claude directly |
| `SCOUTSORT_MODEL` | Model name as the gateway lists it. Defaults to `claude-opus-5-5` if empty |
| `SCOUTSORT_DATA` | Optional. Another workbook with the same sheets |
| `SCOUTSORT_DB` | Optional. Where searches and decisions are saved. Defaults to `data/scoutsort.db` |

### Check your setup

```bash
.venv/bin/python -m pytest                    # tests, including every UAT scenario. No key needed
.venv/bin/python -m scoutsort.fairness_audit  # compares scores between demographic groups
```

## Using it

1. Describe the player you need, then answer or skip the questions. A list takes about 25 seconds.
2. Mark each player **Selected**, **Watchlist** or **Not selected**, with a note if you like.
3. Under **Compare two players**, pick two from the list to see their scores side by side. **Explain and suggest**
   makes the case for each, suggests who to look at first and says what to check.
4. To change the search, type below it, for example "make it under 21". Only what you mention changes. If the
   agent can't use a message, it says why, keeps your list and lets you type again.

Searches and decisions are saved on your computer, so they survive a refresh or restart. So do half-finished answers
and edits, the players you are comparing, filters, and open tabs. You can also leave the page while a list is being
built: the work carries on in the background. Only a message you haven't sent yet is lost. The app has no logins:
everyone using the same running copy sees the same searches.

## How a search flows

```mermaid
flowchart TD
    S([Scout describes a need]) --> G1{{Request guardrail}}
    G1 -->|blocked| X([Explains why])
    G1 --> C[1 Context<br/>read the need, find gaps]
    C -->|unclear| Q([Scout answers up to 3 questions, 2 rounds at most]) --> C
    C -->|clear| P[2 Planning<br/>house weights tilted by the style asked for]
    P --> G2{{Plan guardrail}} --> O[3 Orchestration<br/>runs the steps, adds one if the list is short]
    O --> E[4 Execution<br/>filter, score, flag, rank, explain]
    E --> G3{{Reason guardrail}} -->|unsupported claim, one retry| E
    G3 --> V[5 Evaluation<br/>five checks on the finished list]
    V --> D([Scout decides: Selected, Watchlist or Not selected])
    D -->|changes the need| C
```

| Stage | File | Uses Claude for | Plain Python does |
|---|---|---|---|
| Context | `stages/context.py` | Reading the request, spotting ambiguity | Finding missing fields, limiting questions, stating assumptions |
| Planning | `stages/planning.py` | Choosing which stats the style points to | Applying the team's category weights |
| Orchestration | `stages/orchestration.py` | | Moving between stages, retries, fallback, trace |
| Execution | `stages/execution.py` | Writing the one-line reasons | Filtering, scoring, flags and ranking |
| Evaluation | `stages/evaluation.py` | | Limits, labels, order, reasons, ranking steadiness |

Claude never scores or ranks a player, so the same brief and weights always give the same ranking.

### The compare-players skill

`stages/comparison.py` scores both players in each category, with the same weights as the shortlist. Claude then
explains the result using `scoutsort/skills/compare-players/SKILL.md`. Edit that file to change what it looks at or
how it writes, and restart the app. The limits below are in code, so editing the skill can't remove them.

## Guardrails

| Risk | What stops it |
|---|---|
| Ranking by nationality, ethnicity or religion | Removed from the request before any model sees it. `player_demographics` can't be opened by the agent, and `Player` has no such field |
| A name influencing the model | Claude sees a reference such as C3 or Player A, never a name, team or ID |
| Invented facts | Every number in a reason must appear in that player's data. One retry, then a plain template |
| Percentiles read as stats | "43%" is only allowed when the stat itself is 43%. A percentile must be written as one |
| Claims that can't be checked | Reasons that compare a player with the rest of the list, or with a limit, are rejected |
| Players with few minutes marked down | Listed separately with a label, never ranked |
| One stat dominating | No stat may exceed 35%, unless the team's own weights give it more |
| Agent deciding for the scout | It has no tool that records a decision. Reasons that say "must buy" are rejected |
| Instructions hidden in a request | Blocked, and the plan only accepts known tools |
| A later message quietly moving a limit | Code accepts changes only to the fields a message mentions, and reads "under 25" itself |
| A comparison that contradicts the scores | Claude must return the same leader as the code. If it doesn't, one retry, then a plain template |
| One player's number given to the other | Each case is checked against that player's data only. The verdict and suggestion may not contain numbers |
| Claude being unavailable | Built-in rules take over, and the scout is told |

The number check does not catch a wrong description without a number, such as "calm under pressure".

## Decisions the brief left to the team

All of these are in `scoutsort/config.py`.

| Question | Decision | Why |
|---|---|---|
| Weaker leagues? | Discount volume stats by half the strength gap. Flag, never exclude | League E midfielders win 20% more tackles per 90 than League A's. This cancels it out |
| Few minutes? | Under 540 goes to "limited data". All stats are pulled towards the average for small samples | Nobody has played more than 1,710 minutes so far, so 900 would remove most of the pool |
| Past scout opinions? | No weight | Schema v6 removed scout reports. Earlier decisions appear as a note on the card |
| Shortlist length? | 8, adjustable from 3 to 20 | About what a scout can watch in a week or two |

## Data

`data/ScoutSort_Synthetic_Data_v5.xlsx` is the team's workbook. Point `SCOUTSORT_DATA` at another file with the
same sheets to replace it. To make a new workbook or check one, see
`scoutsort/skills/scoutsort-synthetic-data/SKILL.md`. Things to know:

- There is no forward-pass count. Key passes and progressive carries stand in, and the scout is told.
- Three stats from the brief are not in `kpi_definitions`, so they were added: tackles won, progressive carries
  and passes completed, all per 90.
- 22 players have no wage. They stay in the list with a flag, because the limit can't be checked.
- The fairness audit finds ethnicity category C scoring 4.6 points above the lowest group, which chance alone gives
  about 3% of the time. Scoring can't see the field and the workbook says it was assigned at random, so chance is the
  likely cause. Run the audit again whenever the data or weights change.
