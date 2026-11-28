"""PS-03 The Unwritten Process: Streamlit UI. Run: .venv/bin/streamlit run app.py"""
from __future__ import annotations

import tempfile
from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

from ps03.cli import LoadError, run, score_table

ROOT = Path(__file__).resolve().parent
PACK = ROOT / "INNOVEDAM_2026_Participant_Pack"
WORKBOOKS = {
    "Client delivery": PACK / "PS03_1_Client_Delivery.xlsx",
    "Procure to pay": PACK / "PS03_2_Procure_to_Pay.xlsx",
    "IT incident": PACK / "PS03_3_IT_Incident.xlsx",
    "Employee onboarding": PACK / "PS03_4_Employee_Onboarding.xlsx",
}


def as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    if isinstance(value, str):
        return [v.strip() for v in value.split(";") if v.strip()]
    try:
        return [] if pd.isna(value) else [value]
    except (TypeError, ValueError):
        return [value]


def label_group(label: str) -> str:
    """Eng review D4: every repeat_step label is shown as the jury's 'repeat approval'."""
    return "repeat approval" if str(label).startswith("repeat_step") else str(label)


@st.cache_data(show_spinner="Running the engine...")
def run_workbook(path: str):
    return run(path, path)


@st.cache_data(show_spinner="Scoring uploaded cases...")
def run_upload(data: bytes, suffix: str, domain_path: str):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / f"upload{suffix}"
        p.write_bytes(data)
        result = run(p, domain_path)
    return result, score_table(result)


st.set_page_config(page_title="PS-03 The Unwritten Process", layout="wide")
st.sidebar.title("PS-03")
domain_label = st.sidebar.selectbox("Domain", list(WORKBOOKS))
wb_path = WORKBOOKS[domain_label]
st.title(f"The Unwritten Process: {domain_label}")

try:
    res = run_workbook(str(wb_path))
except LoadError as exc:
    st.error(str(exc))
    st.stop()
except Exception as exc:  # show, never a traceback
    st.error(f"The engine failed on {wb_path.name}: {type(exc).__name__}: {exc}")
    st.stop()

cases = res.cases
inst = res.instances
st.sidebar.metric("Cases", len(cases))
st.sidebar.metric("Activity instances", len(inst))
st.sidebar.caption(f"Standard route: {' > '.join(res.domain.standard_route)}")

tabs = st.tabs(["Data quality", "Paths and variants", "Conformance", "Bottlenecks",
                "Optimization", "Evidence ledger", "Score new cases"])

with tabs[0]:
    st.subheader("Tables found")
    st.table(pd.DataFrame(
        [{"table": k, "found in": v} for k, v in res.tables.found_in.items()]))
    for w in res.warnings:
        st.warning(w)
    flags = Counter(f for v in cases.get("flags", []) for f in as_list(v))
    if flags:
        st.subheader("Data-quality flags")
        st.table(pd.DataFrame(flags.most_common(), columns=["flag", "cases"]))
        flagged = cases[cases["flags"].map(lambda v: bool(as_list(v)))]
        st.dataframe(flagged[["case_id", "path", "flags"]].astype(str), hide_index=True)
    else:
        st.success("No data-quality flags: every Start has a Complete and every activity is known.")

with tabs[1]:
    st.subheader("Variants")
    counts = cases["path"].value_counts().rename_axis("path").reset_index(name="cases")
    counts["%"] = (100 * counts["cases"] / max(len(cases), 1)).round(1)
    st.caption(f"{len(counts)} distinct paths across {len(cases)} cases")
    st.dataframe(counts, hide_index=True, width="stretch")

