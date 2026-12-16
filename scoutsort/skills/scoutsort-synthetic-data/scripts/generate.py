"""Makes a new ScoutSort workbook: python generate.py --out data/new.xlsx [--seed 7] [--template data/....xlsx]

Leagues, seasons, teams, weights, KPIs, column order and formatting come from the template. Everything about
players and matches is new. The same seed always gives the same data. Nothing is saved if a rule in check.py breaks.
"""

from __future__ import annotations

import argparse
import math
import random
import sys
import uuid
from collections import defaultdict
from copy import copy
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

from check import AS_OF, RATIOS, check, read

ROOT = Path(__file__).resolve().parents[4]
TEMPLATE = ROOT / "data" / "ScoutSort_Synthetic_Data_v5.xlsx"
STAMP = "2026-12-10T00:00:00Z"
JUNE_2027 = datetime(2027, 6, 30)

SQUAD = ["GK", "GK", "CB", "CB", "CB", "LB", "RB", "LWB|RWB", "DM", "DM", "CM", "CM", "CM", "AM", "LM|RM",
         "ST", "ST", "CF", "LW", "RW"]
TYPE = {"GK": "Goalkeeper"} | dict.fromkeys(["CB", "LB", "RB", "LWB", "RWB"], "Defender") | dict.fromkeys(
    ["DM", "CM", "AM", "LM", "RM"], "Midfielder") | dict.fromkeys(["ST", "CF", "LW", "RW"], "Forward")
ALSO_PLAYS = {"CB": ["LB", "RB", "DM"], "LB": ["LM", "CB", "LWB"], "RB": ["RWB", "RM", "CB"], "LWB": ["LM", "LB"],
              "RWB": ["RM", "RB"], "DM": ["CM", "CB"], "CM": ["DM", "AM", "LM", "RM"], "AM": ["CM", "LW", "CF", "DM"],
              "LM": ["LB", "CM", "LW"], "RM": ["RB", "CM", "RW"], "ST": ["CF", "LW", "RW"], "CF": ["AM", "ST"],
              "LW": ["ST", "LM", "RW"], "RW": ["ST", "LW", "RM"]}

# Averages measured in v5. Volumes are per 90 in the strongest league, the rest are shares.
COLUMNS = ("shots", "on_target", "conversion", "key_passes", "passes", "pass_share", "tackles", "tackle_share",
           "dribbles", "dribble_share", "duels", "duel_share", "interceptions", "distance", "carries")
RATES = {p: dict(zip(COLUMNS, v)) for p, v in {
    "CB": (.63, .38, .23, .22, 55, .865, 2.9, .59, .39, .56, 10.5, .53, 1.64, 9.9, .95),
    "LB": (.50, .39, .20, .95, 47, .837, 3.2, .62, 1.36, .50, 10.3, .54, 1.28, 10.8, 2.4),
    "RB": (.50, .36, .22, .90, 45, .82, 3.3, .60, 1.45, .51, 11.0, .53, 1.23, 10.8, 2.4),
    "LWB": (.72, .37, .24, 1.0, 43, .81, 2.8, .58, 1.55, .51, 10.7, .50, 1.0, 11.2, 2.9),
    "RWB": (.60, .33, .24, 1.1, 46, .79, 3.3, .61, 1.5, .50, 10.9, .53, 1.2, 11.1, 3.0),
    "DM": (.65, .36, .24, .75, 57, .865, 4.7, .62, .70, .54, 12.4, .55, 1.72, 11.4, 1.6),
    "CM": (1.18, .36, .24, 1.25, 56, .85, 3.6, .62, 1.3, .52, 10.9, .55, 1.31, 11.6, 2.25),
    "AM": (2.15, .41, .26, 2.0, 49, .81, 2.35, .57, 3.15, .54, 10.6, .53, .70, 10.9, 3.3),
    "LM": (1.4, .36, .31, 1.45, 37, .79, 2.5, .59, 2.5, .56, 9.8, .55, .80, 11.2, 3.1),
    "RM": (1.4, .40, .32, 1.45, 40, .79, 2.4, .56, 2.8, .57, 9.9, .54, .75, 11.2, 3.2),
    "LW": (2.35, .38, .31, 1.6, 32, .76, 1.8, .56, 4.0, .54, 10.0, .52, .42, 10.6, 3.7),
    "RW": (2.6, .37, .33, 1.65, 35, .78, 1.8, .58, 4.1, .57, 10.4, .54, .46, 10.6, 4.1),
    "CF": (2.75, .42, .37, 1.25, 30, .74, 1.5, .53, 2.3, .53, 11.1, .51, .32, 10.2, 2.3),
    "ST": (3.1, .40, .35, 1.05, 25, .73, 1.3, .52, 2.1, .56, 11.8, .51, .31, 10.1, 1.9),
    "GK": (0, 0, 0, 0, 31, .78, 0, 0, 0, 0, 1.05, .70, .15, 5.3, 0)}.items()}
