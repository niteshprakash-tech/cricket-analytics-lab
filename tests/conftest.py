import pytest

from cricket_lab.db import Delivery, Innings, Match, open_db


def tiny_match() -> Match:
    """A hand-made two-over chase whose numbers are easy to check by hand."""
    first = Innings(1, "Team A", "Team B", deliveries=[
        Delivery(0, 1, "A1", "A2", "B10", runs_batter=4),
        Delivery(0, 2, "A1", "A2", "B10", wides=1),                    # wide: not a ball faced
        Delivery(0, 3, "A1", "A2", "B10", runs_batter=1),
        Delivery(0, 4, "A2", "A1", "B10", legbyes=1),                  # leg-bye: not charged to bowler
        Delivery(0, 5, "A1", "A2", "B10"),
        Delivery(0, 6, "A1", "A2", "B10", is_wicket=True, dismissal_kind="bowled", player_out="A1"),
        Delivery(0, 7, "A3", "A2", "B10", runs_batter=6),
        Delivery(16, 1, "A2", "A3", "B11", is_wicket=True, dismissal_kind="run out", player_out="A2"),
    ])
    second = Innings(2, "Team B", "Team A", target=15, deliveries=[
        Delivery(0, 1, "B1", "B2", "A10", runs_batter=6),
        Delivery(0, 2, "B1", "B2", "A10", noballs=1, runs_batter=4),
        Delivery(0, 3, "B1", "B2", "A10", runs_batter=4),
    ])
    return Match("T1", "2026-01-01", "Ground 1", "Team A", "Team B", "Team B", "synthetic",
                 [first, second])


@pytest.fixture
def tiny_conn():
    conn = open_db()
    conn.executemany("INSERT INTO players VALUES (?, ?)", [
        ("B10", "right-arm pace"), ("B11", "leg-spin"), ("A10", "off-spin")])
    from cricket_lab.db import insert_match
    insert_match(conn, tiny_match())
    return conn
