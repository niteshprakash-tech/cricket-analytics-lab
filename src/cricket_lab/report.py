"""Self-contained HTML report: tables plus matplotlib charts embedded as PNG."""

from __future__ import annotations

import base64
import html
import io
import sqlite3
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from .analysis import matchups, phase_bowling, phase_summary  # noqa: E402
from .winprob import match_curve, train_and_evaluate  # noqa: E402

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
PHASES = ("powerplay", "middle", "death")


def _style(ax) -> None:
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(MUTED)
    ax.tick_params(colors=MUTED)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _png(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def chart_phase_rates(rows: list[dict]) -> str:
    fig, ax = plt.subplots(figsize=(6, 3.2))
    names = [r["phase"] for r in rows]
    vals = [r["run_rate"] for r in rows]
    bars = ax.bar(names, vals, color=BLUE, width=0.5)
    ax.bar_label(bars, labels=[f"{v:.2f}" for v in vals], color=INK, padding=3)
    ax.set_ylabel("runs per over", color=MUTED)
    ax.set_title("Run rate by phase", color=INK, loc="left")
    _style(ax)
    return _png(fig)


def chart_phase_bowling(rows: list[dict]) -> str:
    fig, ax = plt.subplots(figsize=(6, 3.2))
    width = 0.36
    for k, (group, color) in enumerate((("pace", BLUE), ("spin", ORANGE))):
        xs, ys = [], []
        for i, phase in enumerate(PHASES):
            match = [r for r in rows if r["phase"] == phase and r["bowling_group"] == group]
            if match:
                xs.append(i + (k - 0.5) * (width + 0.02))
                ys.append(match[0]["economy"])
        bars = ax.bar(xs, ys, width=width, color=color, label=group)
        ax.bar_label(bars, labels=[f"{v:.2f}" for v in ys], color=INK, padding=3, fontsize=8)
    ax.set_xticks(range(len(PHASES)), PHASES)
    ax.set_ylabel("economy (runs per over)", color=MUTED)
    ax.set_title("Economy by phase: pace vs spin", color=INK, loc="left")
    ax.legend(frameon=False)
    _style(ax)
    return _png(fig)


def chart_matchups(rows: list[dict], top: int = 10) -> str:
    rows = rows[:top][::-1]
    fig, ax = plt.subplots(figsize=(6, 0.35 * len(rows) + 1.2))
    ys = range(len(rows))
    h = 0.38
    ax.barh([y + h / 2 + 0.01 for y in ys], [r["pace_sr"] for r in rows], height=h, color=BLUE, label="vs pace")
    ax.barh([y - h / 2 - 0.01 for y in ys], [r["spin_sr"] for r in rows], height=h, color=ORANGE, label="vs spin")
    ax.set_yticks(list(ys), [r["batter"] for r in rows])
    ax.set_xlabel("strike rate", color=MUTED)
    ax.set_title("Largest pace/spin strike-rate gaps", color=INK, loc="left", pad=24)
    ax.legend(frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2)
    _style(ax)
    ax.yaxis.grid(False)
    ax.xaxis.grid(True, color=GRID, linewidth=0.8)
    return _png(fig)


def chart_curve(curve: list[dict], match_id: str) -> str:
    fig, ax = plt.subplots(figsize=(6, 3.2))
    xs = [c["overs_done"] for c in curve]
    ys = [c["win_prob"] for c in curve]
    ax.plot(xs, ys, color=AQUA, linewidth=2, marker="o", markersize=4)
    ax.axhline(0.5, color=MUTED, linewidth=0.8, linestyle="--")
    ax.set_ylim(0, 1)
    ax.set_xlim(0, 20)
    ax.set_xticks(range(0, 21, 2))
    ax.set_xlabel("overs completed in the chase", color=MUTED)
    ax.set_ylabel("P(chasing side wins)", color=MUTED)
    ax.set_title(f"Win probability, match {match_id}", color=INK, loc="left")
    _style(ax)
    return _png(fig)


def chart_calibration(cal: list[dict]) -> str:
    fig, ax = plt.subplots(figsize=(4.2, 3.6))
    ax.plot([0, 1], [0, 1], color=MUTED, linewidth=0.8, linestyle="--")
    ax.plot([c["predicted"] for c in cal], [c["observed"] for c in cal],
            color=BLUE, linewidth=2, marker="o", markersize=6)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("predicted win probability", color=MUTED)
    ax.set_ylabel("observed win rate", color=MUTED)
    ax.set_title("Calibration on hold-out matches", color=INK, loc="left")
    _style(ax)
    return _png(fig)


def _table(rows: list[dict], cols: list[str]) -> str:
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape('' if r[c] is None else str(r[c]))}</td>" for c in cols) + "</tr>"
        for r in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _img(b64: str, alt: str) -> str:
    return f'<img alt="{html.escape(alt)}" src="data:image/png;base64,{b64}">'