INFLATED = {"shots", "key_passes", "tackles", "dribbles", "interceptions", "carries"}
SKILL_SPREAD = {"shots": .2, "key_passes": .22, "passes": .17, "tackles": .17, "dribbles": .2, "duels": .08,
                "interceptions": .18, "distance": .02, "carries": .2}

INJURIES = {"Back spasm": (3, 20, 20), "Hamstring": (14, 45, 15), "Shoulder dislocation": (20, 55, 13),  # days, how common
            "Calf strain": (8, 30, 12), "Achilles tendinopathy": (15, 60, 12), "Thigh contusion": (3, 14, 11),
            "Ankle sprain": (7, 40, 11), "Groin": (7, 30, 10), "Concussion": (6, 20, 9), "Illness": (3, 10, 7),
            "Knee ligament (MCL)": (40, 90, 6), "ACL rupture": (170, 240, 4), "Metatarsal fracture": (45, 90, 4)}
WAGES = [8700, 5550, 3400, 1950, 1200]  # average by league, strongest first

# The named cases from the UAT. Stats are per 90 as recorded, so Finn Tamsin's already include his league's inflation.
# `league` and `team` are positions in their sheets, strongest first.
SCENARIOS = {
    "Finn Tamsin": dict(
        league=4, team=0, position="CM", born=datetime(2005, 8, 16), foot="RIGHT", height=186, proficiency=93.91, also={},
        wage=2100, start=datetime(2024, 7, 1), minutes=979, matches=16, goals=2, assists=3, yellows=3, injuries=[],
        stats=(.85, .42, 0, 1.65, 84, .885, 6.7, .66, 1.8, .50, 13.3, .55, 2.94, 11.5, 6.25)),
    "Nico Ulmer": dict(
        league=1, team=0, position="AM", born=datetime(2005, 6, 18), foot="RIGHT", height=177, proficiency=90.27,
        also={"CM": 78.0, "DM": 70.0}, wage=10950, start=datetime(2023, 7, 1), minutes=965, matches=17, goals=3, assists=4,
        yellows=1, injuries=[("Concussion", datetime(2025, 1, 10), 19), ("Back spasm", datetime(2024, 10, 2), 4)],
        stats=(1.6, .50, 0, 2.6, 65, .865, 4.9, .60, 2.05, .70, 11.7, .61, 1.6, 10.9, 3.6)),
    "Emre Dunmore": dict(
        league=2, team=0, position="DM", born=datetime(2004, 3, 24), foot="BOTH", height=180, proficiency=86.82, also={},
        wage=5150, start=datetime(2025, 7, 1), minutes=487, matches=8, goals=1, assists=1, yellows=1,
        injuries=[("Knee ligament (MCL)", datetime(2026, 7, 20), 77)],
        stats=(.92, .40, 0, 1.66, 86, .94, 5.5, .70, .55, .40, 13.5, .56, 2.6, 11.3, 4.0)),
    "Xavi Grantly": dict(
        league=0, team=0, position="CM", born=datetime(2005, 1, 20), foot="LEFT", height=187, proficiency=88.68, also={},
        wage=20300, start=datetime(2025, 7, 1), minutes=742, matches=12, goals=2, assists=2, yellows=2,
        injuries=[("Back spasm", datetime(2025, 7, 20), 12), ("Hamstring", datetime(2025, 10, 6), 38)],
        stats=(1.1, .55, 0, 1.5, 82, .885, 4.75, .69, 1.7, .50, 12.6, .56, 2.43, 11.5, 4.5)),
    "Pablo Treviso": dict(
        league=1, team=1, position="GK", born=datetime(2003, 8, 6), foot="RIGHT", height=190, proficiency=92.9, also={},
        wage=8350, start=datetime(2025, 7, 1), minutes=1530, matches=17, goals=0, assists=0, yellows=0, injuries=[], stats=None),
}


