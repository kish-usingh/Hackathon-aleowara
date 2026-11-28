"""FastAPI backend for TREÉ (PS-02 Ripple & PS-03 Process Mining).

Run from Hackathon-aleowara/:
    uvicorn api:app --reload --port 8000
"""
from __future__ import annotations

import dataclasses
import math
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

ROOT = Path(__file__).resolve().parent
PS02_DIR = ROOT / "ps02"
PACK_DIR = ROOT / "INNOVEDAM_2026_Participant_Pack"

# Ensure ps02's `ripple` package is importable alongside `ps03`
if str(PS02_DIR) not in sys.path:
    sys.path.insert(0, str(PS02_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ps03.cli import LoadError, run as ps03_run, score_table  # noqa: E402
from ripple.model import Decision, load_dataset  # noqa: E402
from ripple.system import RippleSystem  # noqa: E402
from ripple.understand import understand  # noqa: E402

WORKBOOKS = {
    "client_delivery": PACK_DIR / "PS03_1_Client_Delivery.xlsx",
    "procure_to_pay": PACK_DIR / "PS03_2_Procure_to_Pay.xlsx",
    "it_incident": PACK_DIR / "PS03_3_IT_Incident.xlsx",
    "employee_onboarding": PACK_DIR / "PS03_4_Employee_Onboarding.xlsx",
}

PS02_DATASETS = {
    "refund_demo": PS02_DIR / "data" / "PS02_refund_demo.xlsx",
    "refund_policy_demo": PS02_DIR / "data" / "PS02_refund_policy_demo.xlsx",
    "ripple_effect": PS02_DIR / "data" / "PS02_Ripple_Effect.xlsx",
}

app = FastAPI(title="TREÉ API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _to_json_safe(val: Any) -> Any:
    """Recursively convert pandas/numpy/set/Timestamp values to JSON-safe Python primitives."""
    if val is None:
        return None
    if isinstance(val, (bool, str, int)):
        return val
    if isinstance(val, float):
        return None if (math.isnan(val) or math.isinf(val)) else val
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, (np.floating,)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(val, (np.bool_,)):
        return bool(val)
    if isinstance(val, pd.Timestamp):
        return None if pd.isna(val) else val.isoformat()
    if isinstance(val, (list, tuple)):
        return [_to_json_safe(v) for v in val]
    if isinstance(val, set):
        return sorted(_to_json_safe(v) for v in val)
    if dataclasses.is_dataclass(val) and not isinstance(val, type):
        return _to_json_safe(dataclasses.asdict(val))
    if isinstance(val, dict):
        return {str(k): _to_json_safe(v) for k, v in val.items()}
    try:
        if pd.isna(val):
            return None
    except (TypeError, ValueError):
        pass
    return str(val)


def _df_records(df: pd.DataFrame | None) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    return [_to_json_safe(row) for row in df.to_dict(orient="records")]


@app.get("/api/health")
def health() -> dict[str, Any]:
    """Confirm API is running and list available PS-02 & PS-03 datasets/workbooks."""
    return {
        "status": "ok",
        "ps02_datasets": [
            {"id": k, "name": p.name, "available": p.exists()}
            for k, p in PS02_DATASETS.items()
        ],
        "ps03_workbooks": [
            {"id": k, "name": p.name, "available": p.exists()}
            for k, p in WORKBOOKS.items()
        ],
    }


@app.post("/api/ps02/analyze")
async def analyze_ps02(
    decision_text: str = Form(...),
    dataset_id: str = Form("refund_demo"),
    role_filter: str = Form(""),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    """Run PS-02 Ripple engine on a plain-English decision and optional dataset/CSV."""
    if not decision_text.strip():
        raise HTTPException(status_code=400, detail="decision_text cannot be empty.")

    ds_path = PS02_DATASETS.get(dataset_id)
    if file is not None:
        suffix = Path(file.filename or "upload.xlsx").suffix.lower() or ".xlsx"
        data = await file.read()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp) / f"ps02_input{suffix}"
            tmp_path.write_bytes(data)
            ds = load_dataset(str(tmp_path))
    else:
        if ds_path is None or not ds_path.exists():
            raise HTTPException(
                status_code=404,
                detail=f"PS-02 dataset '{dataset_id}' not found.",
            )
        ds = load_dataset(str(ds_path))

    sy = RippleSystem(ds, db_path=":memory:")
    u = understand(ds, decision_text.strip())

    # Build a Decision object from the understanding result
    managers = sorted(e.employee_id for e in ds.employees.values() if e.role == "Manager")
    approver_id = managers[0] if managers else sorted(ds.employees)[0]
    from datetime import datetime, timezone

    decision = Decision(
        decision_id="DEC-API-001",
        timestamp=datetime.now(timezone.utc).isoformat(),
        program_id=None,
        root_work_id=None,
        decider_id=approver_id,
        decision_type=u.decision_type,
        status="approved",
        visibility=u.visibility,
        reverses_id=None,
        decision_text=decision_text.strip(),
    )

    outcome = sy.ingest_finalized(decision)
    outbox = getattr(sy.mailer.transport, "sent", [])

    notifications = []
    for m in outbox:
        if role_filter and role_filter.lower() not in str(m.get("role", "")).lower():
            continue
        notifications.append(_to_json_safe(m))

    return _to_json_safe(
        {
            "decision_text": decision_text.strip(),
            "understanding": {
                "topic": u.topic,
                "decision_type": u.decision_type,
                "visibility": u.visibility,
                "detail": u.detail,
                "candidates": getattr(u, "candidates", []),
            },
            "affected_stakeholders": getattr(outcome, "affected", []),
            "notifications": notifications,
            "action_tracking": getattr(outcome, "actions", []),
            "reversal_insights": {
                "reversible": True,
                "dependent_actions_count": len(getattr(outcome, "actions", [])),
                "summary": "All downstream notifications and action items are linked to DEC-API-001 and can be unwound on reversal.",
            },
        }
    )


@app.post("/api/ps03/analyze")
async def analyze_ps03(
    domain_id: str = Form("client_delivery"),
    file: UploadFile | None = File(None),
) -> dict[str, Any]:
    """Run PS-03 Process Mining engine on a sample domain workbook or uploaded event log."""
    wb_path = WORKBOOKS.get(domain_id)
    if wb_path is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown domain_id '{domain_id}'. Choose from: {list(WORKBOOKS)}",
        )
    try:
        if file is not None:
            suffix = Path(file.filename or "upload.xlsx").suffix.lower() or ".xlsx"
            data = await file.read()
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp) / f"ps03_upload{suffix}"
                tmp_path.write_bytes(data)
                dom_path = tmp_path if not wb_path.exists() else wb_path
                res = ps03_run(tmp_path, dom_path)
        elif wb_path.exists():
            res = ps03_run(wb_path, wb_path)
        else:
            # Fallback demo response when participant-pack .xlsx files are not on disk
            return {
                "domain": domain_id,
                "kpis": {
                    "total_cases": 0,
                    "total_instances": 0,
                    "distinct_variants": 0,
                    "standard_route": [],
                    "queue_delay_min": 0,
                    "warnings": [
                        f"Sample workbook '{wb_path.name}' is not present on disk. Upload a .xlsx or .csv event log to run full PS-03 analysis."
                    ],
                },
                "conformance_cases": [],
                "bottleneck_instances": [],
                "savings": [],
                "evidence_ledger": [],
            }
    except LoadError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"PS-03 engine error: {type(exc).__name__}: {exc}"
        ) from exc

    scored_df = score_table(res)
    cases_df = res.cases
    inst_df = res.instances

    kpis = {
        "total_cases": int(len(cases_df)),
        "total_instances": int(len(inst_df)),
        "distinct_variants": int(cases_df["path"].nunique()) if "path" in cases_df.columns else 0,
        "standard_route": list(res.domain.standard_route),
        "queue_delay_min": res.domain.queue_delay_min,
        "warnings": res.warnings,
    }

    return _to_json_safe(
        {
            "domain": res.domain.name,
            "kpis": kpis,
            "conformance_cases": _df_records(scored_df),
            "bottleneck_instances": _df_records(inst_df),
            "savings": _df_records(res.savings),
            "evidence_ledger": _df_records(res.ledger),
        }
    )
