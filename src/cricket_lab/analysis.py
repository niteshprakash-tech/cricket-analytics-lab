"""Phase analysis and batter-vs-bowler-type matchups, read from the SQL views."""

from __future__ import annotations

import sqlite3


def _rows(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def phase_summary(conn: sqlite3.Connection) -> list[dict]:
    return _rows(conn, "SELECT * FROM v_phase_summary ORDER BY phase_order")


def phase_bowling(conn: sqlite3.Connection) -> list[dict]:
    return _rows(conn, "SELECT * FROM v_phase_bowling ORDER BY phase_order, bowling_group")


def matchups(conn: sqlite3.Connection, min_balls: int = 30) -> list[dict]:
    """Batters with at least ``min_balls`` against BOTH pace and spin, side by side.

    ``sr_gap`` = strike rate vs pace minus strike rate vs spin: a large positive value
    marks a batter who is held back by spin, a large negative one by pace.
    """
    sql = """
        SELECT p.batter, p.batting_team,
               p.balls AS pace_balls, p.strike_rate AS pace_sr, p.outs AS pace_outs,
               s.balls AS spin_balls, s.strike_rate AS spin_sr, s.outs AS spin_outs,
               ROUND(p.strike_rate - s.strike_rate, 1) AS sr_gap
        FROM v_matchups p
        JOIN v_matchups s ON s.batter = p.batter AND s.bowling_group = 'spin'
        WHERE p.bowling_group = 'pace' AND p.balls >= ? AND s.balls >= ?
        ORDER BY ABS(p.strike_rate - s.strike_rate) DESC, p.batter
    """
    return _rows(conn, sql, (min_balls, min_balls))


def batter_vs_group(conn: sqlite3.Connection, batter: str) -> list[dict]:
    return _rows(conn, "SELECT * FROM v_matchups WHERE batter = ? ORDER BY bowling_group", (batter,))
