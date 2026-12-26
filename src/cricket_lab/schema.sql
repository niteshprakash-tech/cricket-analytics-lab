-- Ball-by-ball T20 data model (SQLite).
-- One row per delivery, including wides and no-balls, so every ball bowled is kept.

CREATE TABLE IF NOT EXISTS matches (
    match_id    TEXT PRIMARY KEY,
    match_date  TEXT NOT NULL,            -- ISO date
    venue       TEXT,
    team1       TEXT NOT NULL,
    team2       TEXT NOT NULL,
    winner      TEXT,                     -- NULL = tie / no result
    source      TEXT NOT NULL CHECK (source IN ('synthetic', 'cricsheet')),
    CHECK (team1 <> team2),
    CHECK (winner IS NULL OR winner IN (team1, team2))
);

CREATE TABLE IF NOT EXISTS players (
    player_name   TEXT PRIMARY KEY,
    bowling_type  TEXT NOT NULL DEFAULT 'unknown'
        CHECK (bowling_type IN ('right-arm pace', 'left-arm pace', 'off-spin',
                                'leg-spin', 'left-arm spin', 'unknown'))
);

CREATE TABLE IF NOT EXISTS innings (
    innings_id    INTEGER PRIMARY KEY,
    match_id      TEXT NOT NULL REFERENCES matches(match_id),
    innings_no    INTEGER NOT NULL CHECK (innings_no IN (1, 2)),
    batting_team  TEXT NOT NULL,
    bowling_team  TEXT NOT NULL,
    target        INTEGER,                -- runs needed to win, second innings only
    UNIQUE (match_id, innings_no),
    CHECK (batting_team <> bowling_team),
    CHECK ((innings_no = 1 AND target IS NULL) OR innings_no = 2)
);

CREATE TABLE IF NOT EXISTS deliveries (
    delivery_id     INTEGER PRIMARY KEY,
    innings_id      INTEGER NOT NULL REFERENCES innings(innings_id),
    over_no         INTEGER NOT NULL CHECK (over_no BETWEEN 0 AND 19),  -- 0-based
    ball_seq        INTEGER NOT NULL CHECK (ball_seq >= 1),            -- order within the over, extras included
    batter          TEXT NOT NULL REFERENCES players(player_name),
    non_striker     TEXT NOT NULL REFERENCES players(player_name),
    bowler          TEXT NOT NULL REFERENCES players(player_name),
    runs_batter     INTEGER NOT NULL DEFAULT 0 CHECK (runs_batter BETWEEN 0 AND 7),
    wides           INTEGER NOT NULL DEFAULT 0 CHECK (wides >= 0),
    noballs         INTEGER NOT NULL DEFAULT 0 CHECK (noballs >= 0),
    byes            INTEGER NOT NULL DEFAULT 0 CHECK (byes >= 0),
    legbyes         INTEGER NOT NULL DEFAULT 0 CHECK (legbyes >= 0),
    is_wicket       INTEGER NOT NULL DEFAULT 0 CHECK (is_wicket IN (0, 1)),
    dismissal_kind  TEXT,
    player_out      TEXT,
    UNIQUE (innings_id, over_no, ball_seq),
    CHECK ((is_wicket = 0 AND dismissal_kind IS NULL) OR (is_wicket = 1 AND dismissal_kind IS NOT NULL))
);

CREATE INDEX IF NOT EXISTS ix_deliveries_bowler ON deliveries(bowler);
CREATE INDEX IF NOT EXISTS ix_deliveries_batter ON deliveries(batter);

-- Derived columns used by every analysis, defined once.
--   legal_ball   : counts towards the 6-ball over (not a wide or no-ball)
--   batter_ball  : counts as a ball faced by the batter (wides do not)
--   bowler_runs  : runs charged to the bowler (byes and leg-byes are not)
--   bowler_wicket: wicket credited to the bowler (run outs etc. are not)
DROP VIEW IF EXISTS v_deliveries;
CREATE VIEW v_deliveries AS
SELECT d.*,
       i.match_id,
       i.innings_no,
       i.batting_team,
       i.bowling_team,
       i.target,
       CASE WHEN d.over_no <= 5 THEN 'powerplay'
            WHEN d.over_no <= 14 THEN 'middle'
            ELSE 'death' END                                   AS phase,
       CASE WHEN d.wides = 0 AND d.noballs = 0 THEN 1 ELSE 0 END AS legal_ball,
       CASE WHEN d.wides = 0 THEN 1 ELSE 0 END                  AS batter_ball,
       d.runs_batter + d.wides + d.noballs + d.byes + d.legbyes AS total_runs,
       d.runs_batter + d.wides + d.noballs                      AS bowler_runs,
       CASE WHEN d.is_wicket = 1 AND d.dismissal_kind IN
                 ('bowled', 'caught', 'lbw', 'stumped', 'caught and bowled', 'hit wicket')
            THEN 1 ELSE 0 END                                   AS bowler_wicket,
       p.bowling_type,
       CASE WHEN p.bowling_type LIKE '%pace' THEN 'pace'
            WHEN p.bowling_type LIKE '%spin' THEN 'spin'
            ELSE 'unknown' END                                  AS bowling_group
FROM deliveries d
JOIN innings i ON i.innings_id = d.innings_id
JOIN players p ON p.player_name = d.bowler;
