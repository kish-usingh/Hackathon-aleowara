"""Plain-English understanding, department translation, the redaction gate, optional LLM, and the 'done' status."""
import json
from dataclasses import replace

import pytest

from ripple.intake import Engine
from ripple.llm import AnthropicLLM, llm_from_env
from ripple.system import RippleSystem
from ripple.translate import LLMTranslator, TaskContext, TemplateTranslator
from ripple.understand import detect_topic, extract_detail, understand


# ---------------------------------------------------------------- understanding
def test_reads_the_boss_sentence(ds):
    u = understand(ds, "Reduce refund window to 14 days.")
    assert (u.decision_type, u.topic, u.detail, u.visibility) == ("Scope change", "refund", "14 days", "Internal")
    assert u.confidence == "high" and u.candidates and "Support" in u.candidates[0].teams
    assert "refund" in u.candidates[0].reason


@pytest.mark.parametrize("text,dtype,topic", [
    ("Postpone the launch by 2 weeks", "Reschedule", "launch"),
    ("Cancel the security audit", "Cancel", "security"),
    ("Pause the contract renewal", "Suspend", "contract"),
    ("Cut the marketing budget by 10%", "Budget revision", "budget"),
])
def test_type_and_topic(ds, text, dtype, topic):
    u = understand(ds, text)
    assert u.decision_type == dtype and u.topic == topic


def test_sensitive_words_suggest_confidential(ds):
    u = understand(ds, "Reduce salary bands, keep this confidential")
    assert u.visibility == "Confidential" and "salary" in u.visibility_reason


def test_gibberish_is_low_confidence_and_has_no_guess(ds):
    u = understand(ds, "do the thing")
    assert u.confidence == "low" and u.candidates == []


def test_program_mention_steers_the_match(ds):
    u = understand(ds, "Postpone the launch in program 5 by 2 weeks")
    assert ds.work_items[u.candidates[0].work_id].program_id == "P005"


def test_detail_and_topic_helpers():
    assert extract_detail("cut to 14 days") == "14 days" and extract_detail("no number here") is None
    assert detect_topic("chargeback policy") == "refund" and detect_topic("lunch menu") is None


def test_llm_reading_is_validated_and_falls_back(ds):
    class Good:
        name = "fake"
        def complete(self, p, max_tokens=300): return 'Sure: {"type": "Cancel", "topic": "pricing", "visibility": "Confidential"}'
    u = understand(ds, "Reduce refund window to 14 days.", llm=Good())
    assert (u.decision_type, u.topic, u.visibility) == ("Cancel", "pricing", "Confidential") and "LLM" in u.engine

    class Bad:
        name = "fake"
        def complete(self, p, max_tokens=300): return "I cannot help"
    u2 = understand(ds, "Reduce refund window to 14 days.", llm=Bad())
    assert u2.topic == "refund" and "unavailable" in u2.engine

    class Wild:
        name = "fake"
        def complete(self, p, max_tokens=300): return '{"type": "Explode", "topic": "nonsense", "visibility": "Public"}'
    u3 = understand(ds, "Reduce refund window to 14 days.", llm=Wild())
    assert (u3.decision_type, u3.topic, u3.visibility) == ("Scope change", "refund", "Internal")  # invalid values ignored


# ---------------------------------------------------------------- translation
def ctx(team, kind="act", redacted=False, topic="refund", detail="14 days"):
    return TaskContext(team, "Specialist", kind, "W006 Support training (due 2026-09-12)", "Support training", "Scope change",
                       None if redacted else topic, None if redacted else detail, redacted)


def test_each_department_gets_a_different_task():
    t = TemplateTranslator()
    support, finance, legal = (t.task(ctx(x)) for x in ("Support", "Finance", "Legal"))
    assert "help articles" in " ".join(support.steps) and "provision" in " ".join(finance.steps) and "terms" in " ".join(legal.steps)
    assert len({support.headline, finance.headline, legal.headline}) == 3
    assert all("14 days" in " ".join(x.steps) for x in (support, finance, legal))


def test_undo_wording_depends_on_whether_work_started():
    t = TemplateTranslator()
    assert t.task(ctx("Support", "review")).headline.startswith("UNDO")
    assert "Restore the previous refund answers" in " ".join(t.task(ctx("Support", "review")).steps)
    assert "Stand down" in " ".join(t.task(ctx("Support", "withdraw")).steps)