def pick_close_chase(conn: sqlite3.Connection, match_ids: list[str]) -> str:
    """The hold-out match with the smallest final margin makes the most readable curve."""
    best, best_margin = match_ids[0], None
    for mid in match_ids:
        row = conn.execute(
            """SELECT ABS(SUM(CASE WHEN innings_no = 1 THEN total_runs ELSE -total_runs END)) AS margin
               FROM v_deliveries WHERE match_id = ?""", (mid,)).fetchone()
        if best_margin is None or row["margin"] < best_margin:
            best, best_margin = mid, row["margin"]
    return best


def build_report(conn: sqlite3.Connection) -> tuple[str, dict]:
    counts = conn.execute(
        """SELECT COUNT(*) AS matches,
                  SUM(source = 'synthetic') AS synthetic,
                  (SELECT COUNT(*) FROM deliveries) AS deliveries
           FROM matches""").fetchone()
    phases = phase_summary(conn)
    bowling = phase_bowling(conn)
    mups = matchups(conn, min_balls=40)
    res = train_and_evaluate(conn)
    curve_id = pick_close_chase(conn, res["test_match_ids"])
    curve = match_curve(conn, res["model"], curve_id)

    synthetic_note = ""
    if counts["synthetic"]:
        synthetic_note = ("<p class='note'><strong>Synthetic data.</strong> "
                          f"{counts['synthetic']} of {counts['matches']} matches were generated by this project "
                          "(invented teams and players, hand-set probabilities). Findings describe the "
                          "generator, not real cricket.</p>")

    model_rows = [{"metric": k, "value": res[k]} for k in
                  ("train_matches", "test_matches", "train_rows", "test_rows", "test_accuracy",
                   "test_log_loss", "baseline_log_loss", "test_brier")]
    coef_rows = [{"feature": k, "standardised weight": v} for k, v in res["coefficients"].items()]

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cricket analytics lab report</title>
<style>
body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; color: {INK}; max-width: 920px;
       margin: 2rem auto; padding: 0 1rem; line-height: 1.45; }}
h1 {{ font-size: 1.6rem; }} h2 {{ font-size: 1.2rem; margin-top: 2.2rem; border-bottom: 1px solid {GRID}; }}
table {{ border-collapse: collapse; margin: .8rem 0; font-size: .88rem; }}
th, td {{ padding: .3rem .7rem; border-bottom: 1px solid {GRID}; text-align: right; }}
th:first-child, td:first-child {{ text-align: left; }}
th {{ color: {MUTED}; font-weight: 600; }}
img {{ max-width: 100%; display: block; margin: .6rem 0; }}
.note {{ background: #f6f6f6; padding: .6rem .8rem; border-left: 3px solid {MUTED}; }}
.muted {{ color: {MUTED}; font-size: .9rem; }}
</style></head><body>
<h1>Cricket analytics lab</h1>
<p class="muted">{counts['matches']} matches, {counts['deliveries']} deliveries.</p>
{synthetic_note}

<h2>1. Phase analysis</h2>
<p>Powerplay = overs 1-6, middle = 7-15, death = 16-20. Strike rate is batter runs per 100 balls
faced (wides excluded); economy is runs charged to bowlers per over (byes and leg-byes excluded).</p>
{_img(chart_phase_rates(phases), "Run rate by phase")}
{_table(phases, ["phase", "balls", "runs", "wickets", "run_rate", "strike_rate", "economy", "dot_pct", "boundary_pct"])}
{_img(chart_phase_bowling(bowling), "Economy by phase, pace vs spin")}
{_table(bowling, ["phase", "bowling_group", "balls", "runs", "wickets", "economy", "balls_per_wicket"])}

<h2>2. Batter vs bowling type</h2>
<p>Batters with at least 40 balls against both pace and spin, ordered by the size of the
strike-rate gap. Read with care: pace bowls most death overs, where everyone scores faster,
so part of every gap is phase rather than matchup.</p>
{_img(chart_matchups(mups), "Strike rate vs pace and vs spin")}
{_table(mups[:10], ["batter", "batting_team", "pace_balls", "pace_sr", "pace_outs", "spin_balls", "spin_sr", "spin_outs", "sr_gap"])}

<h2>3. Win probability for the chasing side</h2>
<p>Logistic regression on the state at each over end of the chase: required run rate, wickets in
hand and share of balls left. Trained on {res['train_matches']} matches, tested on
{res['test_matches']} unseen matches (split by match so no match is on both sides).
The baseline always predicts the training win rate.</p>
{_table(model_rows, ["metric", "value"])}
{_table(coef_rows, ["feature", "standardised weight"])}
{_img(chart_curve(curve, curve_id), "Win probability curve")}
{_img(chart_calibration(res["calibration"]), "Calibration plot")}
{_table(res["calibration"], ["bin", "n", "predicted", "observed"])}
</body></html>
"""
    summary = {
        "matches": counts["matches"], "deliveries": counts["deliveries"],
        "phases": phases, "top_matchups": mups[:5],
        "model": {k: v for k, v in res.items() if k not in ("model", "test_match_ids", "calibration")},
        "curve_match": curve_id, "curve": curve,
    }
    return page, summary


def write_report(conn: sqlite3.Connection, path: str | Path) -> dict:
    page, summary = build_report(conn)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return summary
