"""Command line: cricket-lab [--db FILE] <command> ..."""

from __future__ import annotations

import argparse
import sqlite3
import sys

from .analysis import batter_vs_group, matchups, phase_bowling, phase_summary
from .cricsheet import load_cricsheet_dir
from .db import open_db
from .report import write_report
from .synth import load_synthetic
from .winprob import match_curve, train_and_evaluate


def _print_table(rows: list[dict], cols: list[str]) -> None:
    if not rows:
        print("(no rows)")
        return
    widths = [max(len(c), *(len(str(r[c])) for r in rows)) for c in cols]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    for r in rows:
        print("  ".join(str(r[c]).ljust(w) for c, w in zip(cols, widths)))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cricket-lab", description=__doc__)
    p.add_argument("--db", default="cricket.db", help="SQLite file (default cricket.db)")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="load synthetic matches")
    g.add_argument("--matches", type=int, default=200)
    g.add_argument("--seed", type=int, default=7)

    c = sub.add_parser("load-cricsheet", help="load a folder of Cricsheet ball-by-ball CSV files")
    c.add_argument("folder")
    c.add_argument("--bowling-types", help="CSV with player,bowling_type")

    sub.add_parser("phases", help="phase summary and pace/spin bowling by phase")

    m = sub.add_parser("matchups", help="batters with the largest pace/spin strike-rate gaps")
    m.add_argument("--min-balls", type=int, default=40)
    m.add_argument("--top", type=int, default=10)
    m.add_argument("--batter", help="show one batter against each bowling group")

    w = sub.add_parser("winprob", help="train and evaluate the win-probability model")
    w.add_argument("--match", help="also print the over-by-over curve for this match")

    r = sub.add_parser("report", help="write the HTML report")
    r.add_argument("--out", default="out/report.html")

    a = p.parse_args(argv)
    conn = open_db(a.db)

    if a.cmd == "generate":
        try:
            n = load_synthetic(conn, a.matches, a.seed)
        except sqlite3.IntegrityError:
            print(f"{a.db} already holds synthetic matches; use a new --db file", file=sys.stderr)
            return 1
        print(f"loaded {n} synthetic matches into {a.db}")
    elif a.cmd == "load-cricsheet":
        n = load_cricsheet_dir(conn, a.folder, a.bowling_types)
        print(f"loaded {n} Cricsheet matches into {a.db}")
    elif a.cmd == "phases":
        _print_table(phase_summary(conn), ["phase", "balls", "runs", "wickets", "run_rate",
                                           "strike_rate", "economy", "dot_pct", "boundary_pct"])
        print()
        _print_table(phase_bowling(conn), ["phase", "bowling_group", "balls", "economy",
                                           "wickets", "balls_per_wicket"])
    elif a.cmd == "matchups":
        if a.batter:
            _print_table(batter_vs_group(conn, a.batter),
                         ["batter", "bowling_group", "balls", "runs", "outs", "strike_rate", "dot_pct"])
        else:
            _print_table(matchups(conn, a.min_balls)[: a.top],
                         ["batter", "batting_team", "pace_balls", "pace_sr", "spin_balls", "spin_sr", "sr_gap"])
    elif a.cmd == "winprob":
        res = train_and_evaluate(conn)
        for k in ("train_matches", "test_matches", "test_accuracy", "test_log_loss",
                  "baseline_log_loss", "test_brier", "coefficients"):
            print(f"{k:18} {res[k]}")
        if a.match:
            print()
            _print_table(match_curve(conn, res["model"], a.match),
                         ["overs_done", "runs_needed", "wickets_left", "win_prob"])
    elif a.cmd == "report":
        summary = write_report(conn, a.out)
        print(f"wrote {a.out} ({summary['matches']} matches, model test accuracy "
              f"{summary['model']['test_accuracy']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
