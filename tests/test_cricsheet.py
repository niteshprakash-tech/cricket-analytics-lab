from pathlib import Path

import pytest

from cricket_lab.cricsheet import load_cricsheet_dir, parse_match_csv
from cricket_lab.db import open_db

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample_cricsheet"


def test_parse_sample_match():
    m = parse_match_csv(SAMPLE / "900001.csv", SAMPLE / "900001_info.csv")
    first, second = m.innings
    assert (m.match_id, m.match_date, m.winner) == ("900001", "2026-04-05", "North XI")
    assert (first.runs, first.wickets) == (21, 2)
    assert (second.runs, second.wickets, second.target) == (17, 2, 22)
    # 0.7 is the seventh delivery of over 0 (one wide); ball_seq follows row order
    assert [d.ball_seq for d in first.deliveries if d.over_no == 0] == [1, 2, 3, 4, 5, 6, 7]
    assert sum(d.legal for d in first.deliveries) == 12


def test_winner_derived_from_runs_without_info(tmp_path):
    (tmp_path / "900001.csv").write_text((SAMPLE / "900001.csv").read_text())
    m = parse_match_csv(tmp_path / "900001.csv", tmp_path / "missing_info.csv")
    assert m.winner == "North XI" and m.team1 == "North XI"


def test_rejects_a_file_that_is_not_cricsheet(tmp_path):
    bad = tmp_path / "x.csv"
    bad.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="missing"):
        parse_match_csv(bad)


def test_load_dir_with_bowling_types():
    conn = open_db()
    assert load_cricsheet_dir(conn, SAMPLE, SAMPLE / "bowling_types.csv") == 1
    groups = dict(conn.execute(
        "SELECT bowler, bowling_group FROM v_deliveries GROUP BY bowler").fetchall())
    assert groups == {"S Ten": "pace", "S Eleven": "spin", "N Ten": "pace", "N Eleven": "spin"}
    assert conn.execute("SELECT source FROM matches").fetchone()[0] == "cricsheet"
