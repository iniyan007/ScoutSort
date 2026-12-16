"""The team decisions the brief left open, each with its reason."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "ScoutSort_Synthetic_Data_v5.xlsx"
DB_FILE = Path(os.environ.get("SCOUTSORT_DB") or ROOT / "data" / "scoutsort.db")
DEFAULT_MODEL = "claude-opus-5-5"

# --- Weaker league against stronger league ------------------------------------
# Discount, never exclude. A stat is multiplied by
#   1 - sensitivity * (1 - league strength / strongest league)
# with the sensitivity set per metric in models.METRICS. The 0.5 used for volume
# stats comes from the data: League E midfielders win 20% more tackles per 90 than
# League A midfielders, and 0.5 cancels that out.
WEAK_LEAGUE_BELOW = 0.80  # relative strength; flags leagues D and E

# --- Few minutes --------------------------------------------------------------
# Never ranked as poor. Below the threshold a player moves to a separate "limited
# data" list. 540 is six full matches, a third of the season played so far.
DEFAULT_MIN_MINUTES = 540
# Every stat is also pulled towards the positional average until the sample is
# convincing. At this many minutes, half the weight is the player's own numbers.
# Percentages use attempts instead of minutes, scaled to what a peer attempts in
# that time, so one shot on target does not count as 100% accuracy.
SHRINK_MINUTES = 360
PEER_MIN_MINUTES = 270  # players below this do not shape the percentile scale

# --- Scout opinion against stats ----------------------------------------------
# Scout reports were removed from schema v6, so they carry no weight. Opinion
# enters through the scout: the style they describe tilts the weights, their past
# decisions are shown on the card, and the final call is theirs.
COMPONENT_WEIGHTS = {"stats": 0.85, "role": 0.15}
UNKNOWN_PROFICIENCY = 60.0  # about the average for a second position

# --- Shortlist length ---------------------------------------------------------
DEFAULT_SHORTLIST_SIZE = 8  # about what a scout can watch in a week or two
LIMITED_DATA_SIZE = 4
NEAR_MISS_SIZE = 5
# How far outside one limit still counts as a near miss.
NEAR_AGE_YEARS, NEAR_CONTRACT_MONTHS, NEAR_WAGE_SHARE, NEAR_HEIGHT_CM = 2, 12, 0.25, 3

# --- Plan limits --------------------------------------------------------------
MAX_METRIC_WEIGHT = 0.35  # one stat may not dominate, unless house weights say so
STABILITY_SHIFT = 0.25  # how far weights are moved when testing the ranking

# --- Flags --------------------------------------------------------------------
CONTRACT_SOON_MONTHS = 12
LONG_INJURY_DAYS = 60  # over the last 24 months
LEVEL_SCORE_GAP = 1.0

# --- Comparing two players ----------------------------------------------------
# A category score averages a few percentiles, so it moves more than the fit score
# and needs a wider gap before one player counts as stronger.
EVEN_CATEGORY_GAP = 5.0

# --- Conversation -------------------------------------------------------------
MAX_QUESTIONS_PER_ROUND = 3
MAX_QUESTION_ROUNDS = 2
MAX_INPUT_CHARS = 2000
# Recorded for a question the scout skips. It must not read as "no limit", which
# would erase a limit they gave earlier.
SKIPPED = "Skipped. Keep anything I already said about this."

TARGETS = {
    "minutes_to_shortlist": 5.0,
    "share_taken_forward": 0.50,
    "share_outside_usual_leagues": 0.30,
    "confidence": 4.0,
}
