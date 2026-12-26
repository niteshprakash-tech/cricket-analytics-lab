import sqlite3

import pytest

from cricket_lab.db import Delivery, Innings, Match, insert_match, open_db


def test_derived_view_columns(tiny_conn):
    rows = tiny_conn.execute(
        """SELECT SUM(legal_ball) legal, SUM(batter_ball) faced, SUM(total_runs) total,
                  SUM(bowler_runs) charged, SUM(bowler_wicket) bw, SUM(is_wicket) w
           FROM v_deliveries WHERE innings_no = 1""").fetchone()
    # 8 deliveries: 1 wide -> 7 legal; wide not faced -> 7 faced
    assert (rows["legal"], rows["faced"]) == (7, 7)
    assert rows["total"] == 4 + 1 + 1 + 1 + 6          # 13
    assert rows["charged"] == 12                        # leg-bye not charged
    assert (rows["bw"], rows["w"]) == (1, 2)            # run out not credited to bowler


def test_phase_and_bowling_group(tiny_conn):
    rows = dict(tiny_conn.execute(
        "SELECT bowler, phase || '/' || bowling_group FROM v_deliveries WHERE innings_no = 1 "
        "GROUP BY bowler").fetchall())
    assert rows == {"B10": "powerplay/pace", "B11": "death/spin"}


def test_constraints_reject_bad_rows():
    conn = open_db()
    bad = Match("X", "2026-01-01", None, "Team A", "Team B", "Team C", "synthetic")
    with pytest.raises(sqlite3.IntegrityError):
        insert_match(conn, bad)                          # winner not one of the two teams
    over_limit = Match("Y", "2026-01-01", None, "Team A", "Team B", None, "synthetic", [
        Innings(1, "Team A", "Team B", deliveries=[Delivery(20, 1, "a", "b", "c")])])
    with pytest.raises(sqlite3.IntegrityError):
        insert_match(conn, over_limit)                   # over 21 does not exist in T20
    # the failed inserts were rolled back as a whole
    assert conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0] == 0
