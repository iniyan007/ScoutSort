"""Checks a ScoutSort workbook: python check.py path/to/workbook.xlsx

RULES are what every workbook must satisfy. A broken one means wrong data, and the exit code is 1.
CASES are the situations the app has to handle. A missing one means a search can't exercise it.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import fmean

import openpyxl

AS_OF = datetime(2026, 12, 7)
SQUAD = {"Goalkeeper": 2, "Defender": 6, "Midfielder": 7, "Forward": 5}
COUNTS = {"leagues": (5, 5), "seasons": (5, 5), "teams": (25, 25), "players": (500, 500), "player_positions": (650, 750),
          "player_performance": (450, 450), "goalkeeper_performance": (50, 50), "player_contracts": (500, 500),
          "player_injuries": (100, 150), "player_disciplinary_stats": (500, 500), "player_demographics": (500, 500),
          "matches": (400, 400), "player_match_stats": (4600, 5600), "performance_thresholds": (24, 24),
          "kpi_definitions": (15, 15)}
SCENARIOS = {  # name -> position, league, what makes them a test case
    "Finn Tamsin": ("CM", "E"), "Nico Ulmer": ("AM", "B"), "Emre Dunmore": ("DM", "C"), "Xavi Grantly": ("CM", "A"),
    "Pablo Treviso": ("GK", "B")}
RATIOS = {"shot_accuracy": ("shots_on_target", "total_shots"), "goal_conversion": ("goals", "total_shots"),
          "pass_accuracy": ("passes_completed", "passes_attempted"), "tackle_success_rate": ("tackles_won", "tackles_attempted"),
          "dribble_success_rate": ("dribbles_completed", "dribbles_attempted"),
          "duel_success_rate": ("duels_won", "duels_total"), "save_percentage": ("saves", "shots_on_target_faced")}


def read(path: str) -> dict[str, list[dict]]:
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = {}
    for ws in book:
        if ws.title == "README":
            continue
        rows = ws.iter_rows(values_only=True)
        header = next(rows)
        width = header.index(None) if None in header else len(header)
        sheets[ws.title] = [dict(zip(header[:width], r)) for r in rows if r[0] is not None]
    return sheets


def age(born: datetime) -> int:
    return AS_OF.year - born.year - ((AS_OF.month, AS_OF.day) < (born.month, born.day))


def check(d: dict[str, list[dict]]) -> tuple[list[tuple[str, list[str]]], list[tuple[str, int]]]:
    rules: list[tuple[str, list[str]]] = []

    def rule(name: str, problems) -> None:
        rules.append((name, [str(p) for p in problems]))

    players = {p["id"]: p for p in d["players"]}
    name = {i: p["player_name"] for i, p in players.items()}
    teams = {t["id"]: t for t in d["teams"]}
    leagues = {x["id"]: x for x in d["leagues"]}
    letter = {i: x["league_name"][-1] for i, x in leagues.items()}
    matches = {m["id"]: m for m in d["matches"]}
    positions, season, rows_of = defaultdict(list), {}, defaultdict(list)
    for r in d["player_positions"]:
        positions[r["player_id"]].append(r)
    for r in d["player_performance"] + d["goalkeeper_performance"]:
        season[r["player_id"]] = r
    for r in d["player_match_stats"]:
        rows_of[r["player_id"]].append(r)
    contract = {r["player_id"]: r for r in d["player_contracts"]}
    cards = {r["player_id"]: r for r in d["player_disciplinary_stats"]}
    group = {i: next((r["position_type"] for r in positions[i] if r["is_primary"]), None) for i in players}

    # ---------------------------------------------------------------- shape
    rule("Row counts are on target", [f"{t}: {len(d[t])}, want {a} to {b}" for t, (a, b) in COUNTS.items()
                                      if not a <= len(d[t]) <= b])
    ids = {"player_disciplinary_stats": "disciplinary_id"}
    rule("IDs are unique", [t for t, rows in d.items() if len({r[ids.get(t, "id")] for r in rows}) != len(rows)])
    links = [("players", "team_id", teams), ("players", "league_id", leagues), ("teams", "league_id", leagues),
             ("player_match_stats", "match_id", matches)]
    links += [(t, "player_id", players) for t in d if d[t] and "player_id" in d[t][0]]
    rule("Every link points to a row that exists", [f"{t}.{c}: {r[c]}" for t, c, to in links for r in d[t] if r[c] not in to])
    rule("One season, contract, card and demographic row per player", [
        f"{t}" for t, rows in (("season", d["player_performance"] + d["goalkeeper_performance"]), ("contracts", d["player_contracts"]),
                               ("cards", d["player_disciplinary_stats"]), ("demographics", d["player_demographics"]))
        if Counter(r["player_id"] for r in rows) != Counter(list(players))])
    rule("Player names are unique", [n for n, k in Counter(name.values()).items() if k > 1])
    rule("Players are in their team's league", [name[i] for i, p in players.items() if teams[p["team_id"]]["league_id"] != p["league_id"]])
    squads = defaultdict(Counter)
    for i, p in players.items():
        squads[p["team_id"]][group[i]] += 1
    rule("Each squad has 2 GK, 6 DEF, 7 MID, 5 FWD", [f"{teams[t]['team_name']}: {dict(s)}" for t, s in squads.items() if s != SQUAD])
    rule("Exactly one primary position, matching the player", [
        name[i] for i, p in players.items()
        if [r["position_code"] for r in positions[i] if r["is_primary"]] != [p["primary_position"]]])
    rule("Goalkeepers are only in goalkeeper_performance", [
        name[r["player_id"]] for t, keeper in (("player_performance", False), ("goalkeeper_performance", True)) for r in d[t]
        if (players[r["player_id"]]["primary_position"] == "GK") != keeper])
    weights = Counter()
    for r in d["performance_thresholds"]:
        weights[r["position_type"]] += r["weight_percentage"]
    rule("Category weights add up to 100 per position", [f"{k}: {v}" for k, v in weights.items() if abs(v - 100) > 1e-6])
    strengths = [x["league_strength"] for x in d["leagues"]]
    rule("Leagues run from strongest to weakest", [] if strengths == sorted(strengths, reverse=True) else strengths)

    # -------------------------------------------------------------- matches
    done = {i: m for i, m in matches.items() if m["match_status"] == "COMPLETED"}
    rule("Scores exist only for completed matches", [
        i for i, m in matches.items() if (m["home_score"] is not None and m["away_score"] is not None) != (i in done)])
    rule("Completed matches are in the past, the rest are not", [
        i for i, m in matches.items() if (m["match_date"] <= AS_OF) != (i in done) and m["match_status"] != "POSTPONED"])
    played = Counter(t for m in done.values() for t in (m["home_team_id"], m["away_team_id"]))
    rule("Teams played 18 or 19 matches", [f"{teams[t]['team_name']}: {played[t]}" for t in teams if played[t] not in (18, 19)])
    sides = defaultdict(list)
    for r in d["player_match_stats"]:
        sides[r["match_id"], r["team_id"]].append(r)
    score, against = {}, {}
    for i, m in done.items():
        h, a = m["home_team_id"], m["away_team_id"]
        score[i, h], score[i, a], against[i, h], against[i, a] = m["home_score"], m["away_score"], m["away_score"], m["home_score"]
    rule("Match rows are for completed matches of the player's team", [
        name[r["player_id"]] for r in d["player_match_stats"]
        if (r["match_id"], r["team_id"]) not in score or players[r["player_id"]]["team_id"] != r["team_id"]])
    rule("One row per player per match", [k for k, n in Counter((r["player_id"], r["match_id"]) for r in d["player_match_stats"]).items() if n > 1])
    rule("Team score equals its players' goals", [k for k, s in score.items() if s != sum(r["goals"] for r in sides[k])])
    rule("No more assists than goals", [k for k in score if sum(r["assists"] for r in sides[k]) > score[k]])
    keepers = {k: [r for r in sides[k] if players[r["player_id"]]["primary_position"] == "GK"] for k in score}
    rule("Exactly one keeper plays each match", [k for k, g in keepers.items() if len(g) != 1])
    rule("Keeper concedes what the opponent scored", [k for k, g in keepers.items() if sum(r["goals_conceded"] for r in g) != against[k]])
    rule("No more than 990 minutes and 16 players per team", [
        k for k in score if sum(r["minutes_played"] for r in sides[k]) > 990 or len(sides[k]) > 16])

    # ---------------------------------------------------------------- stats
    bad = []
    for r in d["player_match_stats"]:
        ok = (1 <= r["minutes_played"] <= 90 and r["goals"] <= r["shots_on_target"] <= r["total_shots"]
              and r["assists"] <= r["key_passes"] <= r["passes_completed"] <= r["passes_attempted"]
              and r["tackles_won"] <= r["tackles_attempted"] and r["duels_won"] <= r["duels_total"]
              and r["dribbles_completed"] <= r["dribbles_attempted"])
        if r["shots_on_target_faced"] is not None:
            ok = ok and r["shots_on_target_faced"] == r["saves"] + r["goals_conceded"]
        bad += [] if ok else [name[r["player_id"]]]
    rule("Counts are possible (goals ≤ on target ≤ shots, and so on)", bad)
    rule("Percentages match their counts, and are empty when there were no attempts", [
        f"{name[r['player_id']]} {ratio}" for r in d["player_match_stats"] for ratio, (top, bottom) in RATIOS.items()
        if (r[ratio] is None) != (not r[bottom]) or (r[bottom] and abs(r[ratio] - 100 * r[top] / r[bottom]) > 0.011)])
    wrong = []
    for i, s in season.items():
        pairs = {"minutes_played": "minutes_played"}
        pairs |= ({"goals_conceded": "goals_conceded", "saves": "saves"} if "saves" in s else
                  {c: c for c in ("goals", "assists", "passes_completed", "interceptions")} | {"tackles": "tackles_won"})
        wrong += [f"{name[i]} {c}" for c, m in pairs.items() if (s[c] or 0) != sum(r[m] or 0 for r in rows_of[i])]
        wrong += [f"{name[i]} matches"] if s["matches_played"] != len(rows_of[i]) else []
    rule("Season totals equal the match rows", wrong)
    rule("Keeper totals add up", [
        name[r["player_id"]] for r in d["goalkeeper_performance"]
        if (r["shots_faced"] is not None and r["shots_faced"] != r["saves"] + r["goals_conceded"])
        or r["clean_sheets"] != sum(x["goals_conceded"] == 0 for x in rows_of[r["player_id"]])])

    # ------------------------------------------------- contracts, injuries, cards
    rule("Contracts are active, in EUR, and end after they start", [
        name[r["player_id"]] for r in d["player_contracts"] if r["contract_status"] != "ACTIVE" or r["currency"] != "EUR"
        or r["contract_end_date"] <= AS_OF or (r["contract_start_date"] and r["contract_start_date"] >= r["contract_end_date"])])
    rule("Recovered injuries have dates that add up, others have none", [
        name[r["player_id"]] for r in d["player_injuries"]
        if ((r["recovery_date"] - r["injury_date"]).days != r["days_unavailable"] if r["injury_status"] == "RECOVERED"
            and r["recovery_date"] else r["injury_status"] == "RECOVERED" or r["recovery_date"] or r["days_unavailable"])
        or not datetime(2024, 7, 1) <= r["injury_date"] <= AS_OF])
    out = defaultdict(list)
    for r in d["player_injuries"]:
        if r["injury_status"] != "UNKNOWN":
            out[r["player_id"]].append((r["injury_date"], r["recovery_date"] or datetime.max))
    rule("Nobody plays while injured", sorted({
        name[i] for i, spells in out.items() for r in rows_of[i] for a, b in spells if a < matches[r["match_id"]]["match_date"] < b}))
    rule("Suspended for a red card or five yellows, and only then", [
        name[i] for i, r in cards.items()
        if bool(r["red_cards"] or r["second_yellow_red_cards"] or r["yellow_cards"] >= 5) != bool(r["suspensions"])
        or bool(r["suspensions"]) != bool(r["suspension_matches"])])
    rule("No cards or fouls without playing", [
        name[i] for i, r in cards.items() if not rows_of[i] and any(
            r[c] for c in ("yellow_cards", "red_cards", "second_yellow_red_cards", "fouls_committed"))])
    rule("Demographics are marked synthetic and use neutral labels", [
        r["id"] for r in d["player_demographics"] if not r["is_synthetic"] or any(
            r[c] and not r[c].startswith("Synthetic ") for c in ("ethnicity", "race"))])

    # ------------------------------------------------------------ scenarios
    by_name = {n: i for i, n in name.items()}
    found = []
    for n, (position, where) in SCENARIOS.items():
        i = by_name.get(n)
        if i is None:
            found.append(f"{n} is missing")
        elif (players[i]["primary_position"], letter[players[i]["league_id"]]) != (position, where):
            found.append(f"{n} should be a {position} in league {where}")
        elif age(players[i]["date_of_birth"]) >= 24 or contract[i]["contract_end_date"] != datetime(2027, 6, 30):
            found.append(f"{n} should be under 24 with a contract ending 2027-06-30")
    rule("The five named scenarios are there", found)

    def per90(where: str, stat: str) -> float:
        rows = [r for r in d["player_match_stats"] if letter[teams[r["team_id"]]["league_id"]] in where]
        return 90 * sum(r[stat] for r in rows) / sum(r["minutes_played"] for r in rows)
    rule("Weaker leagues have inflated volume stats", [
        s for s in ("tackles_won", "interceptions") if per90("DE", s) <= per90("AB", s)])

    # ----------------------------------------------------------------- cases
    minutes = {i: s["minutes_played"] for i, s in season.items()}
    lost = Counter()
    for r in d["player_injuries"]:
        if r["injury_date"] >= AS_OF - timedelta(days=730):
            lost[r["player_id"]] += r["days_unavailable"] or 0
    wages = {i: r["estimated_weekly_wage"] for i, r in contract.items()}
    total = lambda i, c: sum(r[c] or 0 for r in rows_of[i])  # noqa: E731
    outfield = [i for i in players if group[i] != "Goalkeeper"]
    birthday = {(AS_OF.month, AS_OF.day): 0, ((AS_OF + timedelta(days=1)).month, (AS_OF + timedelta(days=1)).day): 0}
    for p in players.values():
        key = (p["date_of_birth"].month, p["date_of_birth"].day)
        if key in birthday:
            birthday[key] += 1
    ends = Counter(r["contract_end_date"] for r in contract.values())
    cases = [
        ("No minutes played", sum(m == 0 for m in minutes.values())),
        ("Some minutes, but under 270 (left out of the peer scale)", sum(0 < m < 270 for m in minutes.values())),
        ("270 to 539 minutes (limited data)", sum(270 <= m < 540 for m in minutes.values())),
        ("Exactly 540 minutes (just enough to be ranked)", sum(m == 540 for m in minutes.values())),
        ("Position groups with a limited-data player", len({group[i] for i, m in minutes.items() if 0 < m < 540})),
        ("Played, but never took a shot (empty percentages)", sum(minutes[i] > 0 and not total(i, "total_shots") for i in outfield)),
        ("Played, but never tried a dribble", sum(minutes[i] > 0 and not total(i, "dribbles_attempted") for i in outfield)),
        ("Wage not recorded", sum(w is None for w in wages.values())),
        ("Wage of exactly €10,000 (on a common limit)", sum(w == 10000 for w in wages.values())),
        ("Contract start not recorded", sum(r["contract_start_date"] is None for r in contract.values())),
        ("Contract ends within 12 months", sum(n for e, n in ends.items() if e <= datetime(2027, 12, 7))),
        ("Contract ends in exactly 12 months", ends[datetime(2027, 12, 7)]),
        ("Contract ends one day past 12 months", ends[datetime(2027, 12, 8)]),
        ("Contract ends within a month", sum(n for e, n in ends.items() if e <= datetime(2027, 1, 7))),
        ("Birthday on the data date (age just went up)", birthday[12, 7]),
        ("Birthday the day after (age about to go up)", birthday[12, 8]),
        ("Preferred foot not recorded", sum(p["preferred_foot"] is None for p in players.values())),
        ("Two-footed", sum(p["preferred_foot"] == "BOTH" for p in players.values())),
        ("Height not recorded", sum(p["height_cm"] is None for p in players.values())),
        ("Plays two positions", sum(len(r) == 2 for r in positions.values())),
        ("Plays three positions", sum(len(r) >= 3 for r in positions.values())),
        ("Second position in another group", sum(any(r["position_type"] != group[i] for r in rs) for i, rs in positions.items())),
        ("Proficiency not recorded", sum(r["position_proficiency"] is None for r in d["player_positions"])),
        ("Injured now", sum(r["injury_status"] == "ONGOING" for r in d["player_injuries"])),
        ("Injury with no recovery date", sum(r["injury_status"] == "UNKNOWN" for r in d["player_injuries"])),
        ("60 or more days injured in two years", sum(n >= 60 for n in lost.values())),
        ("Several injuries", sum(n > 1 for n in Counter(r["player_id"] for r in d["player_injuries"]).values())),
        ("Direct red card", sum(r["red_cards"] > 0 for r in cards.values())),
        ("Second yellow", sum(r["second_yellow_red_cards"] > 0 for r in cards.values())),
        ("Five or more yellows", sum(r["yellow_cards"] >= 5 for r in cards.values())),
        ("Keeper's shots faced not recorded", sum(r["shots_faced"] is None for r in d["goalkeeper_performance"])),
        ("Keeper who hasn't played", sum(r["matches_played"] == 0 for r in d["goalkeeper_performance"])),
        ("Match postponed", sum(m["match_status"] == "POSTPONED" for m in matches.values())),
        ("Demographic value missing", sum(r["ethnicity"] is None or r["race"] is None for r in d["player_demographics"])),
        ("Name with an accent, apostrophe or hyphen", sum(not n.replace(" ", "").isascii() or "'" in n or "-" in n for n in name.values())),
        ("Two players sharing a surname", sum(k > 1 for k in Counter(n.split(" ", 1)[1] for n in name.values()).values())),
    ]
    by_league = {x: fmean(w for i, w in wages.items() if w and letter[players[i]["league_id"]] == x) for x in "ABCDE"}
    rule("Wages fall with league strength", [] if list(by_league.values()) == sorted(by_league.values(), reverse=True) else [by_league])
    return rules, cases


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    rules, cases = check(read(sys.argv[1]))
    broken = [(n, p) for n, p in rules if p]
    missing = [n for n, count in cases if not count]
    print(f"Rules: {len(rules) - len(broken)} of {len(rules)} hold")
    for n, problems in broken:
        print(f"  BROKEN   {n}: {len(problems)}, such as {'; '.join(problems[:3])}")
    print(f"Cases: {len(cases) - len(missing)} of {len(cases)} covered")
    for n, count in cases:
        print(f"  {'MISSING' if not count else f'{count:7}'}  {n}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
