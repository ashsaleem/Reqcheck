"""AI semantic review for use cases (method = ai, always review_required).

The AI answers only questions a program cannot: is each use case a real user goal, are include/extend semantically
justified, is an 'actor' really external, does a spec's flow achieve its goal. Every claim must name an element that
exists in the supplied model/spec; anything else is dropped (anti-hallucination), and nothing here is a pass/fail
proof -- results are Warnings / Needs Review for a human.
"""
from __future__ import annotations

import json

from ..models import Finding
from ..usecase_model import UseCaseModel
from .uc_spec import UseCaseSpec

SYSTEM = """You are a careful UML/requirements reviewer. Use ONLY the JSON provided. Never invent elements.
Report only real, specific concerns. Each item must quote an element name exactly as given. Reply with JSON only."""

DIAGRAM_PROMPT = """TASK: REVIEW_USE_CASE_MODEL
MODEL (JSON):
<<MODEL>>

Return {"concerns": [{"rule": "UCD-U05|UCD-A02|UCD-R04|UCD-R09", "element": "exact element name",
 "explanation": "...", "recommendation": "...", "severity": "high|medium|low"}]}
Rules: UCD-U05 = use case is not a meaningful user goal / out of system scope; UCD-A02 = an actor is really an internal
component or a use case; UCD-R04 = an include looks optional or an extend looks mandatory (judge from the names);
UCD-R09 = a connection looks meaningless. If nothing is wrong return {"concerns": []}. Do not comment on naming style."""

SPEC_PROMPT = """TASK: REVIEW_USE_CASE_SPEC
SPEC (JSON):
<<SPEC>>

Return {"concerns": [{"rule": "UCS-M03|UCS-C01|UCS-A03|UCS-P02", "element": "exact step/field label",
 "explanation": "...", "recommendation": "...", "severity": "high|medium|low"}]}
Rules: UCS-M03 = main flow does not achieve the stated goal or has missing decisions; UCS-C01 = name and behaviour disagree;
UCS-A03 = an alternative flow contradicts the main flow; UCS-P02 = postconditions inconsistent with the flows.
If nothing is wrong return {"concerns": []}."""


def _to_findings(data, known: set[str], checker: str, label: str) -> list[Finding]:
    out: list[Finding] = []
    items = data.get("concerns") if isinstance(data, dict) else None
    for c in items if isinstance(items, list) else []:
        if not isinstance(c, dict):
            continue
        element = str(c.get("element", "")).strip()
        if not any(element.lower() == k.lower() or element.lower() in k.lower() for k in known if element):
            continue                                            # refers to something that is not there -> dropped
        sev = str(c.get("severity", "medium")).lower()
        out.append(Finding(category=checker, severity=sev if sev in ("high", "medium", "low") else "medium",
                           explanation=str(c.get("explanation", "")).strip(), evidence_quote=element,
                           recommendation=str(c.get("recommendation", "")).strip(), detected_by="ai",
                           rule_id=str(c.get("rule", "")).strip(), checker=checker, method="ai", status="needs_review",
                           element=f"{label}{element}", review_required=True))
    return [f for f in out if f.explanation]


def review_model(llm, model: UseCaseModel) -> list[Finding]:
    payload = {"system": model.system_name, "actors": [{"name": a.name, "kind": a.kind} for a in model.actors],
               "use_cases": [u.name for u in model.use_cases],
               "relationships": [{"type": r.type, "from": getattr(model.element(r.source), "name", r.source),
                                  "to": getattr(model.element(r.target), "name", r.target)} for r in model.relationships]}
    data = llm.generate_json(SYSTEM, DIAGRAM_PROMPT.replace("<<MODEL>>", json.dumps(payload, indent=1)))
    known = {a.name for a in model.actors} | {u.name for u in model.use_cases}
    return _to_findings(data, known, "uc_diagram", "")


def review_spec(llm, spec: UseCaseSpec) -> list[Finding]:
    payload = {"id": spec.id, "name": spec.name, "primary_actor": spec.primary_actor, "preconditions": spec.preconditions,
               "main_flow": [f"{s.num}. {s.text}" for s in spec.main_flow],
               "alternative_flows": [f"{s.num}. {s.text}" for s in spec.alt_flows],
               "exception_flows": [f"{s.num}. {s.text}" for s in spec.exception_flows], "postconditions": spec.postconditions}
    data = llm.generate_json(SYSTEM, SPEC_PROMPT.replace("<<SPEC>>", json.dumps(payload, indent=1)))
    known = {spec.name, "Main flow", "Postconditions", "Preconditions"} | {f"{s.num}" for s in spec.main_flow + spec.alt_flows + spec.exception_flows} \
        | {f"Step {s.num}" for s in spec.main_flow} | {s.text for s in spec.main_flow + spec.alt_flows + spec.exception_flows}
    return _to_findings(data, known, "uc_spec", f"{spec.label} / ")
