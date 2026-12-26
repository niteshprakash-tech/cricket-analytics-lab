from collections import Counter

from cricket_lab.db import open_db
from cricket_lab.synth import OVER_PLAN, generate_matches, load_synthetic, outcome_probs, Player


def test_over_plan_follows_t20_bowling_rules():
    counts = Counter(OVER_PLAN)
    assert len(OVER_PLAN) == 20 and max(counts.values()) == 4
    assert all(a != b for a, b in zip(OVER_PLAN, OVER_PLAN[1:]))   # nobody bowls consecutive overs


def test_generator_is_deterministic_for_a_seed():
    a, _ = generate_matches(3, seed=11)
    b, _ = generate_matches(3, seed=11)
    c, _ = generate_matches(3, seed=12)
    assert [m.innings[0].runs for m in a] == [m.innings[0].runs for m in b]
    assert [m.innings[0].deliveries for m in a] != [m.innings[0].deliveries for m in c]


def test_innings_respect_cricket_limits():
    matches, _ = generate_matches(20, seed=3)
    for m in matches:
        first, second = m.innings
        assert second.target == first.runs + 1
        for inn in m.innings:
            legal = sum(1 for d in inn.deliveries if d.legal)
            assert legal <= 120 and inn.wickets <= 10
            # an innings stops early only on 10 wickets or (chase) reaching the target
            if legal < 120:
                assert inn.wickets == 10 or (inn.target and inn.runs >= inn.target)
        if second.runs >= second.target:
            assert m.winner == second.batting_team
        elif second.runs == first.runs:
            assert m.winner is None
        else:
            assert m.winner == first.batting_team


def test_outcome_probabilities_sum_to_one_and_react_to_matchup():
    bat = Player("X01", 1.0, weak_vs="spin")
    pace = Player("Y08", 0.7, "pace", "right-arm pace")
    spin = Player("Y10", 0.7, "pace", "leg-spin")
    for over in (0, 10, 19):
        assert abs(sum(outcome_probs(over, bat, pace)) - 1) < 1e-9
    # weak against spin -> higher wicket chance against the spinner
    assert outcome_probs(10, bat, spin)[6] > outcome_probs(10, bat, pace)[6]
    # chase pressure -> more boundaries and more wickets
    calm, pressed = outcome_probs(10, bat, pace, 1.0), outcome_probs(10, bat, pace, 1.5)
    assert pressed[4] > calm[4] and pressed[6] > calm[6]


def test_load_synthetic_fills_tables():
    conn = open_db()
    assert load_synthetic(conn, n_matches=5, seed=1) == 5
    assert conn.execute("SELECT COUNT(*) FROM innings").fetchone()[0] == 10
    assert conn.execute("SELECT COUNT(*) FROM players").fetchone()[0] == 66
    unknown_bowlers = conn.execute(
        "SELECT COUNT(DISTINCT bowler) FROM v_deliveries WHERE bowling_group = 'unknown'").fetchone()[0]
    assert unknown_bowlers == 0