def test_unknown_topic_still_gets_a_department_flavoured_task():
    s = " ".join(TemplateTranslator().task(ctx("Support", topic=None, detail=None)).steps)
    assert "help articles" in s  # the Support lens


def test_redacted_task_is_department_flavoured_but_carries_nothing():
    t = TemplateTranslator().task(ctx("Support", redacted=True))
    s = t.headline + " ".join(t.steps)
    assert "customer-facing" in s and "refund" not in s.lower() and "14" not in s


def test_translated_messages_flow_through_the_engine(ds, mk):
    eng = Engine(ds, translator=TemplateTranslator())
    eng.submit(mk(decision_id="T1", root_work_id="W004", decision_type="Scope change", decision_text="Reduce refund window to 14 days."))
    support = next(a for a in eng.ledger() if ds.employees[a["recipient_id"]].team == "Support")
    assert "Your task:" in support["body"] and "14 days" in support["body"] and "help articles" in support["body"]
    assert "Reduce refund window to 14 days." in support["body"]  # the decision itself is still quoted for the cleared


def test_translator_is_never_handed_secrets_for_uncleared_people(ds, mk):
    """The gate: spy on every context the translator receives."""
    seen = []

    class Spy(TemplateTranslator):
        def task(self, c):
            seen.append(c)
            return super().task(c)

    eng = Engine(ds, translator=Spy())
    eng.submit(mk(decision_id="C1", root_work_id="W004", visibility="Confidential", decision_type="Suspend",
                  decision_text="SECRET refund plan 14 days", decider_id="E006"))
    assert seen
    for a in eng.ledger():
        cleared = ds.employees[a["recipient_id"]].clearance == "Confidential"
        if not cleared:
            assert a["redacted"] and "SECRET" not in a["body"] and "14 days" not in a["body"]
    # every context handed to the translator for an uncleared team carries no decision content at all
    uncleared_teams = {ds.employees[a["recipient_id"]].team for a in eng.ledger() if ds.employees[a["recipient_id"]].clearance != "Confidential"}
    redacted_ctx = [c for c in seen if c.redacted]
    assert redacted_ctx and {c.team for c in redacted_ctx} >= uncleared_teams
    assert all(c.topic is None and c.detail is None and c.decision_type is None for c in redacted_ctx)


def test_llm_translator_rewrites_only_when_safe():
    class Rewrite:
        name = "fake"
        def complete(self, p, max_tokens=200): return "Please change the refund answers in your scripts to the 14 days rule for W006."
    lt = LLMTranslator(Rewrite())
    ok = lt.task(ctx("Support"))
    assert ok.steps == ["Please change the refund answers in your scripts to the 14 days rule for W006."]

    class DropsNumber:
        name = "fake"
        def complete(self, p, max_tokens=200): return "Please change the refund answers in your help scripts soon."
    assert lt.task(ctx("Support")).steps != [] and LLMTranslator(DropsNumber()).task(ctx("Support")).steps == TemplateTranslator().task(ctx("Support")).steps

    class Boom:
        name = "fake"
        def complete(self, p, max_tokens=200): raise TimeoutError()
    assert LLMTranslator(Boom()).task(ctx("Support")).steps == TemplateTranslator().task(ctx("Support")).steps


def test_llm_never_sees_a_redacted_context():
    calls = []

    class Spy:
        name = "fake"
        def complete(self, p, max_tokens=200): calls.append(p); return "x" * 50
    LLMTranslator(Spy()).task(ctx("Support", redacted=True))
    assert calls == []


def test_llm_client_builds_a_request_and_reads_the_reply(monkeypatch):
    sent = {}

    def post(payload):
        sent.update(payload)
        return {"content": [{"type": "text", "text": " hello "}]}
    llm = AnthropicLLM("k", "claude-haiku-5-5", post=post)
    assert llm.complete("hi") == "hello" and sent["model"] == "claude-haiku-5-5" and sent["messages"][0]["content"] == "hi"
    monkeypatch.delenv("RIPPLE_LLM", raising=False)
    assert llm_from_env() is None
    monkeypatch.setenv("RIPPLE_LLM", "anthropic"); monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        llm_from_env()


