"""Prints the shortlists for a fixed set of briefs, so a scoring change can be compared before and after.

Uses the built-in rules, so it needs no key and always gives the same answer for the same code and data.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
from scoutsort.data import load_dataset  # noqa: E402
from scoutsort.engines import RuleEngine  # noqa: E402
from scoutsort.models import ROLE_POSITIONS, Need  # noqa: E402
from scoutsort.stages.orchestration import ScoutAgent  # noqa: E402

BRIEFS = [Need(role=role) for role in ROLE_POSITIONS] + [
    Need(role="midfielder", style="wins the ball, passes forward", max_age=23, max_contract_months=12),
    Need(role="striker", style="scores goals", max_age=25),
    Need(role="goalkeeper", style="shot-stopper", max_age=24),
]


def main() -> None:
    agent = ScoutAgent(RuleEngine(), load_dataset())
    for need in BRIEFS:
        state = agent.start(f"We need a {need.role}", 10)
        agent.revise(state, need)
        agent.run(state)
        print(f"\n{need.role}" + (f", {need.style}, {need.max_age} or younger" if need.style else ", no style"))
        for c in state.shortlist.ranked:
            print(f"  {c.rank:2} {c.score:5.1f}  {c.player.name} ({c.player.league}, {c.player.minutes} min)")
        for c in state.shortlist.limited_data:
            print(f"   - {c.score:5.1f}  {c.player.name} (limited data, {c.player.minutes} min)")


if __name__ == "__main__":
    main()
