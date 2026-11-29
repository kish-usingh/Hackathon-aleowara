from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from ripple.cli import main
from ripple.submission_check import format_table, run_submission_check


def _make_clean_copy(tmp_path: Path) -> tuple[Path, Path]:
    """Create a synthetic repo root + ps02 folder with placeholders filled in."""
    root = tmp_path / "repo"
    ps02 = root / "ps02"
    (ps02 / "results").mkdir(parents=True)
    (ps02 / "tests").mkdir(parents=True)
    (ps02 / "docs" / "guide").mkdir(parents=True)
    (ps02 / "docs" / "planning").mkdir(parents=True)
    (root / "README.md").write_text("# Root README\nSubmission: PS-02\n", encoding="utf-8")
    (ps02 / "README.md").write_text(
        "# Ripple\n## Scope\nx\n## Data model\nx\n## Assumptions\nx\n## Limitations\nx\n## Dependencies and disclosure\nx\n"
        "## Team and contributions\n| Member | Role | Deliverables |\n| Alice | Eng | engine |\n",
        encoding="utf-8",
    )
    (ps02 / "docs/guide/PROJECT_GUIDE.txt").write_text("Team roles:\nAlice | Lead | Core\n", encoding="utf-8")
    (ps02 / "docs/planning/requirements.md").write_text("# Requirements\n", encoding="utf-8")
    (ps02 / "requirements.txt").write_text("pytest==9.2.0\n", encoding="utf-8")
    (ps02 / "results" / "evaluation_report.md").write_text("# Evaluation\nCommit: `deadbeef`\n", encoding="utf-8")
    return root, ps02


def test_clean_tree_passes_all_checks(tmp_path):
    root, ps02 = _make_clean_copy(tmp_path)
    res = run_submission_check(ps02_dir=ps02, repo_root=root, run_pytest=False)
    by_name = {r.name: r for r in res}
    assert by_name["Required files exist"].status == "PASS"
    assert by_name["ps02/README.md sections"].status == "PASS"
    assert by_name["No placeholders remain"].status == "PASS"
    assert by_name["Benchmark on 60 practice decisions"].status == "PASS"
    assert by_name["Secret scan"].status == "PASS"
    assert not any(r.status == "FAIL" for r in res)


def test_leftover_placeholder_makes_submission_check_fail(tmp_path):
    root, ps02 = _make_clean_copy(tmp_path)
    (ps02 / "README.md").write_text(
        (ps02 / "README.md").read_text(encoding="utf-8") + "\n| TODO-HUMAN | Role | Work |\n",
        encoding="utf-8",
    )
    res = run_submission_check(ps02_dir=ps02, repo_root=root, run_pytest=False)
    by_name = {r.name: r for r in res}
    assert by_name["No placeholders remain"].status == "FAIL"
    assert "TODO-HUMAN" in by_name["No placeholders remain"].detail


def test_legacy_name_and_underscore_placeholders_fail(tmp_path):
    root, ps02 = _make_clean_copy(tmp_path)
    (ps02 / "docs/guide/PROJECT_GUIDE.txt").write_text("Member 1: ______  _(name)_\n", encoding="utf-8")
    res = run_submission_check(ps02_dir=ps02, repo_root=root, run_pytest=False)
    by_name = {r.name: r for r in res}
    assert by_name["No placeholders remain"].status == "FAIL"
    assert "_(name)_" in by_name["No placeholders remain"].detail
    assert "______" in by_name["No placeholders remain"].detail


def test_missing_readme_section_fails(tmp_path):
    root, ps02 = _make_clean_copy(tmp_path)
    (ps02 / "README.md").write_text("# Ripple\n## Scope\nonly scope here\n", encoding="utf-8")
    res = run_submission_check(ps02_dir=ps02, repo_root=root, run_pytest=False)
    by_name = {r.name: r for r in res}
    assert by_name["ps02/README.md sections"].status == "FAIL"
    assert "Data model" in by_name["ps02/README.md sections"].detail


def test_secret_string_fails(tmp_path):
    root, ps02 = _make_clean_copy(tmp_path)
    (ps02 / "leak.py").write_text('KEY = "sk-ant-' + "a" * 24 + '"\n', encoding="utf-8")
    res = run_submission_check(ps02_dir=ps02, repo_root=root, run_pytest=False)
    by_name = {r.name: r for r in res}
    assert by_name["Secret scan"].status == "FAIL"


def test_single_author_produces_warn_not_fail(tmp_path):
    root, ps02 = _make_clean_copy(tmp_path)
    subprocess.run(["git", "init"], cwd=str(root), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "solo@example.com"], cwd=str(root), check=True)
    subprocess.run(["git", "config", "user.name", "Solo"], cwd=str(root), check=True)
    subprocess.run(["git", "add", "."], cwd=str(root), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(root), check=True, capture_output=True)
    res = run_submission_check(ps02_dir=ps02, repo_root=root, run_pytest=False)
    by_name = {r.name: r for r in res}
    assert by_name["Git commit authors"].status == "WARN"
    assert not any(r.status == "FAIL" for r in res)


def test_cli_submission_check_fails_when_todo_human_present(tmp_path, monkeypatch, capsys):
    root, ps02 = _make_clean_copy(tmp_path)
    (ps02 / "README.md").write_text(
        (ps02 / "README.md").read_text(encoding="utf-8") + "\n| TODO-HUMAN | Role | Work |\n",
        encoding="utf-8",
    )
    import ripple.submission_check as sc
    orig = sc.run_submission_check
    monkeypatch.setattr(sc, "run_submission_check", lambda: orig(ps02_dir=ps02, repo_root=root, run_pytest=False))
    rc = main(["submission-check"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "No placeholders remain" in out
    assert "FAIL" in out
