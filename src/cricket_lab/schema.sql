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

-- Phase analysis: one row per phase across all loaded innings.
--   strike_rate = batter runs per 100 balls faced
--   economy     = runs charged to bowlers per 6 legal balls
DROP VIEW IF EXISTS v_phase_summary;
CREATE VIEW v_phase_summary AS
SELECT phase,
       CASE phase WHEN 'powerplay' THEN 1 WHEN 'middle' THEN 2 ELSE 3 END       AS phase_order,
       SUM(legal_ball)                                                          AS balls,
       SUM(total_runs)                                                          AS runs,
       SUM(is_wicket)                                                           AS wickets,
       ROUND(6.0 * SUM(total_runs) / SUM(legal_ball), 2)                        AS run_rate,
       ROUND(100.0 * SUM(runs_batter) / SUM(batter_ball), 1)                    AS strike_rate,
       ROUND(6.0 * SUM(bowler_runs) / SUM(legal_ball), 2)                       AS economy,
       ROUND(100.0 * SUM(CASE WHEN legal_ball = 1 AND total_runs = 0 THEN 1 ELSE 0 END)
             / SUM(legal_ball), 1)                                              AS dot_pct,
       ROUND(100.0 * SUM(CASE WHEN runs_batter IN (4, 6) THEN 1 ELSE 0 END)
             / SUM(batter_ball), 1)                                             AS boundary_pct
FROM v_deliveries
GROUP BY phase;

-- Bowling by phase and bowling group (pace / spin).
DROP VIEW IF EXISTS v_phase_bowling;
CREATE VIEW v_phase_bowling AS
SELECT phase,
       CASE phase WHEN 'powerplay' THEN 1 WHEN 'middle' THEN 2 ELSE 3 END       AS phase_order,
       bowling_group,
       SUM(legal_ball)                                                          AS balls,
       SUM(bowler_runs)                                                         AS runs,
       SUM(bowler_wicket)                                                       AS wickets,
       ROUND(6.0 * SUM(bowler_runs) / SUM(legal_ball), 2)                       AS economy,
       CASE WHEN SUM(bowler_wicket) > 0
            THEN ROUND(1.0 * SUM(legal_ball) / SUM(bowler_wicket), 1) END        AS balls_per_wicket
FROM v_deliveries
GROUP BY phase, bowling_group;

-- Batter against each bowling group. Only dismissals credited to the bowler count as outs.
DROP VIEW IF EXISTS v_matchups;
CREATE VIEW v_matchups AS
SELECT batter,
       batting_team,
       bowling_group,
       SUM(batter_ball)                                                         AS balls,
       SUM(runs_batter)                                                         AS runs,
       SUM(CASE WHEN bowler_wicket = 1 AND player_out = batter THEN 1 ELSE 0 END) AS outs,
       ROUND(100.0 * SUM(runs_batter) / NULLIF(SUM(batter_ball), 0), 1)         AS strike_rate,
       ROUND(100.0 * SUM(CASE WHEN batter_ball = 1 AND runs_batter = 0 THEN 1 ELSE 0 END)
             / NULLIF(SUM(batter_ball), 0), 1)                                  AS dot_pct
FROM v_deliveries
GROUP BY batter, batting_team, bowling_group;

-- Chase state at the start of the innings and at the end of every completed over of a
-- second innings, with the result. Feeds the win-probability model. Ties are left out.
DROP VIEW IF EXISTS v_chase_states;
CREATE VIEW v_chase_states AS
WITH per_over AS (
    SELECT innings_id, over_no,
           SUM(total_runs) AS r, SUM(is_wicket) AS w, SUM(legal_ball) AS lb
    FROM v_deliveries
    WHERE innings_no = 2
    GROUP BY innings_id, over_no
),
cum AS (
    SELECT innings_id, over_no + 1 AS overs_done,
           SUM(r)  OVER (PARTITION BY innings_id ORDER BY over_no) AS runs,
           SUM(w)  OVER (PARTITION BY innings_id ORDER BY over_no) AS wickets,
           SUM(lb) OVER (PARTITION BY innings_id ORDER BY over_no) AS balls
    FROM per_over
    UNION ALL
    SELECT innings_id, 0, 0, 0, 0 FROM innings WHERE innings_no = 2
)
SELECT i.match_id,
       c.overs_done,
       i.target - c.runs                         AS runs_needed,
       120 - c.balls                             AS balls_left,
       10 - c.wickets                            AS wickets_left,
       CASE WHEN m.winner = i.batting_team THEN 1 ELSE 0 END AS chase_won
FROM cum c
JOIN innings i ON i.innings_id = c.innings_id
JOIN matches m ON m.match_id = i.match_id
WHERE m.winner IS NOT NULL
  AND c.balls = 6 * c.overs_done           -- only completed overs
  AND c.runs < i.target AND c.wickets < 10 AND c.balls < 120;
