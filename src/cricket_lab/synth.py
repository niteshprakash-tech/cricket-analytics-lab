"""Seeded generator of synthetic T20 ball-by-ball data.

Everything here is invented: teams are "Team A".."Team F", players are "A01".."F11".
The outcome probabilities are rough, hand-set T20-like numbers, not fitted to any real
data. They exist so the SQL, the analysis and the model have something realistic-looking
to run on; the conclusions describe this generator, not real cricket.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from .db import Delivery, Innings, Match

OUTCOMES = ("0", "1", "2", "3", "4", "6", "W")

# Base probability of each outcome on a legal ball, by phase (each row sums to 1).
BASE_PROBS = {
    "powerplay": (0.45, 0.27, 0.06, 0.01, 0.14, 0.04, 0.03),
    "middle":    (0.36, 0.40, 0.09, 0.01, 0.08, 0.035, 0.025),
    "death":     (0.30, 0.32, 0.09, 0.01, 0.14, 0.08, 0.06),
}

WIDE_PROB = 0.03
NOBALL_PROB = 0.006
LEGBYE_PROB = 0.02          # share of dot balls that turn into a leg-bye
RUN_OUT_SHARE = 0.08        # share of wickets that are run outs

# Who bowls each of the 20 overs: index into the team's five bowlers
# (0-2 pace, 3-4 spin). Max four overs each and never two in a row.
OVER_PLAN = (0, 1, 0, 1, 2, 3, 4, 3, 4, 2, 3, 4, 3, 2, 4, 0, 1, 2, 0, 1)

PACE_TYPES = ("right-arm pace", "left-arm pace")
SPIN_TYPES = ("off-spin", "leg-spin", "left-arm spin")


@dataclass(frozen=True)
class Player:
    name: str
    skill: float            # >1 scores faster and gets out less
    weak_vs: str            # 'pace' or 'spin': the bowling group this batter struggles against
    bowling_type: str | None = None


def make_team(letter: str, rng: random.Random) -> list[Player]:
    """Eleven players: 1-6 batters, 7 all-rounder, 8-11 bowlers. Players 7-11 bowl."""
    players = []
    bowl_types = [rng.choice(PACE_TYPES), rng.choice(PACE_TYPES), "right-arm pace",
                  rng.choice(SPIN_TYPES), rng.choice(SPIN_TYPES)]
    for i in range(1, 12):
        if i <= 6:
            skill = rng.uniform(0.95, 1.25)
        elif i == 7:
            skill = rng.uniform(0.85, 1.05)
        else:
            skill = rng.uniform(0.55, 0.8)
        players.append(Player(
            name=f"{letter}{i:02d}",
            skill=round(skill, 3),
            weak_vs=rng.choice(("pace", "spin")),
            bowling_type=bowl_types[i - 7] if i >= 7 else None,
        ))
    return players


def phase_of(over_no: int) -> str:
    return "powerplay" if over_no <= 5 else "middle" if over_no <= 14 else "death"


def outcome_probs(over_no: int, batter: Player, bowler: Player, aggression: float = 1.0) -> list[float]:
    """Probabilities for OUTCOMES on one legal ball, after skill, matchup and chase pressure."""
    p = list(BASE_PROBS[phase_of(over_no)])
    group = "spin" if "spin" in (bowler.bowling_type or "") else "pace"
    boundary = batter.skill * aggression
    wicket = aggression / batter.skill
    if group == "spin":
        boundary *= 0.9
    if batter.weak_vs == group:
        boundary *= 0.8
        wicket *= 1.5
    p[4] *= boundary
    p[5] *= boundary
    p[6] *= wicket
    # dots absorb whatever the adjustments added or removed, so the row still sums to 1
    p[0] = max(0.05, 1.0 - sum(p[1:]))
    total = sum(p)
    return [x / total for x in p]


def simulate_innings(rng: random.Random, innings_no: int, batting: list[Player], bowling: list[Player],
                     batting_name: str, bowling_name: str, target: int | None = None) -> Innings:
    inn = Innings(innings_no, batting_name, bowling_name, target=target)
    bowlers = bowling[6:]
    order = list(batting)
    striker, non_striker = order[0], order[1]
    next_in = 2
    runs = wickets = 0
    for over_no in range(20):
        bowler = bowlers[OVER_PLAN[over_no]]
        legal = seq = 0
        while legal < 6:
            seq += 1
            aggression = 1.0
            if target is not None:
                balls_left = 120 - (over_no * 6 + legal)
                need = target - runs
                rrr = need * 6 / balls_left
                aggression = min(1.6, max(0.7, 1 + 0.06 * (rrr - 8)))
            r = rng.random()
            if r < WIDE_PROB:
                d = Delivery(over_no, seq, striker.name, non_striker.name, bowler.name, wides=1)
            elif r < WIDE_PROB + NOBALL_PROB:
                bat = int(rng.choice(("0", "1", "4", "6")))
                d = Delivery(over_no, seq, striker.name, non_striker.name, bowler.name,
                             noballs=1, runs_batter=bat)
            else:
                legal += 1
                out = rng.choices(OUTCOMES, outcome_probs(over_no, striker, bowler, aggression))[0]
                if out == "W":
                    if rng.random() < RUN_OUT_SHARE:
                        kind = "run out"
                    else:
                        kinds = ["caught", "bowled", "lbw"]
                        if "spin" in bowler.bowling_type:
                            kinds.append("stumped")
                        kind = rng.choices(kinds, [6, 2, 2, 1][: len(kinds)])[0]
                    d = Delivery(over_no, seq, striker.name, non_striker.name, bowler.name,
                                 is_wicket=True, dismissal_kind=kind, player_out=striker.name)
                elif out == "0" and rng.random() < LEGBYE_PROB:
                    d = Delivery(over_no, seq, striker.name, non_striker.name, bowler.name, legbyes=1)
                else:
                    d = Delivery(over_no, seq, striker.name, non_striker.name, bowler.name,
                                 runs_batter=int(out))
            inn.deliveries.append(d)
            runs += d.total_runs
            if d.is_wicket:
                wickets += 1
                if wickets == 10:
                    return inn
                striker = order[next_in]
                next_in += 1
            elif (d.runs_batter + d.byes + d.legbyes) % 2 == 1:
                striker, non_striker = non_striker, striker
            if target is not None and runs >= target:
                return inn
        striker, non_striker = non_striker, striker
    return inn


def generate_matches(n_matches: int = 60, seed: int = 7, n_teams: int = 6) -> tuple[list[Match], dict[str, str]]:
    """Return synthetic matches plus a {player: bowling_type} map for the players table."""
    rng = random.Random(seed)
    letters = "ABCDEFGH"[:n_teams]
    teams = {f"Team {c}": make_team(c, rng) for c in letters}
    bowling_types = {p.name: p.bowling_type or "unknown" for squad in teams.values() for p in squad}
    names = list(teams)
    start = date(2026, 3, 1)
    matches = []
    for m in range(n_matches):
        t1, t2 = rng.sample(names, 2)
        first = simulate_innings(rng, 1, teams[t1], teams[t2], t1, t2)
        target = first.runs + 1
        second = simulate_innings(rng, 2, teams[t2], teams[t1], t2, t1, target=target)
        if second.runs >= target:
            winner = t2
        elif second.runs == first.runs:
            winner = None                       # tie (no super over in this model)
        else:
            winner = t1
        matches.append(Match(
            match_id=f"SYN{m + 1:03d}",
            match_date=(start + timedelta(days=m)).isoformat(),
            venue=f"Ground {rng.randint(1, 4)}",
            team1=t1, team2=t2, winner=winner, source="synthetic",
            innings=[first, second],
        ))
    return matches, bowling_types


def load_synthetic(conn, n_matches: int = 60, seed: int = 7) -> int:
    """Generate synthetic matches and insert them; returns the number of matches loaded."""
    from .db import insert_match, upsert_players

    matches, bowling_types = generate_matches(n_matches, seed)
    with conn:
        upsert_players(conn, bowling_types)
    for m in matches:
        insert_match(conn, m)
    return len(matches)
