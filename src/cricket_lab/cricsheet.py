"""Loader for the open Cricsheet ball-by-ball CSV format (https://cricsheet.org).

Cricsheet's "CSV" download gives, per match, ``<id>.csv`` with one row per delivery:

    match_id,season,start_date,venue,innings,ball,batting_team,bowling_team,striker,
    non_striker,bowler,runs_off_bat,extras,wides,noballs,byes,legbyes,penalty,
    wicket_type,player_dismissed,other_wicket_type,other_player_dismissed

and ``<id>_info.csv`` with ``info,<key>,<value>`` lines (teams, date, winner, outcome ...).

Notes on the mapping:
- ``ball`` looks like ``"3.4"``; the over is the part before the dot. The part after the dot
  is not trusted as a number ("0.10" would parse as 0.1), so the order inside an over is
  taken from row order instead.
- Super-over innings (3 and above) are skipped; the model here covers the two main innings.
- Cricsheet has no bowling style, so bowlers load as 'unknown' unless a
  ``player,bowling_type`` CSV is supplied.
- Without an info file the winner is derived from runs, which is wrong for rain-affected
  (DLS) matches; with one, the recorded winner is used.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path

from .db import Delivery, Innings, Match, insert_match, upsert_players

REQUIRED = {"match_id", "start_date", "innings", "ball", "batting_team", "bowling_team",
            "striker", "non_striker", "bowler", "runs_off_bat", "wides", "noballs",
            "byes", "legbyes", "wicket_type", "player_dismissed"}


def _int(value: str | None) -> int:
    return int(value) if value not in (None, "") else 0


def read_info(path: Path) -> dict[str, list[str]]:
    info: dict[str, list[str]] = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.reader(fh):
            if len(row) >= 3 and row[0] == "info":
                info[row[1]].append(row[2])
    return info


def parse_match_csv(path: Path, info_path: Path | None = None) -> Match:
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path.name}: not a Cricsheet ball-by-ball CSV, missing {sorted(missing)}")
        rows = list(reader)
    if not rows:
        raise ValueError(f"{path.name}: no deliveries")

    innings: dict[int, Innings] = {}
    seq: dict[tuple[int, int], int] = defaultdict(int)
    for row in rows:
        inn_no = int(row["innings"])
        if inn_no > 2:
            continue
        inn = innings.setdefault(inn_no, Innings(inn_no, row["batting_team"], row["bowling_team"]))
        over_no = int(row["ball"].split(".")[0])
        seq[(inn_no, over_no)] += 1
        kind = row["wicket_type"] or None
        inn.deliveries.append(Delivery(
            over_no=over_no,
            ball_seq=seq[(inn_no, over_no)],
            batter=row["striker"],
            non_striker=row["non_striker"],
            bowler=row["bowler"],
            runs_batter=_int(row["runs_off_bat"]),
            wides=_int(row["wides"]),
            noballs=_int(row["noballs"]),
            byes=_int(row["byes"]),
            legbyes=_int(row["legbyes"]),
            is_wicket=kind is not None,
            dismissal_kind=kind,
            player_out=row["player_dismissed"] or None,
        ))

    first = innings[1]
    second = innings.get(2)
    if second is not None:
        second.target = first.runs + 1

    info = read_info(info_path) if info_path and info_path.exists() else {}
    teams = info.get("team") or info.get("teams") or [first.batting_team, first.bowling_team]
    if info:
        winner = (info.get("winner") or [None])[0]
    elif second is None:
        winner = None
    elif second.runs > first.runs:
        winner = second.batting_team
    elif second.runs < first.runs:
        winner = first.batting_team
    else:
        winner = None

    return Match(
        match_id=str(rows[0]["match_id"]),
        match_date=rows[0]["start_date"].replace("/", "-"),
        venue=rows[0].get("venue") or None,
        team1=teams[0], team2=teams[1], winner=winner, source="cricsheet",
        innings=[innings[k] for k in sorted(innings)],
    )


def read_bowling_types(path: Path) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8") as fh:
        return {r["player"]: r["bowling_type"] for r in csv.DictReader(fh)}


def load_cricsheet_dir(conn, directory: str | Path, bowling_types: str | Path | None = None) -> int:
    """Load every ``<id>.csv`` (with its ``<id>_info.csv`` if present) from a folder."""
    directory = Path(directory)
    count = 0
    for path in sorted(directory.glob("*.csv")):
        if path.stem.endswith("_info") or path.name == "bowling_types.csv":
            continue
        match = parse_match_csv(path, path.with_name(f"{path.stem}_info.csv"))
        insert_match(conn, match)
        count += 1
    if bowling_types:
        with conn:
            upsert_players(conn, read_bowling_types(Path(bowling_types)))
    return count
