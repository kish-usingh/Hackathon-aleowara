"""Shared contract for the PS-03 engine. Every module imports its types from here.

Changing a column list or a dataclass here changes the interface between owners; agree it with
the whole team first (design doc: docs/designs/ps03-unwritten-process.md).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

# Raw table column signatures. domain.load_tables() identifies tables by these, never by sheet name.
EVENT_COLS = ["event_id", "case_id", "activity", "lifecycle", "timestamp", "step_instance"]
CASE_COLS_RAW = ["case_id", "opened_at", "status", "route_authorization"]
SOP_COLS = ["route", "sequence", "activity", "control"]
POLICY_COLS = ["rule", "description"]

# engine.instances() output: one row per activity instance (a Start/Complete pair).
INSTANCE_COLS = [
    "case_id", "step_instance", "activity",
    "start", "complete",            # pd.Timestamp; NaT when the event is missing
    "wait_min", "proc_min",         # int minutes; wait per P2, processing = complete - start
    "actor_id", "department",
    "start_event_id", "complete_event_id",
    "flags",                        # list[str], e.g. ["open_step"], ["overlap"]
]

# engine.cases() output: one row per case. These first columns are what the jury key scores.
CASE_COLS = [
    "case_id", "path",              # path: activities joined with PATH_SEP
    "elapsed_minutes", "longest_wait_activity", "longest_wait_minutes",
    "n_steps", "opened_at", "status", "route_authorization",
    "priority", "complexity",       # copied from Cases (NA if absent); assess groups fast-path by complexity
    "flags",                        # list[str], case-level data-quality flags
]

# assess.label_cases() appends these columns to the cases table.
LABEL_COLS = ["labels", "harm_class", "evidence_event_ids"]

PATH_SEP = " > "

# Case flags (data quality). Any module may add these; the UI and CSV show them all.
FLAG_DATA_ISSUE = "data_issue"            # dropped event: missing or unparseable timestamp
FLAG_OPEN_STEP = "open_step"              # Start without Complete
FLAG_ORPHAN_COMPLETE = "orphan_complete"  # Complete without Start (instance dropped)
FLAG_UNKNOWN_ACTIVITY = "unknown_activity"
FLAG_OVERLAP = "overlap"                  # negative wait clamped to 0
FLAG_NO_CASE_ROW = "no_case_row"          # opened_at fell back to first Start

# Harm classes, most severe first (assess picks the most severe label's class).
HARM_ORDER = ["harmful", "investigate", "inefficiency", "beneficial", "conforming", "not_assessed"]


@dataclass
class Tables:
    """Raw tables found in one input file. Only `events` is required."""
    events: pd.DataFrame
    cases: pd.DataFrame | None = None
    sop: pd.DataFrame | None = None
    policies: pd.DataFrame | None = None
    source: str = ""
    found_in: dict[str, str] = field(default_factory=dict)  # table name -> sheet/file it came from


@dataclass
class Domain:
    """Everything domain-specific, read from a workbook's SOP and Policies tables."""
    name: str
    standard_route: list[str]
    alternative_route: list[str]
    mandatory_controls: set[str]
    alternative_only: set[str]      # in the alternative route but not the standard one
    final_activity: str             # last step of the standard route
    policies: dict[str, str] = field(default_factory=dict)
    queue_delay_min: int = 480      # eng review D3: measured gap, normal <= 385, injected >= 643
    elapsed_start: str = "opened_at"  # or "first_start"; open question for the organizers

    @property
    def activities(self) -> set[str]:
        return set(self.standard_route) | set(self.alternative_route)


@dataclass
class Finding:
    """One ledger entry. Counts and measured times are evidence; projections are assumptions."""
    id: str
    part: int                       # which of the six problem-statement parts (1-6)
    claim: str
    metric: float | int | None
    n_cases: int
    event_ids: list[str]
    label: str                      # "evidence" | "assumption"
    caveat: str = ""                # required when label == "assumption"
    data_needed: str = ""

    def __post_init__(self) -> None:
        if self.label not in ("evidence", "assumption"):
            raise ValueError(f"Finding.label must be evidence or assumption, got {self.label!r}")
        if self.label == "assumption" and not self.caveat:
            raise ValueError(f"Finding {self.id}: an assumption needs a caveat")
