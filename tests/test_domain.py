import pandas as pd
import pytest

from ps03.domain import detect_domain, load_domain, load_tables
from ps03.schema import EVENT_COLS
from tests.conftest import WORKBOOKS


def _sheets(path):
    return pd.read_excel(path, sheet_name=None)


def test_workbook_loads_all_tables(workbook):
    t = load_tables(workbook)
    assert t.found_in == {"events": "Event_Log", "cases": "Cases", "sop": "SOP",
                          "policies": "Policies"}
    assert pd.api.types.is_datetime64_any_dtype(t.events["timestamp"])
    assert pd.api.types.is_datetime64_any_dtype(t.cases["opened_at"])
    assert len(t.events) == len(_sheets(workbook)["Event_Log"])


def test_domain_from_sop(workbook):
    d = load_domain(workbook)
    sop = _sheets(workbook)["SOP"]
    std = sop[sop.route == "Standard"].sort_values("sequence")
    assert d.standard_route == std.activity.tolist()
    assert len(d.standard_route) == 8
    assert len(d.mandatory_controls) == 1
    assert len(d.alternative_only) == 1
    assert d.alternative_only <= set(d.alternative_route)
    assert d.final_activity == d.standard_route[-1]
    assert set(d.policies) == {"P1", "P2", "P3", "P4", "P5"}
    assert d.name == workbook.stem.split("_", 2)[2].lower()


def test_sop_sorted_by_sequence_not_row_order(client_delivery, tmp_path):
    sheets = _sheets(client_delivery)
    out = tmp_path / "shuffled.xlsx"
    with pd.ExcelWriter(out) as w:
        sheets["Event_Log"].to_excel(w, sheet_name="log", index=False)
        sheets["SOP"].sample(frac=1, random_state=1).to_excel(w, sheet_name="rules", index=False)
    assert load_domain(out).standard_route == load_domain(client_delivery).standard_route


def test_renamed_sheets_still_load(client_delivery, tmp_path):
    sheets = _sheets(client_delivery)
    out = tmp_path / "jury.xlsx"
    with pd.ExcelWriter(out) as w:
        sheets["Readme"].to_excel(w, sheet_name="Notes", index=False)
        sheets["Cases"].to_excel(w, sheet_name="Sheet1", index=False)
        sheets["Event_Log"].to_excel(w, sheet_name="held_out_2", index=False)
    t = load_tables(out)
    assert t.found_in == {"cases": "Sheet1", "events": "held_out_2"}
    assert t.sop is None and t.policies is None
    assert len(t.events) == len(sheets["Event_Log"])


def test_csv_event_log_loads(client_delivery, tmp_path):
    events = _sheets(client_delivery)["Event_Log"]
    out = tmp_path / "events.csv"
    events.to_csv(out, index=False)
    t = load_tables(out)
    assert t.found_in == {"events": "events.csv"}
    assert t.cases is None
    assert len(t.events) == len(events)
    assert t.events["timestamp"].notna().all()


@pytest.mark.parametrize("drop", [["timestamp"], ["case_id", "step_instance"]])
def test_missing_event_columns_raise(client_delivery, tmp_path, drop):
    sheets = _sheets(client_delivery)
    out = tmp_path / "bad.xlsx"
    with pd.ExcelWriter(out) as w:
        sheets["Event_Log"].drop(columns=drop).to_excel(w, sheet_name="log", index=False)
        sheets["Employees"].to_excel(w, sheet_name="staff", index=False)
    with pytest.raises(ValueError) as exc:
        load_tables(out)
    msg = str(exc.value)
    for col in drop:
        assert col in msg
    assert "log" in msg and "staff" in msg


def test_headers_normalized(client_delivery, tmp_path):
    events = _sheets(client_delivery)["Event_Log"]
    events.columns = [f"  {c.upper()} " for c in events.columns]
    out = tmp_path / "upper.csv"
    events.to_csv(out, index=False)
    t = load_tables(out)
    assert set(EVENT_COLS) <= set(t.events.columns)
    assert "actor_id" in t.events.columns


def test_bad_timestamp_coerced_not_dropped(client_delivery, tmp_path):
    events = _sheets(client_delivery)["Event_Log"]
    events.loc[0, "timestamp"] = "not a date"
    out = tmp_path / "events.csv"
    events.to_csv(out, index=False)
    t = load_tables(out)
    assert len(t.events) == len(events)
    assert t.events["timestamp"].isna().sum() == 1


@pytest.fixture(scope="module")
def domains():
    return {name: load_domain(path) for name, path in WORKBOOKS.items()}


@pytest.mark.parametrize("name", sorted(WORKBOOKS))
def test_detect_domain(domains, name):
    t = load_tables(WORKBOOKS[name])
    assert detect_domain(t, domains) == (name, 1.0)
