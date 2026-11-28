"""Tests for T6: preflight command, scripts/preflight.sh, demo.sh, and DEMO_FALLBACK.md."""
from __future__ import annotations

import socket
from pathlib import Path

from ripple.cli import main
from ripple.preflight import format_preflight, run_preflight


def test_preflight_passes_when_port_is_free():
    # Find an unused ephemeral port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]
    items = run_preflight(port=free_port, run_fast_tests=False)
    go, text = format_preflight(items)
    assert go is True
    assert "Result: GO" in text
    by_name = {i.name: i for i in items}
    assert by_name["Python version"].status == "PASS"
    assert by_name["Required imports"].status == "PASS"
    assert by_name["Workbook present"].status == "PASS"
    assert by_name["check-data validation"].status == "PASS"
    assert by_name["Jury-style sample run"].status == "PASS"
    assert by_name[f"Port {free_port} free"].status == "PASS"


def test_preflight_reports_nogo_when_port_is_occupied(capsys):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        busy_port = s.getsockname()[1]
        items = run_preflight(port=busy_port, run_fast_tests=False)
        go, text = format_preflight(items)
        assert go is False
        assert "NO-GO" in text
        by_name = {i.name: i for i in items}
        assert by_name[f"Port {busy_port} free"].status == "FAIL"


def test_preflight_warns_on_version_mismatch(tmp_path):
    ps02 = Path(__file__).resolve().parent.parent
    fake = tmp_path / "ps02"
    fake.mkdir()
    (fake / "requirements.txt").write_text("pytest==0.0.1\n", encoding="utf-8")
    (fake / "data").mkdir()
    (fake / "data" / "PS02_Ripple_Effect.xlsx").symlink_to(ps02 / "data" / "PS02_Ripple_Effect.xlsx")
    (fake / "tests" / "fixtures").mkdir(parents=True)
    (fake / "tests" / "fixtures" / "jury_style_sample.csv").symlink_to(ps02 / "tests" / "fixtures" / "jury_style_sample.csv")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        free_port = s.getsockname()[1]
    items = run_preflight(ps02_dir=fake, port=free_port, run_fast_tests=False)
    by_name = {i.name: i for i in items}
    assert by_name["Installed package versions"].status == "WARN"
    assert "pytest" in by_name["Installed package versions"].detail


def test_demo_scripts_and_fallback_doc_exist():
    ps02 = Path(__file__).resolve().parent.parent
    assert (ps02 / "scripts" / "preflight.sh").exists()
    assert (ps02 / "demo.sh").exists()
    fallback = ps02 / "DEMO_FALLBACK.md"
    assert fallback.exists()
    txt = fallback.read_text(encoding="utf-8")
    assert "python -m ripple demo" in txt
    assert "results/workflow_demo/" in txt
    assert "results/screenshots/" in txt
