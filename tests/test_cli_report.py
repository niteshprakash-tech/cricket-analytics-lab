from pathlib import Path

from cricket_lab.cli import main
from cricket_lab.db import open_db
from cricket_lab.report import build_report
from cricket_lab.synth import load_synthetic

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample_cricsheet"


def test_report_is_self_contained_and_labels_synthetic_data():
    conn = open_db()
    load_synthetic(conn, n_matches=40, seed=5)
    page, summary = build_report(conn)
    assert page.startswith("<!DOCTYPE html>")
    assert page.count("data:image/png;base64,") == 5          # five embedded charts
    assert "Synthetic data." in page and "http" not in page.split("<body>")[1]
    assert summary["matches"] == 40 and summary["curve"][0]["overs_done"] == 0


def test_cli_end_to_end(tmp_path, capsys):
    db = str(tmp_path / "t.db")
    assert main(["--db", db, "generate", "--matches", "40", "--seed", "2"]) == 0
    assert main(["--db", db, "generate", "--matches", "40", "--seed", "2"]) == 1   # duplicate load refused
    assert main(["--db", db, "load-cricsheet", str(SAMPLE),
                 "--bowling-types", str(SAMPLE / "bowling_types.csv")]) == 0
    assert main(["--db", db, "phases"]) == 0
    assert main(["--db", db, "matchups", "--batter", "N One"]) == 0
    assert main(["--db", db, "winprob", "--match", "SYN040"]) == 0
    out_html = tmp_path / "r.html"
    assert main(["--db", db, "report", "--out", str(out_html)]) == 0
    out = capsys.readouterr().out
    assert "loaded 1 Cricsheet matches" in out and "powerplay" in out and "win_prob" in out
    assert out_html.stat().st_size > 10_000
