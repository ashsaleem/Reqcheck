"""Non-functional requirement measurability checks (NFR-01 .. NFR-05). Deterministic slot detection.

ReqCheck NEVER proposes a threshold. If a target is missing, the finding is a clarification question
for the stakeholders. The attribute keyword lists below are HINTS for which slots to look for; they do
not classify a requirement as functional or non-functional (that is CLS-01, a semantic/AI+human task).
"""
from __future__ import annotations

import re

from ..models import Finding, Requirement

ATTRIBUTES = {
    "performance": r"respon\w*|latency|throughput|load|fast|speed|within \d|per second|concurrent|performance",
    "security": r"secur\w*|encrypt\w*|authenticat\w*|authoriz\w*|password|confidential\w*|protect\w*|privacy",
    "reliability": r"reliab\w*|failure|fault|mtbf|error rate|crash\w*|recover\w*",
    "availability": r"availab\w*|uptime|downtime|24/7|outage",
    "usability": r"usab\w*|user-friendly|user friendly|easy to (?:use|learn)|learnab\w*|accessib\w*|intuitive",
    "maintainability": r"maintainab\w*|modular\w*|documentation|testab\w*",
    "portability": r"portab\w*|platform|browser|operating system",
    "scalability": r"scalab\w*|grow\w*|capacity",
    "compatibility": r"compatib\w*|interoperab\w*",
}
_NUMBER_UNIT = re.compile(
    r"\d+(?:[.,]\d+)?\s*(?:%|percent|ms|milliseconds?|seconds?|secs?|s\b|minutes?|hours?|days?|users?|requests?|"
    r"transactions?|tps|rps|mb|gb|kb|characters?|attempts?|clicks?|errors?|failures?|nines)", re.I)
_ANY_NUMBER = re.compile(r"\d")
_CONDITION = re.compile(r"\b(under|when|during|while|at peak|with up to|for up to|for at least|for \d|per|on the|in the|"
                        r"given|if|workload|load of|concurrent|using)\b", re.I)
_VERIFY = re.compile(r"\b(measured|verified|tested|test|inspection|demonstrat\w*|analysis|audit\w*|benchmark\w*|"
                     r"monitor\w*|logged|reported by|as measured)\b", re.I)


def detect_attributes(text: str) -> list[str]:
    return [a for a, pat in ATTRIBUTES.items() if re.search(pat, text, re.I)]


def _f(rule, status, sev, req: Requirement, explanation, recommendation, review=True) -> Finding:
    return Finding(category="nfr_measurability", severity=sev, explanation=explanation, evidence_quote=req.text,
                   requirement_id=req.id, block_id=req.block_id, page=req.page, recommendation=recommendation,
                   detected_by="rule", rule_id=rule, checker="nfr", method="rule", status=status,
                   element=req.source_id or req.id, review_required=review)


def check_nfr(req: Requirement) -> list[Finding]:
    """Check one requirement that has been classified as NFR. Returns findings (pass entries included)."""
    text, out = req.text, []
    attrs = detect_attributes(text)
    if not attrs:
        out.append(_f("NFR-01", "needs_review", "medium", req,
                      "No quality attribute (performance, security, availability, ...) could be identified from the wording.",
                      "State which quality attribute this requirement constrains, or reconsider whether it is an NFR."))
    else:
        out.append(_f("NFR-01", "pass", "low", req, f"Quality attribute wording found: {', '.join(attrs)}. (Keyword hint only.)",
                      "", review=False))

    has_target = bool(_NUMBER_UNIT.search(text)) or (bool(_ANY_NUMBER.search(text)) and "usability" not in attrs)
    if has_target:
        out.append(_f("NFR-02", "pass", "low", req, "A measurable figure is present.", "", review=False))
        out.append(_f("NFR-03", "pass", "low", req, "A threshold/target value is present.", "", review=False))
    else:
        out.append(_f("NFR-02", "fail", "high", req,
                      "No measurable condition: the requirement contains no number or unit that could be verified.",
                      "Ask stakeholders to supply the measurable target. ReqCheck will not invent one.", review=True))
        out.append(_f("NFR-03", "fail", "high", req,
                      "No expected threshold or target is stated.",
                      "Clarification needed: what value is acceptable? (Example format only: 'within [TBD: seconds] seconds'.)"))
    if _CONDITION.search(text):
        out.append(_f("NFR-04", "pass", "low", req, "Operating-condition wording found.", "", review=False))
    else:
        out.append(_f("NFR-04", "warning", "medium", req,
                      "No operating conditions (workload, environment, data volume) are specified.",
                      "State the conditions under which the target applies."))
    if _VERIFY.search(text):
        out.append(_f("NFR-05", "pass", "low", req, "Verification-method wording found.", "", review=False))
    else:
        out.append(_f("NFR-05", "warning", "low", req,
                      "No verification method is stated (test, measurement, inspection, analysis).",
                      "Optional but recommended: name how compliance will be verified."))
    return out


def problems_only(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.status != "pass"]