with tabs[2]:
    st.subheader("Labels")
    lab = Counter(label_group(l) for v in cases["labels"] for l in as_list(v))
    st.table(pd.DataFrame(lab.most_common(), columns=["label", "cases"]))
    repeats = Counter(l for v in cases["labels"] for l in as_list(v)
                      if str(l).startswith("repeat_step"))
    if repeats:
        st.markdown("**repeat approval** (all repeated steps)")
        st.table(pd.DataFrame(repeats.most_common(), columns=["repeat_step label", "cases"]))
    st.subheader("Harm classes")
    st.table(cases["harm_class"].value_counts().rename_axis("harm class").reset_index(name="cases"))
    st.subheader("Cases")
    st.dataframe(score_table(res), hide_index=True, width="stretch")

with tabs[3]:
    st.subheader("Median wait vs processing per activity (minutes)")
    order = list(dict.fromkeys(res.domain.standard_route + res.domain.alternative_route))
    per = inst.groupby("activity")[["wait_min", "proc_min"]].median()
    per = per.reindex([a for a in order if a in per.index] +
                      [a for a in per.index if a not in order])
    per.columns = ["median wait", "median processing"]
    st.bar_chart(per)
    per["instances"] = inst.groupby("activity").size()
    st.dataframe(per, width="stretch")
    st.caption(f"Queue delay threshold: wait > {res.domain.queue_delay_min} min.")

with tabs[4]:
    st.subheader("Savings")
    st.dataframe(res.savings, hide_index=True, width="stretch")
    st.subheader("Recommendations (ranked by minutes recoverable)")
    led = res.ledger.set_index("id") if "id" in res.ledger.columns else pd.DataFrame()
    sav = res.savings.sort_values("rank") if "rank" in res.savings.columns else res.savings
    if sav.empty:
        st.info("No recoverable minutes found.")
    for _, r in sav.iterrows():
        fid = r.get("finding_id", "")
        f = led.loc[fid] if fid in led.index else {}
        badge = "EVIDENCE" if r.get("label") == "evidence" else "ASSUMPTION"
        st.markdown(f"{r.get('rank', '-')}. **{r.get('issue', '')}**: {r.get('minutes', 0):,.0f} min "
                    f"across {r.get('n_cases', '')} cases [{badge}]  \n"
                    f"{f.get('claim', '') if len(f) else ''}"
                    + (f"  \n_Caveat: {f['caveat']}_" if len(f) and f.get("caveat") else ""))

with tabs[5]:
    st.subheader("Evidence ledger")
    st.caption("EVIDENCE = counted or measured from the log. ASSUMPTION = a projection; "
               "read its caveat.")
    for _, r in res.ledger.iterrows():
        badge = "EVIDENCE" if r.get("label") == "evidence" else "ASSUMPTION"
        color = "green" if badge == "EVIDENCE" else "orange"
        ids = as_list(r.get("event_ids"))
        with st.container(border=True):
            st.markdown(f":{color}[**{badge}**] {r.get('claim', '')}")
            st.caption(f"Finding {r.get('id', '')} | part {r.get('part', '')} | "
                       f"n_cases {r.get('n_cases', '')} | metric {r.get('metric', '')}")
            if r.get("caveat"):
                st.markdown(f"_Caveat: {r['caveat']}_")
            if r.get("data_needed"):
                st.markdown(f"Data needed: {r['data_needed']}")
            if ids:
                shown = ", ".join(map(str, ids[:20]))
                st.code(shown + (f" ... (+{len(ids) - 20} more)" if len(ids) > 20 else ""),
                        language=None)

with tabs[6]:
    st.subheader(f"Score new cases against {domain_label}")
    up = st.file_uploader("Event log file (.xlsx or .csv, any sheet names)", type=["xlsx", "csv"])
    if up is not None:
        try:
            new_res, scored = run_upload(up.getvalue(), Path(up.name).suffix.lower(), str(wb_path))
        except LoadError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Could not score {up.name}: {type(exc).__name__}: {exc}")
        else:
            for w in new_res.warnings:
                st.warning(w)
            st.caption(f"{len(scored)} cases scored")
            st.dataframe(scored, hide_index=True, width="stretch")
            st.download_button("Download CSV", scored.to_csv(index=False).encode(),
                               file_name=f"{Path(up.name).stem}_scored.csv", mime="text/csv")
