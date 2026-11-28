import csv
import json

from ripple.cli import main


def test_run_writes_scorable_output(tmp_path, capsys):
    assert main(["run", "--out", str(tmp_path)]) == 0
    rows = list(csv.DictReader((tmp_path / "decision_outputs.csv").open()))
    assert len(rows) == 60 and list(rows[0]) == ["decision_id", "outcome", "work_item_ids", "recipient_ids"]
    b009 = next(r for r in rows if r["decision_id"] == "B009")
    assert b009["work_item_ids"] == "" and b009["recipient_ids"] == ""
    data = json.loads((tmp_path / "decision_outputs.json").read_text())
    assert data[0]["work_item_ids"][0] == "W002"


def test_benchmark_exit_code_zero(tmp_path, capsys):
    assert main(["benchmark", "--out", str(tmp_path)]) == 0
    assert json.loads((tmp_path / "benchmark.json").read_text())["summary"]["exact_matches"] == 60


def test_unseen_jury_file_in_sequence(tmp_path):
    p = tmp_path / "jury.csv"
    p.write_text(
        "decision_id,timestamp,program_id,root_work_id,decider_id,decision_type,status,visibility,reverses_id,decision_text\n"
        "J01,2026-11-29 09:00:00,P001,W002,E006,Reschedule,Approved,Internal,,x\n"
        "J02,2026-11-29 09:10:00,P002,W011,E002,Cancel,Draft,Internal,,x\n"
        "J03,2026-11-29 09:20:00,P001,W002,E006,Reverse,Approved,Internal,J01,reverse J01\n")
    assert main(["run", "--decisions", str(p), "--out", str(tmp_path / "o")]) == 0
    rows = {r["decision_id"]: r for r in csv.DictReader((tmp_path / "o" / "decision_outputs.csv").open())}
    assert rows["J02"]["work_item_ids"] == ""
    assert rows["J03"]["work_item_ids"] == rows["J01"]["work_item_ids"]
    assert rows["J03"]["recipient_ids"] == rows["J01"]["recipient_ids"]


def test_bad_inputs_exit_cleanly(tmp_path, capsys):
    assert main(["run", "--decisions", str(tmp_path / "missing.csv")]) == 2
    assert main(["--workbook", str(tmp_path / "nope.xlsx"), "run"]) == 2
    assert "error" in capsys.readouterr().err


def test_show_selfcheck_and_demo_commands(tmp_path, capsys):
    assert main(["show", "B008"]) == 0
    out = capsys.readouterr().out
    assert "ring 2" in out and "CLOSED" in out and "[redacted]" in out
    assert main(["show", "B009"]) == 0 and "draft" in capsys.readouterr().out
    assert main(["show", "NOPE"]) == 2
    assert main(["selfcheck"]) == 0 and "ALL PASSED" in capsys.readouterr().out
    assert main(["demo", "--out", str(tmp_path)]) == 0
    assert "confirmation" in (tmp_path / "workflow_transcript.txt").read_text()
    assert len(list((tmp_path / "outbox").glob("*.eml"))) == 12
