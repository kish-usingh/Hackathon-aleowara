"""Preflight check before launching the live demo."""
from __future__ import annotations

import importlib
import importlib.metadata
import socket
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .checkdata import validate
from .intake import Engine
from .model import DEFAULT_WORKBOOK, load_dataset, read_decisions_file


@dataclass
class PreflightItem:
    name: str
    status: str  # "PASS", "WARN", "FAIL"
    detail: str


def _check_port_free(port: int = 8501, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) != 0


def run_preflight(
    ps02_dir: Path | None = None,
    port: int = 8501,
    run_fast_tests: bool = True,
) -> list[PreflightItem]:
    ps02 = (ps02_dir or Path(__file__).resolve().parent.parent).resolve()
    items: list[PreflightItem] = []

    # 1. Python version (>= 3.10)
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 10):
        items.append(PreflightItem("Python version", "PASS", f"Python {ver}"))
    else:
        items.append(PreflightItem("Python version", "FAIL", f"Python {ver} (requires >= 3.10)"))

    # 2. Core imports
    core_mods = ("pandas", "openpyxl", "streamlit", "pytest", "sqlite3")
    missing_mods = []
    for mod in core_mods:
        try:
            importlib.import_module(mod)
        except Exception:
            missing_mods.append(mod)
    if missing_mods:
        items.append(PreflightItem("Required imports", "FAIL", f"Cannot import: {', '.join(missing_mods)}"))
    else:
        items.append(PreflightItem("Required imports", "PASS", ", ".join(core_mods)))

    # 3. Installed versions against requirements.txt (WARN on mismatch)
    req_file = ps02 / "requirements.txt"
    if req_file.exists():
        mismatches = []
        checked = []
        for raw in req_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "==" in line:
                pkg, want = [x.strip() for x in line.split("==", 1)]
                try:
                    got = importlib.metadata.version(pkg)
                    if got != want:
                        mismatches.append(f"{pkg} (installed {got}, requirements.txt has {want})")
                    else:
                        checked.append(f"{pkg}=={got}")
                except importlib.metadata.PackageNotFoundError:
                    mismatches.append(f"{pkg} (not found via metadata)")
        if mismatches:
            items.append(PreflightItem("Installed package versions", "WARN", "; ".join(mismatches)))
        else:
            items.append(PreflightItem("Installed package versions", "PASS", ", ".join(checked)))
    else:
        items.append(PreflightItem("Installed package versions", "WARN", "requirements.txt not found"))

    # 4. Workbook present
    wb = ps02 / "data" / "PS02_Ripple_Effect.xlsx"
    if not wb.exists():
        wb = Path(DEFAULT_WORKBOOK)
    if wb.exists():
        items.append(PreflightItem("Workbook present", "PASS", str(wb.name)))
    else:
        items.append(PreflightItem("Workbook present", "FAIL", f"Missing {wb}"))

    # 5. check-data OK
    if wb.exists():
        rep = validate(wb)
        if rep.ok:
            items.append(PreflightItem("check-data validation", "PASS", f"OK ({len(rep.warnings)} warning(s))"))
        else:
            items.append(PreflightItem("check-data validation", "FAIL", f"{len(rep.errors)} error(s): {rep.errors[0]}"))
    else:
        items.append(PreflightItem("check-data validation", "FAIL", "Skipped (workbook missing)"))

    # 6. Fast test subset
    if run_fast_tests:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/test_propagate.py", "tests/test_intake.py", "tests/test_governance.py"],
            cwd=str(ps02),
            capture_output=True,
            text=True,
        )
        last = (proc.stdout.strip().splitlines() or ["no output"])[-1]
        if proc.returncode == 0:
            items.append(PreflightItem("Fast test subset", "PASS", last))
        else:
            items.append(PreflightItem("Fast test subset", "FAIL", last))

    # 7. Jury-style sample runs
    jury_csv = ps02 / "tests" / "fixtures" / "jury_style_sample.csv"
    try:
        ds = load_dataset(wb)
        decisions = read_decisions_file(jury_csv)
        outs = Engine(ds).run_sequence(decisions)
        if len(outs) == len(decisions) and len(outs) > 0:
            items.append(PreflightItem("Jury-style sample run", "PASS", f"Processed {len(outs)} unseen decisions cleanly"))
        else:
            items.append(PreflightItem("Jury-style sample run", "FAIL", "Unexpected empty output"))
    except Exception as exc:
        items.append(PreflightItem("Jury-style sample run", "FAIL", f"Error: {exc}"))

    # 8. Port 8501 free
    if _check_port_free(port):
        items.append(PreflightItem(f"Port {port} free", "PASS", f"localhost:{port} is available"))
    else:
        items.append(PreflightItem(f"Port {port} free", "FAIL", f"localhost:{port} is already in use"))

    return items


def format_preflight(items: list[PreflightItem]) -> tuple[bool, str]:
    go = not any(i.status == "FAIL" for i in items)
    w_name = max(len(i.name) for i in items) if items else 20
    lines = [
        f"{'STATUS':<6}  {'CHECK':<{w_name}}  DETAIL",
        f"{'-'*6}  {'-'*w_name}  {'-'*40}",
    ]
    for i in items:
        lines.append(f"{i.status:<6}  {i.name:<{w_name}}  {i.detail}")
    lines.append("")
    lines.append("Result: GO — ready for live demo" if go else "Result: NO-GO — fix FAIL items above (or use DEMO_FALLBACK.md)")
    return go, "\n".join(lines)
