import pytest

from cricket_lab.analysis import batter_vs_group, matchups, phase_bowling, phase_summary
from cricket_lab.db import open_db
from cricket_lab.synth import load_synthetic


def test_phase_summary_on_hand_checked_match(tiny_conn):
    rows = {r["phase"]: r for r in phase_summary(tiny_conn)}
    pp = rows["powerplay"]
    # powerplay: innings 1 over 0 (7 deliveries, 1 wide -> 6 legal) + innings 2 over 0 (2 legal)
    assert pp["balls"] == 8
    assert pp["runs"] == 13 + 15                 # 4+1w+1+1lb+0+0+6 and 6+(1nb+4)+4
    assert pp["wickets"] == 1
    # batter runs 4+1+6+6+4+4 = 25 off 9 balls faced (wide excluded, no-ball included)
    assert pp["strike_rate"] == round(100 * 25 / 9, 1)
    # bowler runs: 28 total minus 1 leg-bye = 27 over 8 legal balls
    assert pp["economy"] == round(6 * 27 / 8, 2)
    assert rows["death"]["wickets"] == 1 and rows["death"]["economy"] == 0


def test_phase_bowling_credits_only_bowler_wickets(tiny_conn):
    rows = {(r["phase"], r["bowling_group"]): r for r in phase_bowling(tiny_conn)}
    assert rows[("powerplay", "pace")]["wickets"] == 1
    assert rows[("death", "spin")]["wickets"] == 0          # the run out
    assert rows[("death", "spin")]["balls_per_wicket"] is None
    # the same rule in the matchup view: A1's bowled dismissal is an out against pace
    (row,) = batter_vs_group(tiny_conn, "A1")
    assert (row["bowling_group"], row["balls"], row["runs"], row["outs"]) == ("pace", 4, 5, 1)


@pytest.fixture(scope="module")
def synth_conn():
    conn = open_db()
    load_synthetic(conn, n_matches=60, seed=7)
    return conn


def test_synthetic_phases_follow_generator_design(synth_conn):
    rows = {r["phase"]: r for r in phase_summary(synth_conn)}
    # the generator makes death overs the most expensive and middle overs the tightest for boundaries
    assert rows["death"]["run_rate"] > rows["powerplay"]["run_rate"] > rows["middle"]["run_rate"]
    assert rows["middle"]["boundary_pct"] < rows["powerplay"]["boundary_pct"]


def test_matchups_detect_planted_weakness(synth_conn):
    from cricket_lab.synth import generate_matches, make_team
    import random

    rows = matchups(synth_conn, min_balls=40)
    assert rows, "expected batters with enough balls against both groups"
    # rebuild the squads with the same seed to read the hidden weakness of each batter
    rng = random.Random(7)
    weak = {p.name: p.weak_vs for c in "ABCDEF" for p in make_team(c, rng)}
    # the batters with the largest gaps should mostly be slower against their planted weakness
    top = rows[:10]
    agree = sum(1 for r in top if (r["sr_gap"] > 0) == (weak[r["batter"]] == "spin"))
    assert agree >= 7
