"""A small logistic-regression win-probability model for the chasing side.

State at the end of each over -> P(chase wins). Three features:
    required run rate (runs needed per 6 balls), wickets in hand, balls left (fraction of 120)

Fitted with plain batch gradient descent on standardised features (numpy only), so every
step can be explained; scikit-learn's LogisticRegression would give near-identical numbers.
The train/test split is by match, never by row, so overs from one match cannot sit on both
sides and leak the result.
"""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass

import numpy as np

FEATURES = ("required_rate", "wickets_left", "balls_left_frac")


def chase_states(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM v_chase_states ORDER BY match_id, overs_done").fetchall()]


def featurize(runs_needed, balls_left, wickets_left) -> np.ndarray:
    runs_needed = np.asarray(runs_needed, dtype=float)
    balls_left = np.asarray(balls_left, dtype=float)
    wickets_left = np.asarray(wickets_left, dtype=float)
    rrr = runs_needed * 6.0 / balls_left
    return np.column_stack([np.minimum(rrr, 36.0), wickets_left, balls_left / 120.0])


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -35, 35)))


@dataclass
class LogisticModel:
    l2: float = 0.01
    lr: float = 0.5
    epochs: int = 3000
    mean_: np.ndarray | None = None
    scale_: np.ndarray | None = None
    weights_: np.ndarray | None = None      # standardised-space weights
    bias_: float = 0.0

    def fit(self, X: np.ndarray, y: np.ndarray) -> "LogisticModel":
        X = np.asarray(X, dtype=float)
        y = np.asarray(y, dtype=float)
        self.mean_ = X.mean(axis=0)
        self.scale_ = X.std(axis=0)
        self.scale_[self.scale_ == 0] = 1.0
        Z = (X - self.mean_) / self.scale_
        n, k = Z.shape
        w = np.zeros(k)
        b = 0.0
        for _ in range(self.epochs):
            p = _sigmoid(Z @ w + b)
            err = p - y
            w -= self.lr * (Z.T @ err / n + self.l2 * w)
            b -= self.lr * err.mean()
        self.weights_, self.bias_ = w, b
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        if self.weights_ is None:
            raise RuntimeError("model is not fitted")
        Z = (np.asarray(X, dtype=float) - self.mean_) / self.scale_
        return _sigmoid(Z @ self.weights_ + self.bias_)

    def coefficients(self) -> dict[str, float]:
        """Weights per standardised feature: sign and relative size are comparable."""
        return {name: round(float(w), 3) for name, w in zip(FEATURES, self.weights_)}


def log_loss(y, p) -> float:
    y = np.asarray(y, dtype=float)
    p = np.clip(np.asarray(p, dtype=float), 1e-12, 1 - 1e-12)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier(y, p) -> float:
    return float(np.mean((np.asarray(p, dtype=float) - np.asarray(y, dtype=float)) ** 2))


def split_by_match(states: list[dict], test_share: float = 0.25) -> tuple[list[dict], list[dict]]:
    """Last ``test_share`` of matches (by match_id order) go to the test set."""
    ids = sorted({s["match_id"] for s in states})
    cut = len(ids) - max(1, math.ceil(len(ids) * test_share))
    test_ids = set(ids[cut:])
    return ([s for s in states if s["match_id"] not in test_ids],
            [s for s in states if s["match_id"] in test_ids])


def _xy(states: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    X = featurize([s["runs_needed"] for s in states], [s["balls_left"] for s in states],
                  [s["wickets_left"] for s in states])
    y = np.array([s["chase_won"] for s in states], dtype=float)
    return X, y


def calibration(y, p, bins: int = 5) -> list[dict]:
    """Mean predicted vs observed win rate in equal-width probability bins."""
    y = np.asarray(y, dtype=float)
    p = np.asarray(p, dtype=float)
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (p >= lo) & ((p < hi) if hi < 1 else (p <= hi))
        if mask.any():
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": int(mask.sum()),
                        "predicted": round(float(p[mask].mean()), 3),
                        "observed": round(float(y[mask].mean()), 3)})
    return out


def train_and_evaluate(conn: sqlite3.Connection, test_share: float = 0.25) -> dict:
    states = chase_states(conn)
    train, test = split_by_match(states, test_share)
    X_tr, y_tr = _xy(train)
    X_te, y_te = _xy(test)
    model = LogisticModel().fit(X_tr, y_tr)
    p_te = model.predict_proba(X_te)
    base = np.full_like(y_te, y_tr.mean())
    return {
        "model": model,
        "train_rows": len(train), "test_rows": len(test),
        "train_matches": len({s["match_id"] for s in train}),
        "test_matches": len({s["match_id"] for s in test}),
        "coefficients": model.coefficients(),
        "test_log_loss": round(log_loss(y_te, p_te), 4),
        "baseline_log_loss": round(log_loss(y_te, base), 4),
        "test_brier": round(brier(y_te, p_te), 4),
        "test_accuracy": round(float(((p_te >= 0.5) == (y_te == 1)).mean()), 3),
        "calibration": calibration(y_te, p_te),
        "test_match_ids": sorted({s["match_id"] for s in test}),
    }


def match_curve(conn: sqlite3.Connection, model: LogisticModel, match_id: str) -> list[dict]:
    """Win probability of the chasing side after each completed over of one match."""
    rows = [s for s in chase_states(conn) if s["match_id"] == match_id]
    if not rows:
        return []
    X, _ = _xy(rows)
    probs = model.predict_proba(X)
    return [{"overs_done": s["overs_done"], "runs_needed": s["runs_needed"],
             "wickets_left": s["wickets_left"], "win_prob": round(float(p), 3)}
            for s, p in zip(rows, probs)]
