"""SQLite connection, schema creation and row inserts."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path


@dataclass
class Delivery:
    over_no: int
    ball_seq: int
    batter: str
    non_striker: str
    bowler: str
    runs_batter: int = 0
    wides: int = 0
    noballs: int = 0
    byes: int = 0
    legbyes: int = 0
    is_wicket: bool = False
    dismissal_kind: str | None = None
    player_out: str | None = None

    @property
    def legal(self) -> bool:
        return self.wides == 0 and self.noballs == 0

    @property
    def total_runs(self) -> int:
        return self.runs_batter + self.wides + self.noballs + self.byes + self.legbyes


@dataclass
class Innings:
    innings_no: int
    batting_team: str
    bowling_team: str
    target: int | None = None
    deliveries: list[Delivery] = field(default_factory=list)

    @property
    def runs(self) -> int:
        return sum(d.total_runs for d in self.deliveries)

    @property
    def wickets(self) -> int:
        return sum(1 for d in self.deliveries if d.is_wicket)


@dataclass
class Match:
    match_id: str
    match_date: str
    venue: str | None
    team1: str
    team2: str
    winner: str | None
    source: str
    innings: list[Innings] = field(default_factory=list)


def connect(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    sql = resources.files("cricket_lab").joinpath("schema.sql").read_text(encoding="utf-8")
    conn.executescript(sql)


def upsert_players(conn: sqlite3.Connection, bowling_types: dict[str, str]) -> None:
    """Insert players; a known bowling type replaces an earlier 'unknown'."""
    conn.executemany(
        """INSERT INTO players (player_name, bowling_type) VALUES (?, ?)
           ON CONFLICT(player_name) DO UPDATE SET bowling_type = excluded.bowling_type
           WHERE excluded.bowling_type <> 'unknown'""",
        sorted(bowling_types.items()),
    )


def insert_match(conn: sqlite3.Connection, match: Match) -> None:
    """Insert one match with its innings and deliveries in a single transaction."""
    names: set[str] = set()
    for inn in match.innings:
        for d in inn.deliveries:
            names.update((d.batter, d.non_striker, d.bowler))
    with conn:
        conn.executemany(
            "INSERT OR IGNORE INTO players (player_name) VALUES (?)", [(n,) for n in sorted(names)]
        )
        conn.execute(
            "INSERT INTO matches VALUES (?, ?, ?, ?, ?, ?, ?)",
            (match.match_id, match.match_date, match.venue, match.team1, match.team2,
             match.winner, match.source),
        )
        for inn in match.innings:
            cur = conn.execute(
                """INSERT INTO innings (match_id, innings_no, batting_team, bowling_team, target)
                   VALUES (?, ?, ?, ?, ?)""",
                (match.match_id, inn.innings_no, inn.batting_team, inn.bowling_team, inn.target),
            )
            innings_id = cur.lastrowid
            conn.executemany(
                """INSERT INTO deliveries (innings_id, over_no, ball_seq, batter, non_striker, bowler,
                       runs_batter, wides, noballs, byes, legbyes, is_wicket, dismissal_kind, player_out)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (innings_id, d.over_no, d.ball_seq, d.batter, d.non_striker, d.bowler,
                     d.runs_batter, d.wides, d.noballs, d.byes, d.legbyes, int(d.is_wicket),
                     d.dismissal_kind, d.player_out)
                    for d in inn.deliveries
                ],
            )


def open_db(path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = connect(path)
    init_schema(conn)
    return conn
