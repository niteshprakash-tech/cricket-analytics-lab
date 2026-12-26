import numpy as np
import pytest

from cricket_lab.db import open_db
from cricket_lab.synth import load_synthetic
from cricket_lab.winprob import (LogisticModel, brier, calibration, chase_states, featurize,
                                 log_loss, match_curve, split_by_match, train_and_evaluate)


def test_chase_states_on_hand_checked_match(tiny_conn):
    rows = chase_states(tiny_conn)
    # the toy chase is won inside over 1, so only the start-of-innings state remains
    assert rows == [{"match_id": "T1", "overs_done": 0, "runs_needed": 15, "balls_left": 120,
                     "wickets_left": 10, "chase_won": 1}]


def test_gradient_descent_recovers_known_coefficients():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(4000, 2))
    true_w, true_b = np.array([1.5, -2.0]), 0.3
    y = (rng.random(4000) < 1 / (1 + np.exp(-(X @ true_w + true_b)))).astype(float)
    m = LogisticModel(l2=0.0, epochs=2000).fit(X, y)
    # convert standardised weights back to raw-feature weights
    raw = m.weights_ / m.scale_
    assert np.allclose(raw, true_w, atol=0.25)


def test_metrics():
    y = [1, 0, 1, 0]
    assert log_loss(y, [0.5] * 4) == pytest.approx(np.log(2))
    assert brier(y, [1, 0, 1, 0]) == 0
    cal = calibration([0, 1, 1], [0.1, 0.9, 0.95], bins=2)
    assert cal == [{"bin": "0.0-0.5", "n": 1, "predicted": 0.1, "observed": 0.0},
                   {"bin": "0.5-1.0", "n": 2, "predicted": 0.925, "observed": 1.0}]


def test_split_is_by_match_not_by_row():
    states = [{"match_id": f"M{i}", "x": j} for i in range(8) for j in range(3)]
    train, test = split_by_match(states, 0.25)
    assert {s["match_id"] for s in test} == {"M6", "M7"}
    assert not {s["match_id"] for s in train} & {s["match_id"] for s in test}


@pytest.fixture(scope="module")
def result():
    conn = open_db()
    load_synthetic(conn, n_matches=120, seed=21)
    return conn, train_and_evaluate(conn)


def test_model_learns_sensible_directions(result):
    _, res = result
    coef = res["coefficients"]
    assert coef["required_rate"] < 0 and coef["wickets_left"] > 0
    m = res["model"]
    easy, hard = m.predict_proba(featurize([20, 80], [30, 30], [8, 3]))
    assert easy > 0.8 and hard < 0.2


def test_model_beats_constant_baseline_on_unseen_matches(result):
    _, res = result
    assert res["test_log_loss"] < res["baseline_log_loss"]
    assert res["test_accuracy"] > 0.7


def test_match_curve_is_a_probability_per_over(result):
    conn, res = result
    curve = match_curve(conn, res["model"], res["test_match_ids"][0])
    assert curve[0]["overs_done"] == 0
    assert all(0 <= c["win_prob"] <= 1 for c in curve)
    assert [c["overs_done"] for c in curve] == list(range(len(curve)))
