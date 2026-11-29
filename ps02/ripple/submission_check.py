"""Automatic check of the Challenge Book p.16 submission list."""
from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .evaluate import benchmark
from .intake import Engine
from .model import DEFAULT_WORKBOOK, load_dataset


@dataclass
class CheckResult:
    name: str
    status: str  # "PASS", "WARN", "FAIL"
    detail: str


REQUIRED_README_SECTIONS = ("Scope", "Data model", "Assumptions", "Limitations", "Dependencies")

PLACEHOLDER_PATTERNS = (
    ("TODO-HUMAN", re.compile(r"\bTODO-HUMAN\b")),
    ("_(name)_", re.compile(r"_\(name\)_")),
    ("______", re.compile(r"_{6,}")),
)

SECRET_PATTERNS = (
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}")),
    ("OpenAI/sk key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)


def run_submission_check(
    ps02_dir: Path | None = None,
    repo_root: Path | None = None,
    run_pytest: bool = True,
) -> list[CheckResult]:
    ps02 = (ps02_dir or Path(__file__).resolve().parent.parent).resolve()
    root = (repo_root or ps02.parent).resolve()
    results: list[CheckResult] = []

    # 1. Required files exist
    req_files = [
        ("root README.md", root / "README.md"),
        ("ps02/README.md", ps02 / "README.md"),
        ("ps02/docs/planning/requirements.md", ps02 / "docs/planning/requirements.md"),
        ("ps02/results/evaluation_report.md", ps02 / "results" / "evaluation_report.md"),
        ("ps02/tests/", ps02 / "tests"),
        ("ps02/requirements.txt", ps02 / "requirements.txt"),
    ]
    missing = [label for label, p in req_files if not p.exists()]
    if missing:
        results.append(CheckResult("Required files exist", "FAIL", f"Missing: {', '.join(missing)}"))
    else:
        results.append(CheckResult("Required files exist", "PASS", "All 6 required paths present"))

    # 2. ps02/README.md sections
    readme_p = ps02 / "README.md"
    if readme_p.exists():
        txt = readme_p.read_text(encoding="utf-8", errors="replace")
        headings = re.findall(r"^#{1,3}\s+(.+)$", txt, flags=re.MULTILINE)
        missing_sec = [
            sec for sec in REQUIRED_README_SECTIONS
            if not any(sec.lower() in h.lower() for h in headings)
        ]
        if missing_sec:
            results.append(CheckResult("ps02/README.md sections", "FAIL", f"Missing sections: {', '.join(missing_sec)}"))
        else:
            results.append(CheckResult("ps02/README.md sections", "PASS", ", ".join(REQUIRED_README_SECTIONS)))
    else:
        results.append(CheckResult("ps02/README.md sections", "FAIL", "ps02/README.md not found"))

    # 3. No placeholders remain
    doc_candidates = [
        root / "README.md",
        ps02 / "README.md",
        ps02 / "docs/guide/PROJECT_GUIDE.txt",
        ps02 / "docs/planning/requirements.md",
        ps02 / "docs/planning/build-plan.md",
        ps02 / "docs" / "analysis" / "traceability.md",
    ]
    found_placeholders: list[str] = []
    for doc in doc_candidates:
        if not doc.exists():
            continue
        content = doc.read_text(encoding="utf-8", errors="replace")
        rel = doc.relative_to(root) if doc.is_relative_to(root) else doc.name
        for label, pat in PLACEHOLDER_PATTERNS:
            matches = pat.findall(content)
            if matches:
                found_placeholders.append(f"{rel} ({label} x{len(matches)})")
    if found_placeholders:
        results.append(CheckResult("No placeholders remain", "FAIL", "; ".join(found_placeholders)))
    else:
        results.append(CheckResult("No placeholders remain", "PASS", "No TODO-HUMAN, _(name)_ or ______ found"))

    # 4. pytest passes
    if run_pytest:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-k", "not submission_check"],
            cwd=str(ps02),
            capture_output=True,
            text=True,
        )
        last_line = (proc.stdout.strip().splitlines() or ["no output"])[-1]
        if proc.returncode == 0:
            results.append(CheckResult("pytest suite", "PASS", last_line))
        else:
            results.append(CheckResult("pytest suite", "FAIL", last_line))

    # 5. Benchmark on 60 practice decisions is 1.000
    wb = ps02 / "data" / "PS02_Ripple_Effect.xlsx"
    if not wb.exists():
        wb = DEFAULT_WORKBOOK
    try:
        ds = load_dataset(wb)
        eng = Engine(ds)
        outcomes = eng.run_sequence(ds.decisions)
        _, s = benchmark(ds, ds.decisions, outcomes)
        ok_bench = (
            s["exact_matches"] == 60
            and s["mean_wi_f1"] == 1.0
            and s["mean_recipient_f1"] == 1.0
        )
        detail = f"{s['exact_matches']}/{s['decisions']} exact, work F1={s['mean_wi_f1']:.3f}, recipient F1={s['mean_recipient_f1']:.3f}"
        results.append(CheckResult("Benchmark on 60 practice decisions", "PASS" if ok_bench else "FAIL", detail))
    except Exception as exc:
        results.append(CheckResult("Benchmark on 60 practice decisions", "FAIL", f"Error: {exc}"))

    # 6. No DB or .env file tracked by git
    try:
        tracked = subprocess.check_output(
            ["git", "ls-files"], cwd=str(root), text=True, stderr=subprocess.DEVNULL
        ).splitlines()
        bad_tracked = [
            f for f in tracked
            if f.endswith((".db", ".sqlite", ".sqlite3"))
            or Path(f).name == ".env"
            or Path(f).name.startswith(".env.")
            or "/.demo/" in f"/{f}"
        ]
        if bad_tracked:
            results.append(CheckResult("No DB or .env tracked by git", "FAIL", f"Tracked: {', '.join(bad_tracked)}"))
        else:
            results.append(CheckResult("No DB or .env tracked by git", "PASS", f"{len(tracked)} tracked files clean"))
    except Exception as exc:
        results.append(CheckResult("No DB or .env tracked by git", "WARN", f"Could not inspect git ls-files: {exc}"))
        tracked = []

    # 7. Secret scan across files
    secret_hits: list[str] = []
    scan_paths = [root / f for f in tracked] if tracked else list(ps02.rglob("*.py")) + list(ps02.rglob("*.md")) + list(ps02.rglob("*.txt"))
    for sp in scan_paths:
        if not sp.is_file() or sp.suffix in (".xlsx", ".png", ".jpg", ".pyc", ".db"):
            continue
        try:
            text = sp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        rel = sp.relative_to(root) if sp.is_relative_to(root) else sp.name
        for label, pat in SECRET_PATTERNS:
            if pat.search(text):
                secret_hits.append(f"{rel} ({label})")
    if secret_hits:
        results.append(CheckResult("Secret scan", "FAIL", "; ".join(secret_hits)))
    else:
        results.append(CheckResult("Secret scan", "PASS", "No secret-looking strings found"))

    # 8. Evaluation report commit hash matches git rev-parse HEAD (WARN if stale or missing)
    rep_file = ps02 / "results" / "evaluation_report.md"
    try:
        head_full = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=str(root), text=True, stderr=subprocess.DEVNULL
        ).strip()
        head_short = head_full[:7]
    except Exception:
        head_full = head_short = ""
    if not rep_file.exists():
        results.append(CheckResult("Evaluation report commit hash", "FAIL", "results/evaluation_report.md missing"))
    elif not head_full:
        results.append(CheckResult("Evaluation report commit hash", "WARN", "git HEAD unavailable"))
    else:
        rep_text = rep_file.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"commit[:\s]+`?([0-9a-f]{7,40})`?", rep_text, flags=re.IGNORECASE)
        if not m:
            results.append(CheckResult("Evaluation report commit hash", "WARN", f"Report has no recorded commit hash (HEAD is {head_short})"))
        else:
            rec = m.group(1).lower()
            if head_full.lower().startswith(rec) or rec.startswith(head_short.lower()):
                results.append(CheckResult("Evaluation report commit hash", "PASS", f"Matches HEAD ({rec})"))
            else:
                results.append(CheckResult("Evaluation report commit hash", "WARN", f"Stale: report records {rec}, HEAD is {head_short}"))

    # 9. Git log author count (WARN if only one author)
    try:
        authors_out = subprocess.check_output(
            ["git", "log", "--format=%an <%ae>"], cwd=str(root), text=True, stderr=subprocess.DEVNULL
        ).splitlines()
        unique_authors = sorted(set(a.strip() for a in authors_out if a.strip()))
        if len(unique_authors) <= 1:
            results.append(CheckResult("Git commit authors", "WARN", f"Only {len(unique_authors)} author in git log"))
        else:
            results.append(CheckResult("Git commit authors", "PASS", f"{len(unique_authors)} distinct authors in git log"))
    except Exception as exc:
        results.append(CheckResult("Git commit authors", "WARN", f"Could not inspect git log: {exc}"))

    return results


def format_table(results: list[CheckResult]) -> str:
    w_name = max(len(r.name) for r in results) if results else 20
    lines = [
        f"{'STATUS':<6}  {'CHECK':<{w_name}}  DETAIL",
        f"{'-'*6}  {'-'*w_name}  {'-'*40}",
    ]
    for r in results:
        lines.append(f"{r.status:<6}  {r.name:<{w_name}}  {r.detail}")
    n_pass = sum(r.status == "PASS" for r in results)
    n_warn = sum(r.status == "WARN" for r in results)
    n_fail = sum(r.status == "FAIL" for r in results)
    lines.append("")
    lines.append(f"Summary: {n_pass} PASS, {n_warn} WARN, {n_fail} FAIL")
    return "\n".join(lines)