# ---------------------------------------------------------------- 'done' status, undo
def test_task_done_flow_and_reversal_asks_to_undo(ds, mk):
    sysm = RippleSystem(ds, translator=TemplateTranslator())
    p = sysm.propose(replace(mk(decision_id="U1", root_work_id="W004", decision_type="Scope change", decision_text="Reduce refund window to 14 days.", decider_id="E006"), status="draft"))
    sysm.approve(p["proposal_id"], p["approver_id"])
    mine = sysm.engine.inbox("E017")[0]  # Support
    assert sysm.engine.complete(mine["action_id"], "E017")
    assert sysm.engine.inbox("E017")[0]["status"] == "done" and sysm.engine.inbox("E017")[0]["completed_at"]
    assert not sysm.engine.complete(mine["action_id"], "E017")  # not twice
    other = sysm.engine.inbox("E012")[0]
    assert not sysm.engine.complete(other["action_id"], "E017")  # not someone else's
    rp = sysm.propose_reversal("U1", "E006")
    sysm.approve(rp["proposal_id"], rp["approver_id"])
    undo = next(a for a in sysm.engine.inbox("E017") if a["decision_id"] == rp["decision"].decision_id)
    assert undo["kind"] == "review" and undo["title"].startswith("UNDO") and "Restore the previous refund answers" in undo["body"]
    assert next(a for a in sysm.engine.inbox("E017") if a["decision_id"] == "U1")["status"] == "withdrawn"
    stand = next(a for a in sysm.engine.inbox("E012") if a["decision_id"] == rp["decision"].decision_id)
    assert stand["kind"] == "withdraw" and "Stand down" in stand["body"]


def test_older_ledger_files_get_the_new_column(ds, tmp_path):
    import sqlite3
    db = str(tmp_path / "old.db")
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE actions(action_id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id TEXT, recipient_id TEXT, kind TEXT, status TEXT, "
                "work_ids TEXT, redacted INTEGER, title TEXT, body TEXT, why TEXT, created_at TEXT, updated_at TEXT, acknowledged_at TEXT, withdrawn_by TEXT)")
    con.commit(); con.close()
    eng = Engine(ds, db)
    assert "completed_at" in {r[1] for r in eng.db.execute("PRAGMA table_info(actions)")}


# ---------------------------------------------------------------- the refund demo data (and the finding behind it)
def test_official_data_has_no_decision_reaching_both_finance_and_support(ds):
    """Documented finding: this is WHY the refund demo workbook adds two links."""
    from ripple.propagate import propagate
    both = [w for w in ds.work_items
            if {"Finance", "Support"} <= {ds.work_items[x].team for x in propagate(ds, w).work_ids if ds.work_items[x].is_open}]
    assert both == []


def test_refund_demo_workbook_matches_the_boss_script():
    from ripple.model import load_dataset
    ds2 = load_dataset("data/PS02_refund_demo.xlsx")
    assert ds2.edge_count == 134
    u = understand(ds2, "Reduce refund window to 14 days.")
    top = u.candidates[0]
    assert top.work_id == "W007" and {"Finance", "Support", "Legal", "Sales"} <= set(top.teams)
    sysm = RippleSystem(ds2, translator=TemplateTranslator())
    from ripple.model import parse_decision
    d = parse_decision({"decision_id": "N1", "root_work_id": "W007", "decision_type": "Scope change", "status": "draft", "visibility": "Internal",
                        "decision_text": "Reduce refund window to 14 days.", "decider_id": "E001"})
    p = sysm.propose(d)
    sysm.approve(p["proposal_id"], p["approver_id"])
    support, finance = sysm.engine.inbox("E017")[0], sysm.engine.inbox("E020")[0]
    assert support["title"] != finance["title"]
    assert "help articles" in support["body"] and "provision" in finance["body"]
    assert "14 days" in support["body"] and "14 days" in finance["body"]
    assert sysm.engine.inbox("E007") == []  # Design is not affected and hears nothing


def test_official_workbook_is_untouched_by_the_demo_variant():
    import hashlib, pathlib
    from ripple.model import load_dataset
    off, var = load_dataset("data/PS02_Ripple_Effect.xlsx"), load_dataset("data/PS02_refund_demo.xlsx")
    assert off.edge_count == 132 and var.edge_count == 134
    assert len(off.decisions) == len(var.decisions) == 60