class Generator:
    def __init__(self, seed: int, base: dict[str, list[dict]]):
        self.rng, self.seed = random.Random(seed), seed
        self.leagues, self.seasons, self.teams = base["leagues"], base["seasons"], base["teams"]
        self.out = {t: base[t] for t in ("leagues", "seasons", "teams", "performance_thresholds", "kpi_definitions")}
        parts = [p["player_name"].split(" ", 1) for p in base["players"]]
        # Accents and apostrophes check that names are escaped and shown properly.
        self.first = sorted({a for a, _ in parts} | {"Zoë", "André"})
        self.last = sorted({b for _, b in parts} | {"O'Dowdall", "Šarnov"})
        top = self.leagues[0]["league_strength"]
        # The app takes off half of the strength gap. This is the reverse, so a fair adjustment cancels it out.
        self.inflation = {x["id"]: 1 / (1 - 0.5 * (1 - x["league_strength"] / top)) for x in self.leagues}

    # ------------------------------------------------------------ small tools

    def id(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4))

    def stamps(self) -> dict:
        return {"created_at": STAMP, "updated_at": STAMP}

    def normal(self, mean: float, sd: float, low: float, high: float) -> float:
        return min(high, max(low, self.rng.gauss(mean, sd)))

    def poisson(self, mean: float) -> int:
        if mean > 30:
            return max(0, round(self.rng.gauss(mean, math.sqrt(mean))))
        k, p, stop = 0, self.rng.random(), math.exp(-mean)
        while p > stop:
            k, p = k + 1, p * self.rng.random()
        return k

    def hits(self, tries: int, share: float) -> int:
        return sum(self.rng.random() < share for _ in range(tries))

    def spread(self, total: int, parts: int) -> list[int]:
        """Match minutes between 17 and 90 that add up to the total."""
        out = [total // parts + (i < total % parts) for i in range(parts)]
        for _ in range(parts * 6):
            i, j = self.rng.sample(range(parts), 2)
            move = self.rng.randint(0, 12)
            if out[i] + move <= 90 and out[j] - move >= 17:
                out[i], out[j] = out[i] + move, out[j] - move
        return out

    # ------------------------------------------------------- players and deals

    def players(self) -> None:
        rng, rows, used = self.rng, [], set(SCENARIOS)
        self.people: dict[str, dict] = {}
        for league_no, league in enumerate(self.leagues):
            for team_no, team in enumerate(t for t in self.teams if t["league_id"] == league["id"]):
                waiting = {n: s for n, s in SCENARIOS.items() if (s["league"], s["team"]) == (league_no, team_no)}
                for slot in SQUAD:
                    code = rng.choice(slot.split("|"))
                    name = next((n for n, s in waiting.items() if s["position"] == code), None)
                    fixed = waiting.pop(name) if name else None
                    while name is None or (name in used and not fixed):
                        name = f"{rng.choice(self.first)} {rng.choice(self.last)}"
                    used.add(name)
                    tall = {"GK": (192, 5, 185, 200), "CB": (190, 5, 182, 196)}.get(code, (177, 7, 166, 190))
                    pid = self.id()
                    row = {"id": pid, "player_name": name,
                           "date_of_birth": AS_OF - timedelta(days=int(365.25 * self.normal(25.1, 4.7, 17.1, 35.9))),
                           "primary_position": code, "team_id": team["id"], "league_id": league["id"],
                           "preferred_foot": rng.choices(["RIGHT", "LEFT", "BOTH"], [67, 26, 7])[0],
                           "height_cm": round(self.normal(*tall)), "profile_status": "ACTIVE", **self.stamps()}
                    if fixed:
                        row |= {"date_of_birth": fixed["born"], "preferred_foot": fixed["foot"], "height_cm": fixed["height"]}
                    self.people[pid] = {"row": row, "code": code, "fixed": fixed, "league_no": league_no,
                                        "team": team["id"], "league": league["id"], "spells": [], "minutes": {}}
                    rows.append(row)
        self.free = [p for p in self.people.values() if not p["fixed"]]
        self.outfield = [p for p in self.free if p["code"] != "GK"]
        for field in ("preferred_foot", "height_cm"):
            for p in rng.sample(self.outfield, 12):
                p["row"][field] = None
        # Either side of "under 24": one turned 24 on the data date, the other does so the next day.
        young = rng.sample([p for p in self.outfield if TYPE[p["code"]] == "Midfielder"], 2)
        for p, day in zip(young, (7, 8)):
            p["row"]["date_of_birth"] = datetime(2002, 12, day)
        self.out["players"] = rows

    def positions(self) -> None:
        rng, rows = self.rng, []
        versatile = [p["row"]["id"] for p in rng.sample(self.outfield, 190)]
        extra = dict.fromkeys(versatile[:150], 1) | dict.fromkeys(versatile[150:], 2)
        for pid, p in self.people.items():
            if p["fixed"]:
                codes = {p["code"]: p["fixed"]["proficiency"], **p["fixed"]["also"]}
            else:
                codes = {p["code"]: round(self.normal(77, 6.8, 58, 97), 2)}
                for code in rng.sample(ALSO_PLAYS.get(p["code"], []), extra.get(pid, 0)):
                    codes[code] = round(self.normal(59.4, 7.5, 42, 78), 2)
            for i, (code, level) in enumerate(codes.items()):
                rows.append({"id": self.id(), "player_id": pid, "position_code": code, "position_type": TYPE[code],
                             "is_primary": i == 0, "position_proficiency": level, **self.stamps()})
        for r in rng.sample([r for r in rows if not r["is_primary"] and not self.people[r["player_id"]]["fixed"]], 4):
            r["position_proficiency"] = None
        self.out["player_positions"] = rows

    def contracts(self) -> None:
        rng, rows = self.rng, []
        for pid, p in self.people.items():
            year = rng.choices(range(2027, 2032), [26, 27, 21, 16, 10])[0]
            row = {"id": self.id(), "player_id": pid, "contract_start_date": datetime(rng.randint(2023, 2026), 7, 1),
                   "contract_end_date": datetime(year, 6, 30), "currency": "EUR", "contract_status": "ACTIVE",
                   "estimated_weekly_wage": max(500, 50 * round(WAGES[p["league_no"]] * math.exp(rng.gauss(-.04, .3)) / 50)),
                   **self.stamps()}
            if p["fixed"]:
                row |= {"contract_start_date": p["fixed"]["start"], "contract_end_date": JUNE_2027,
                        "estimated_weekly_wage": p["fixed"]["wage"]}
            p["contract"] = row
            rows.append(row)
        picked = rng.sample(self.outfield, 35)
        for p in picked[:22]:
            p["contract"]["estimated_weekly_wage"] = None
        for p in picked[22:31]:
            p["contract"]["contract_start_date"] = None
        # Either side of "within 12 months", and two deals about to run out.
        for p, end in zip(picked[31:], [datetime(2027, 12, 7), datetime(2027, 12, 8)] + [datetime(2026, 12, 31)] * 2):
            p["contract"] |= {"contract_start_date": datetime(2025, 7, 1), "contract_end_date": end}
        taken = {p["row"]["id"] for p in picked}
        top = next(p for p in self.outfield if p["league_no"] == 0 and p["row"]["id"] not in taken)
        top["contract"]["estimated_weekly_wage"] = 10000
        # A first-choice keeper one year over the usual age limit, so a short keeper search has a near miss to show.
        keeper = next(p for p in self.free if p["code"] == "GK" and p["league_no"] == 2)
        keeper["row"]["date_of_birth"] = datetime(2001, 10, 14)
        keeper["contract"] |= {"contract_end_date": JUNE_2027, "contract_start_date": datetime(2025, 7, 1),
                               "estimated_weekly_wage": 4200}
        keeper["first_choice"] = True
        self.out["player_contracts"] = rows

    def injuries(self) -> None:
        """Before the line-ups, so that nobody plays while injured."""
        rng, rows = self.rng, []

        def add(p: dict, kind: str, when: datetime, days: int | None, status: str = "RECOVERED") -> None:
            back = when + timedelta(days=days) if days else None
            rows.append({"id": self.id(), "player_id": p["row"]["id"], "injury_type": kind, "injury_date": when,
                         "recovery_date": back, "days_unavailable": days, "injury_status": status, **self.stamps()})
            if status != "UNKNOWN":
                p["spells"].append((when, back or datetime.max))

        for p in self.people.values():
            for kind, when, days in p["fixed"]["injuries"] if p["fixed"] else []:
                add(p, kind, when, days)
        hurt = rng.sample(self.outfield, 92)
        for p in hurt[:4]:
            add(p, rng.choice(["Hamstring", "ACL rupture", "Ankle sprain"]), AS_OF - timedelta(days=rng.randint(10, 50)),
                None, "ONGOING")
        for p in hurt[4:7]:
            add(p, rng.choice(["Groin", "Calf strain"]), datetime(2025, 1, 1) + timedelta(days=rng.randint(0, 400)),
                None, "UNKNOWN")
        kinds, first_day = list(INJURIES), datetime(2024, 7, 1)
        while len(rows) < 134:
            p = rng.choice(hurt[7:])
            kind = rng.choices(kinds, [INJURIES[k][2] for k in kinds])[0]
            days = rng.randint(*INJURIES[kind][:2])
            when = first_day + timedelta(days=rng.randint(0, (AS_OF - first_day).days - days))
            if all(when > b or when + timedelta(days=days) < a for a, b in p["spells"]):
                add(p, kind, when, days)
        self.out["player_injuries"] = rows

    # ---------------------------------------------------------------- matches

    def fixtures(self) -> None:
        """Five teams, eight round robins: 40 match weeks of two matches, with one team resting each week."""
        rng, rows = self.rng, []
        for league, season in zip(self.leagues, self.seasons):
            ids = [t["id"] for t in self.teams if t["league_id"] == league["id"]]
            rng.shuffle(ids)
            first = season["start_date"] + timedelta(days=1)
            for week in range(1, 41):
                turn, flip = (week - 1) % 5, ((week - 1) // 5) % 2
                wheel = ids[turn:] + ids[:turn]  # the first one rests
                if week <= 23:
                    day = first + timedelta(days=round((AS_OF - timedelta(days=1) - first).days * (week - 1) / 22))
                else:
                    day = datetime(2026, 12, 12) + timedelta(days=10 * (week - 24))
                for a, b in ((wheel[1], wheel[4]), (wheel[2], wheel[3])):
                    home, away = (b, a) if flip else (a, b)
                    rows.append({"id": self.id(), "season_id": season["id"], "league_id": league["id"], "matchweek": week,
                                 "match_date": day, "home_team_id": home, "away_team_id": away, "home_score": None,
                                 "away_score": None, "match_status": "COMPLETED" if week <= 23 else "SCHEDULED", **self.stamps()})
        for m in rng.sample([m for m in rows if m["match_status"] == "SCHEDULED"], 2):
            m["match_status"] = "POSTPONED"
        self.out["matches"] = rows
        self.done = [m for m in rows if m["match_status"] == "COMPLETED"]

    def line_ups(self) -> None:
        rng = self.rng
        usable = [p for p in self.outfield if not p["spells"]]
        *rest, edge = rng.sample(usable, 23)  # the last one plays exactly 540 minutes, the usual limit
        unused = {p["row"]["id"] for p in rest}
        bench_only = set(rng.sample([t["id"] for t in self.teams], 4))  # their second keeper hasn't played
        for team in self.teams:
            games = [m for m in self.done if team["id"] in (m["home_team_id"], m["away_team_id"])]
            squad = [p for p in self.people.values() if p["team"] == team["id"]]
            keepers = sorted((p for p in squad if p["code"] == "GK"),
                             key=lambda p: (not p["fixed"], not p.get("first_choice"), p["row"]["id"]))
            settled = keepers[0]["fixed"] or keepers[0].get("first_choice")
            first = 17 if settled else len(games) if team["id"] in bench_only else rng.randint(13, len(games) - 1)
            starts = set(rng.sample(range(len(games)), first))
            for i, m in enumerate(games):
                keepers[i not in starts]["minutes"][m["id"]] = 90

            protected = set()
            for p in squad:
                if p["code"] == "GK" or p["row"]["id"] in unused:
                    continue
                fit = [m for m in games if not any(a <= m["match_date"] <= b for a, b in p["spells"])]
                if p["fixed"] or p is edge:
                    total, count = (p["fixed"]["minutes"], p["fixed"]["matches"]) if p["fixed"] else (540, 9)
                    for m, minutes in zip(rng.sample(fit, count), self.spread(total, count)):
                        p["minutes"][m["id"]] = minutes
                    protected.add(p["row"]["id"])
                    continue
                chance, typical = self.normal(.59, .19, .04, .95), self.normal(59, 8, 35, 82)
                for m in fit:
                    if rng.random() < chance:
                        p["minutes"][m["id"]] = round(self.normal(typical, 15, 17, 90))
            for m in games:  # ten outfield places, and at most five substitutes
                on = [p for p in squad if p["code"] != "GK" and m["id"] in p["minutes"]]
                while sum(p["minutes"][m["id"]] for p in on) > 900 or len(on) > 15:
                    p = rng.choice([p for p in on if p["row"]["id"] not in protected])
                    on = [x for x in on if x is not p]
                    del p["minutes"][m["id"]]

    def skills(self) -> None:
        """How each player differs from the average. Independent of name, team and demographics."""
        for p in self.people.values():
            fixed = p["fixed"]
            p["named"] = bool(fixed and fixed["stats"])
            if p["named"]:
                p["rates"], p["keeper"] = dict(zip(COLUMNS, fixed["stats"])), 1.0
                continue
            p["rates"] = {}
            for stat, value in RATES[p["code"]].items():
                if stat in SKILL_SPREAD:
                    value *= math.exp(self.rng.gauss(0, SKILL_SPREAD[stat]))
                    value *= self.inflation[p["league"]] if stat in INFLATED else 1
                elif value:
                    value = min(.95, max(.05, value + self.rng.gauss(0, .03)))
                p["rates"][stat] = value
            p["keeper"] = .85 if fixed else math.exp(self.rng.gauss(0, .15))  # under 1 lets in fewer

    def play(self) -> None:
        """Shots first, then goals, then what the keeper at the other end faced, so both teams' rows agree."""
        rng, rows, carry = self.rng, [], defaultdict(float)
        by_team = defaultdict(list)
        for p in self.people.values():
            by_team[p["team"]].append(p)
            p["rows"] = []
        scoring, assisting = {}, {}  # the matches in which a named player scores or assists
        for pid, p in self.people.items():
            if p["named"]:
                goals, assists = p["fixed"]["goals"], p["fixed"]["assists"]
                days = rng.sample(sorted(p["minutes"]), goals + assists)
                scoring[pid], assisting[pid] = set(days[:goals]), set(days[goals:])

        def steady(key: tuple, expected: float, most: float = math.inf) -> int:
            """Named players get their average without luck, so the UAT can rely on them."""
            carry[key] += expected
            whole = max(0, int(min(most, carry[key] + .5)))
            carry[key] -= whole
            return whole

        def count(p: dict, stat: str, minutes: int) -> int:
            mean = p["rates"][stat] * minutes / 90
            return steady((p["row"]["id"], stat), mean) if p["named"] else self.poisson(mean)

        def won(p: dict, tries: int, share: str) -> int:
            chance = p["rates"][share]
            return steady((p["row"]["id"], share), tries * chance, tries) if p["named"] else self.hits(tries, chance)

        def add_goal(r: dict) -> None:
            r["goals"] += 1
            r["shots_on_target"] = max(r["shots_on_target"], r["goals"])
            r["total_shots"] = max(r["total_shots"], r["shots_on_target"])

        for m in self.done:
            sides = {}
            for team in (m["home_team_id"], m["away_team_id"]):
                side = sides[team] = []
                for p in by_team[team]:
                    minutes = p["minutes"].get(m["id"])
                    if minutes is None:
                        continue
                    r = {"id": self.id(), "player_id": p["row"]["id"], "match_id": m["id"], "team_id": team,
                         "minutes_played": minutes, "goals": 0, "assists": 0}
                    r["total_shots"] = count(p, "shots", minutes)
                    r["shots_on_target"] = won(p, r["total_shots"], "on_target")
                    r["passes_attempted"] = max(1, count(p, "passes", minutes))
                    r["passes_completed"] = won(p, r["passes_attempted"], "pass_share")
                    r["key_passes"] = count(p, "key_passes", minutes)
                    for tried, made, tries, share in (("tackles_attempted", "tackles_won", "tackles", "tackle_share"),
                                                      ("dribbles_attempted", "dribbles_completed", "dribbles", "dribble_share"),
                                                      ("duels_total", "duels_won", "duels", "duel_share")):
                        r[tried] = count(p, tries, minutes)
                        r[made] = won(p, r[tried], share)
                    r["interceptions"] = count(p, "interceptions", minutes)
                    r["distance_covered_km"] = round(p["rates"]["distance"] * minutes / 90 * self.normal(1, .04, .88, 1.12), 2)
                    r |= {"shots_on_target_faced": None, "saves": None, "goals_conceded": None, **self.stamps()}
                    side.append((p, r))
                    p["rows"].append(r)
                    rows.append(r)
            for team, other in ((m["home_team_id"], m["away_team_id"]), (m["away_team_id"], m["home_team_id"])):
                side = sides[team]
                keeper, facing = next((p, r) for p, r in sides[other] if p["code"] == "GK")
                for p, r in side:
                    if not p["named"]:
                        r["goals"] = self.hits(r["shots_on_target"], p["rates"]["conversion"] * keeper["keeper"])
                    elif m["id"] in scoring[p["row"]["id"]]:
                        add_goal(r)
                others = [(p, r) for p, r in side if not p["named"] and p["code"] != "GK"]
                makers = [r for p, r in side if m["id"] in assisting.get(p["row"]["id"], ())]
                while sum(r["goals"] for _, r in side) < len(makers):  # a named player's assist needs a scorer
                    add_goal(rng.choice(others)[1])
                scorers = [r for _, r in side for _ in range(r["goals"])]
                for n, scorer in enumerate(scorers):
                    if n < len(makers):
                        makers[n]["assists"] += 1
                    elif (free := [(p, r) for p, r in others if r is not scorer]) and rng.random() < .78:
                        shares = [p["rates"]["key_passes"] * r["minutes_played"] for p, r in free]
                        rng.choices([r for _, r in free], shares)[0]["assists"] += 1
                for _, r in side:
                    r["key_passes"] = max(r["key_passes"], r["assists"])
                    r["passes_completed"] = max(r["passes_completed"], r["key_passes"])
                    r["passes_attempted"] = max(r["passes_attempted"], r["passes_completed"])
                goals, on_target = (sum(r[c] for _, r in side) for c in ("goals", "shots_on_target"))
                facing |= {"shots_on_target_faced": on_target, "goals_conceded": goals, "saves": on_target - goals}
                m["home_score" if team == m["home_team_id"] else "away_score"] = goals
        for r in rows:
            for ratio, (top, bottom) in RATIOS.items():
                r[ratio] = round(100 * r[top] / r[bottom], 2) if r[bottom] else None
        self.out["player_match_stats"] = rows

    # ----------------------------------------------------------------- season

    def totals(self) -> None:
        rng = self.rng
        season = {s["league_id"]: s for s in self.seasons}
        field, keeping, cards = [], [], []
        for pid, p in self.people.items():
            rows, s = p["rows"], season[p["league"]]

            def total(c: str) -> int:
                return sum(r[c] or 0 for r in rows)
            minutes = p["total"] = total("minutes_played")
            row = {"id": self.id(), "player_id": pid, "season_id": s["id"], "period_start_date": s["start_date"],
                   "period_end_date": AS_OF, "matches_played": len(rows), "minutes_played": minutes, **self.stamps()}
            if p["code"] == "GK":
                saves, conceded = total("saves"), total("goals_conceded")
                row |= {"goals_conceded": conceded, "saves": saves, "shots_faced": saves + conceded,
                        "clean_sheets": sum(r["goals_conceded"] == 0 for r in rows),
                        "penalties_saved": rng.choices([0, 1, 2], [86, 12, 2])[0] if saves >= 2 else 0,
                        "save_percentage": round(100 * saves / (saves + conceded), 2) if saves + conceded else None}
                keeping.append(row)
            else:
                carries = p["rates"]["carries"] * minutes / 90
                row |= {"goals": total("goals"), "assists": total("assists"), "passes_completed": total("passes_completed"),
                        "pass_accuracy": round(100 * total("passes_completed") / total("passes_attempted"), 2) if rows else None,
                        "tackles": total("tackles_won"), "interceptions": total("interceptions"),
                        "progressive_carries": round(carries) if p["named"] else self.poisson(carries)}
                field.append(row)
            share = minutes / 90 * (.1 if p["code"] == "GK" else 1)
            yellow = p["fixed"]["yellows"] if p["fixed"] else min(4, self.poisson(.17 * share))
            red = int(not p["fixed"] and rng.random() < .006 * share)
            second = int(not p["fixed"] and not red and rng.random() < .0015 * share)
            p["card"] = {
                "disciplinary_id": self.id(), "player_id": pid, "season_id": s["id"], "league_id": p["league"],
                "team_id": p["team"], "period_start_date": s["start_date"], "period_end_date": AS_OF,
                "yellow_cards": yellow, "red_cards": red, "second_yellow_red_cards": second,
                "fouls_committed": max(self.poisson(1.06 * share), yellow + red + 2 * second),
                "fouls_suffered": self.poisson(1.14 * minutes / 90), **self.stamps()}
            cards.append(p["card"])
        for r in rng.sample([r for r in keeping if r["saves"] and not self.people[r["player_id"]]["fixed"]], 5):
            r["shots_faced"] = None  # the provider still gives the percentage
        # One of each kind of suspension, whatever the dice say. These three commit the most fouls, so it fits.
        busy = sorted((p for p in self.outfield if p["total"] >= 540), key=lambda p: (-p["card"]["fouls_committed"], p["row"]["id"]))
        for p, (yellow, red, second) in zip(busy, ((5, 0, 0), (1, 1, 0), (2, 0, 1))):
            p["card"] |= {"yellow_cards": yellow, "red_cards": red, "second_yellow_red_cards": second}
        for c in cards:
            banned = int(bool(c["red_cards"] or c["second_yellow_red_cards"] or c["yellow_cards"] >= 5))
            c |= {"suspensions": banned, "suspension_matches": rng.randint(1, 3) if c["red_cards"] else banned}
        self.out |= {"player_performance": field, "goalkeeper_performance": keeping, "player_disciplinary_stats": cards}

    def demographics(self) -> None:
        """Last, and from its own random numbers, so it can't be linked to anything else in the workbook."""
        rng = random.Random(f"demographics-{self.seed}")

        def label(kind: str, options: str) -> str | None:
            return None if rng.random() < .08 else f"Synthetic {kind} category {rng.choice(options)}"
        self.out["player_demographics"] = [
            {"id": str(uuid.UUID(int=rng.getrandbits(128), version=4)), "player_id": pid, "ethnicity": label("ethnicity", "ABCDE"),
             "race": label("race", "ABCD"), "data_source": "SYNTHETIC_TEST_DATA", "is_synthetic": True, **self.stamps()}
            for pid in self.people]

    def run(self) -> dict[str, list[dict]]:
        for step in (self.players, self.positions, self.contracts, self.injuries, self.fixtures, self.line_ups, self.skills,
                     self.play, self.totals, self.demographics):
            step()
        return self.out


def save(data: dict[str, list[dict]], template: Path, out: Path, seed: int) -> None:
    book = openpyxl.load_workbook(template)
    for name in ("matches", "players", "player_positions", "player_performance", "goalkeeper_performance", "player_match_stats",
                 "player_contracts", "player_injuries", "player_disciplinary_stats", "player_demographics"):
        ws = book[name]
        header = [c.value for c in ws[1]]
        # The first filled cell of each column sets its format, because the first row may have gaps.
        looks = []
        for column in ws.iter_cols(min_row=2):
            cell = next((c for c in column if c.value is not None), column[0])
            looks.append((copy(cell.font), copy(cell.alignment), cell.number_format))
        ws.delete_rows(2, ws.max_row)
        for i, row in enumerate(data[name], 2):
            for j, column in enumerate(header, 1):
                cell = ws.cell(i, j, row[column])
                cell.font, cell.alignment, cell.number_format = looks[j - 1]
        ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(data[name]) + 1}"
    notes = book["README"]
    for row in notes.iter_rows():
        n = row[0].row
        if row[1].value == "player_match_stats":
            notes[f"C{n}"], notes[f"E{n}"] = "4,600–5,600", f'=IF(AND(D{n}>=4600,D{n}<=5600),"Yes","No")'
        if row[0].value == "Changes in this version":
            notes[f"C{n}"] = (
                f"Generated by the scoutsort-synthetic-data skill with seed {seed}. New players, matches and statistics; leagues, "
                "teams, weights and KPIs are unchanged. Adds cases on the edge of common limits: exactly 540 minutes, birthdays "
                "on and just after 2026-12-07, contracts ending 2027-12-07 and 2027-12-08, and five yellow cards.")
    book.save(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--template", type=Path, default=TEMPLATE)
    args = parser.parse_args()
    if args.out.exists():
        print(f"{args.out} already exists. Choose another name, so no data is overwritten.")
        return 2
    data = Generator(args.seed, read(str(args.template))).run()
    rules, cases = check(data)
    if broken := [(n, p) for n, p in rules if p]:
        for n, problems in broken:
            print(f"BROKEN   {n}: {len(problems)}, such as {'; '.join(problems[:3])}")
        print("Nothing was saved.")
        return 1
    save(data, args.template, args.out, args.seed)
    missing = [n for n, count in cases if not count]
    print(f"Saved {args.out}: {len(rules)} rules hold, {len(cases) - len(missing)} of {len(cases)} cases covered"
          + (f". Missing: {', '.join(missing)}" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
