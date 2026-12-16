"""The scoutsort-synthetic-data skill: what it makes is consistent, complete and repeatable."""

import copy
import sys

import pytest

from scoutsort.config import ROOT

sys.path.insert(0, str(ROOT / "scoutsort" / "skills" / "scoutsort-synthetic-data" / "scripts"))
import generate  # noqa: E402
from check import check, read  # noqa: E402


@pytest.fixture(scope="module")
def template():
    return read(str(generate.TEMPLATE))


@pytest.fixture(scope="module")
def made(template):
    return generate.Generator(11, template).run()


def broken(data):
    return [name for name, problems in check(data)[0] if problems]


def test_every_rule_holds_and_every_case_is_covered(made):
    assert broken(made) == []
    assert [name for name, count in check(made)[1] if not count] == []


def test_the_seed_decides_the_data(template, made):
    assert generate.Generator(11, template).run() == made
    assert generate.Generator(12, template).run()["players"] != made["players"]


@pytest.mark.parametrize(("sheet", "change", "rule"), [
    ("player_injuries", {"player_id": "nobody"}, "Every link points to a row that exists"),
    ("player_contracts", {"contract_status": "EXPIRED"}, "Contracts are active"),
    ("player_demographics", {"ethnicity": "a real label"}, "Demographics are marked synthetic"),
    ("player_match_stats", {"pass_accuracy": 12.34}, "Percentages match their counts"),
])
def test_damage_is_noticed(made, sheet, change, rule):
    data = {**made, sheet: copy.deepcopy(made[sheet])}
    data[sheet][0] |= change
    assert any(name.startswith(rule) for name in broken(data))


def test_an_existing_file_is_never_overwritten(tmp_path, monkeypatch):
    out = tmp_path / "mine.xlsx"
    out.write_text("keep me")
    monkeypatch.setattr(sys, "argv", ["generate.py", "--out", str(out)])
    assert generate.main() == 2 and out.read_text() == "keep me"
