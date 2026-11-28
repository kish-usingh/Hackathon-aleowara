"""Turn one decision into a different, concrete task for each department.

TemplateTranslator is the default: offline, deterministic, no model. LLMTranslator (optional) only REWRITES the wording of a task
and only for recipients who may see the decision; anything it returns that drops a number or looks wrong is thrown away.
Redacted recipients never get decision content here: they get a department-flavoured safe instruction that carries no secrets.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .understand import detect_topic, extract_detail


@dataclass
class TaskContext:
    team: str
    role: str
    kind: str  # act | withdraw | review
    work: str  # "W074 Launch assets (due 2026-10-02)"
    deliverable: str
    decision_type: str | None
    topic: str | None  # None when the recipient may not see the decision
    detail: str | None
    redacted: bool
    tier: str = "need_to_act"
    seen: bool = False  # on a reversal: they had seen the message but not finished the task


@dataclass
class Task:
    headline: str
    steps: list[str] = field(default_factory=list)

    def text(self) -> str:
        return "Your task:\n" + "\n".join(f"  {i}. {s}" for i, s in enumerate(self.steps, 1))


LENS = {
    "Product": "Check the product plan, roadmap and release notes for anything that depends on this.",
    "Engineering": "Check the code, configuration and tests that depend on this and plan the change.",
    "Design": "Update designs, wording and mock-ups that show this.",
    "Marketing": "Update campaign copy, landing pages and FAQs that mention this.",
    "Sales": "Update quotes, talk tracks and open deals that mention this.",
    "Support": "Update help articles, macros and call scripts, and tell customers who ask.",
    "Finance": "Update forecasts, provisions and approvals that depend on this.",
    "Legal": "Check contracts and customer terms for wording that must change.",
    "Operations": "Update fulfilment, delivery and returns procedures.",
    "Security": "Check the controls, access and audit evidence this touches.",
}

SAFE = {  # what an uncleared person is told to do: department-flavoured, but carrying no decision content
    "Product": "Hold any roadmap or release-note change tied to this work",
    "Engineering": "Hold any code or configuration change tied to this work",
    "Design": "Hold any design change tied to this work",
    "Marketing": "Hold any campaign or public wording change tied to this work",
    "Sales": "Hold any quote or customer promise tied to this work",
    "Support": "Hold any customer-facing change tied to this work",
    "Finance": "Hold any payment, forecast or provision change tied to this work",
    "Legal": "Hold any contract or terms change tied to this work",
    "Operations": "Hold any delivery or process change tied to this work",
    "Security": "Hold any access or control change tied to this work",
}

VERB = {"Cancel": "Stop work on", "Suspend": "Put on hold", "Reschedule": "Reschedule", "Budget revision": "Re-plan the budget for",
        "Scope change": "Adjust", "Reverse": "Review"}

# topic -> team -> (headline, do-steps, undo-steps). {d} = the detail from the sentence (e.g. "14 days").
PLAYBOOK = {
    "refund": {
        "Support": ("Refund window changes: update what you tell customers",
                    ["Update the refund answers in your help articles, macros and call scripts to the new rule ({d}).",
                     "Check open tickets that mention refunds and reply with what now applies."],
                    ["Restore the previous refund answers in your help articles, macros and scripts.", "Re-check open refund tickets against the old rule."]),
        "Finance": ("Refund window changes: adjust the numbers",
                    ["Adjust the refund provision and approvals to the new rule ({d}).", "Re-check pending refund requests against it."],
                    ["Put the refund provision and approvals back to the previous rule.", "Re-check pending refund requests against the old rule."]),
        "Legal": ("Refund window changes: check the terms",
                  ["Review the customer terms that mention the refund window and confirm the new wording ({d}).", "Flag any contract that promises something different."],
                  ["Keep the previous refund wording in the customer terms.", "Withdraw any wording drafted for the new rule."]),
        "Marketing": ("Refund window changes: fix what we publish",
                      ["Update campaign copy, FAQs and landing pages that quote the refund window ({d}).", "Pause anything scheduled that states the old rule."],
                      ["Restore the previous refund wording on landing pages and FAQs.", "Re-enable anything you paused."]),
        "Sales": ("Refund window changes: update what you promise",
                  ["Update quotes and talk tracks to the new refund rule ({d}).", "Tell open prospects who were promised the old window."],
                  ["Go back to the previous refund promise in quotes and talk tracks.", "Tell prospects the earlier terms still apply."]),
        "Engineering": ("Refund window changes: change the eligibility rule",
                        ["Change the refund-eligibility rule or setting to the new window ({d}).", "Add or update tests that cover the cut-off day."],
                        ["Revert the refund-eligibility change.", "Re-run the tests against the previous window."]),
        "Product": ("Refund window changes: update the policy page",
                    ["Update the refund policy page and release notes ({d}).", "Check the product flows that show the refund window."],
                    ["Restore the previous refund policy page and release notes."]),
        "Operations": ("Refund window changes: update returns handling",
                       ["Update returns and refund handling steps to the new window ({d}).", "Tell the people who process returns."],
                       ["Go back to the previous returns handling steps."]),
        "Design": ("Refund window changes: update the screens",
                   ["Update the screens and wording that show the refund window ({d})."], ["Restore the previous refund wording on the screens."]),
        "Security": ("Refund window changes: check for fraud impact",
                     ["Check whether the new window ({d}) changes any refund-fraud controls."], ["Restore the previous refund-fraud checks."]),
    },
    "pricing": {
        "Finance": ("Pricing changes: update the numbers", ["Update price lists, forecasts and approvals for the change ({d}).", "Re-check open invoices."], ["Restore the previous price lists and forecasts."]),
        "Sales": ("Pricing changes: update what you quote", ["Update quotes and open deals to the new pricing ({d}).", "Tell prospects who were quoted the old price."], ["Go back to the previous quotes."]),
        "Marketing": ("Pricing changes: fix what we publish", ["Update price mentions in campaigns and the website ({d})."], ["Restore the previous price mentions."]),
        "Legal": ("Pricing changes: check the terms", ["Check contracts and customer terms that state the price ({d})."], ["Keep the previous price wording."]),
        "Support": ("Pricing changes: update what you tell customers", ["Update billing answers in help articles and scripts ({d})."], ["Restore the previous billing answers."]),
    },
    "launch": {
        "Marketing": ("Launch changes: move the assets", ["Move scheduled campaign assets to match the change ({d}).", "Tell partners who were promised the old date."], ["Put the campaign assets back to the original schedule."]),
        "Sales": ("Launch changes: reset customer promises", ["Update delivery promises on open deals ({d}).", "Tell prospects about the new timing."], ["Go back to the previous delivery promises."]),
        "Support": ("Launch changes: update readiness", ["Update support readiness and training to the new timing ({d})."], ["Go back to the previous readiness plan."]),
        "Engineering": ("Launch changes: revise delivery", ["Revise the delivery plan and release schedule ({d})."], ["Restore the previous delivery plan."]),
        "Product": ("Launch changes: update the plan", ["Update the roadmap and release notes ({d})."], ["Restore the previous roadmap and release notes."]),
    },
    "budget": {
        "Finance": ("Budget changes: re-plan", ["Update the forecast and approvals for the new budget ({d}).", "Tell the teams whose spend changes."], ["Restore the previous forecast and approvals."]),
        "Operations": ("Budget changes: adjust spending", ["Adjust planned spending to the new budget ({d})."], ["Restore the previous spending plan."]),
        "Legal": ("Budget changes: check commitments", ["Check contracts that commit spend affected by the change ({d})."], ["Keep the previous commitments."]),
    },
    "security": {
        "Security": ("Security change: re-check controls", ["Re-check the controls and evidence affected ({d}).", "Record what you checked."], ["Restore the previous control settings and evidence."]),
        "Engineering": ("Security change: update the code", ["Update the code and configuration affected ({d})."], ["Revert the security-related changes."]),
        "Legal": ("Security change: check obligations", ["Check notification and compliance duties triggered ({d})."], ["Withdraw any notices drafted for this change."]),
    },
}


class TemplateTranslator:
    name = "built-in department playbook (offline)"

    def task(self, c: TaskContext) -> Task:
        d = c.detail or "the new rule"
        if c.redacted:  # no decision content, ever
            base = SAFE.get(c.team, "Hold any change tied to this work")
            if c.kind == "act":
                return Task(f"{c.team}: hold changes tied to {c.deliverable}",
                            [f"{base} ({c.work}) until your manager confirms what to do.", "Tell your manager when you have done this."])
            if c.kind == "review":  # they FINISHED the task: an undo task, still without a word of the decision
                return Task(f"{c.team}: UNDO what you changed",
                            [f"Undo what you changed for {c.work} and put it back as it was.", "Tell your manager when it is restored."])
            if c.seen:
                return Task(f"{c.team}: stop work, the earlier instruction is withdrawn",
                            ["Stop: this task is cancelled.", "If you already changed anything, put it back and tell your manager."])
            return Task(f"{c.team}: the earlier instruction is withdrawn",
                        ["Stand down: you do not need to act on the earlier instruction.", "If you already changed anything, restore it and tell your manager."])
        entry = PLAYBOOK.get(c.topic or "", {}).get(c.team)
        if c.tier == "fyi" and c.kind in ("withdraw", "review"):  # FYI people never get a task, not even an undo task
            return Task("FYI update: the earlier change is withdrawn", ["Update: the earlier change was reversed. Nothing for you to do."])
        if c.kind == "withdraw" and c.seen:  # saw it, never marked it done: cancel the task, short notice
            return Task(f"{c.team}: decision withdrawn, stop work",
                        ["Stop: the decision was reversed and this task is cancelled.", "If you already changed anything for it, put it back and tell your manager."])
        if c.kind == "withdraw":  # not started: nothing to undo
            return Task(f"{c.team}: decision withdrawn, stand down",
                        ["Stand down: the earlier instruction no longer applies, you do not need to do anything for it."])
        if c.kind == "review":  # already acknowledged or done: ask them to undo
            if entry:
                return Task(f"UNDO: {entry[0]}", [s.format(d=d) for s in entry[2]] + ["Tell your manager when it is restored."])
            return Task(f"UNDO: {c.team} changes for {c.deliverable}",
                        [f"Undo what you changed for {c.work} and restore its previous state.", LENS.get(c.team, "Restore anything that depended on it."),
                         "Tell your manager when it is restored."])
        if entry:
            return Task(entry[0], [s.format(d=d) for s in entry[1]] + ["Mark this done when finished."])
        verb = VERB.get(c.decision_type or "", "Review")
        return Task(f"{c.team}: {verb.lower()} {c.deliverable}",
                    [f"{verb} {c.work}" + (f" ({d})" if c.detail else "") + ".", LENS.get(c.team, "Check what depends on this."), "Mark this done when finished."])


class LLMTranslator:
    """Rewrites a task in friendlier words. Never sees redacted context; falls back to the template on anything odd."""

    def __init__(self, llm, base: TemplateTranslator | None = None):
        self.llm, self.base = llm, base or TemplateTranslator()
        self.name = f"{llm.name} rewrites wording; built-in playbook is the fallback"

    def task(self, c: TaskContext) -> Task:
        t = self.base.task(c)
        if c.redacted:
            return t  # nothing to rewrite, and nothing the model should see
        try:
            out = self.llm.complete(
                f"Rewrite this task for a {c.team} {c.role} in at most 3 short plain sentences. Keep every number, date and ID exactly. "
                f"Add no new facts.\nTask: {t.headline}. " + " ".join(t.steps), max_tokens=200).strip()
            must_keep = set(re.findall(r"\d+(?:\.\d+)?", " ".join(t.steps)))  # numbers in the task must survive the rewrite
            if not (20 <= len(out) <= 600) or not all(n in out for n in must_keep):
                return t
            return Task(t.headline, [out])
        except Exception:
            return t


def context_for(ds, decision, recipient_id: str, items, kind: str, redacted: bool, tier: str = "need_to_act", seen: bool = False) -> TaskContext:
    emp = ds.employees[recipient_id]
    wi = [ds.work_items[r.work_id] for r in items]
    work = ", ".join(f"{w.work_id} {w.deliverable} (due {w.due_date or 'n/a'})" for w in wi)
    text = None if redacted else (decision.decision_text or "")
    return TaskContext(emp.team, emp.role, kind, work, wi[0].deliverable if len(wi) == 1 else " and ".join(w.deliverable for w in wi),
                       None if redacted else decision.decision_type, detect_topic(text) if text else None, extract_detail(text) if text else None, redacted, tier, seen)
