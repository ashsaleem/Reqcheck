"""Requirement-ID validation (rules ID-01 ... ID-06). 100 % deterministic, no AI.

Original IDs are never rewritten. IDs that the application invents are labelled
GEN-<n> and id_origin="generated" so they can never be confused with source IDs.
"""
from __future__ import annotations

import re
from collections import Counter

from ..models import Finding, Requirement

# FR-1: ...   NFR_02 - ...   REQ 3.1)   SR-4.2.   (prefix letters, optional separator, number)
_ID_AT_START = re.compile(r"^\s*\[?([A-Za-z]{2,6})([-_ ]?)(\d+(?:\.\d+)*)\]?\s*[:.)\-–]?\s+(?=\S)")
# references inside a sentence: "see FR-12", "depends on NFR_3"
_ID_ANYWHERE = re.compile(r"\b([A-Za-z]{2,6})([-_]?)(\d+(?:\.\d+)*)\b")
_STOP_PREFIXES = {"page", "section", "figure", "table", "step", "version", "iso", "iec", "ieee",
                  "http", "https", "utf", "sha", "md", "rfc", "year", "day", "week", "ver"}


def split_source_id(text: str) -> tuple[str, str]:
    """Return (source_id, text_without_id). source_id is '' when the text starts with no ID."""
    match = _ID_AT_START.match(text)
    if not match or match.group(1).lower() in _STOP_PREFIXES:
        return "", text
    source_id = f"{match.group(1)}{match.group(2)}{match.group(3)}".strip()
    return source_id, text[match.end():].strip()


def assign_ids(reqs: list[Requirement]) -> None:
    """Fill source_id / id_origin on extracted requirements (preserving the original ID)."""
    gen = 0
    for req in reqs:
        source_id, _ = split_source_id(req.text)
        if source_id:
            req.source_id, req.id_origin = source_id, "source"
        else:
            gen += 1
            req.source_id, req.id_origin = f"GEN-{gen}", "generated"


def _canon(source_id: str) -> str:
    m = re.match(r"([A-Za-z]+)[-_ ]?(\d+(?:\.\d+)*)$", source_id)
    return f"{m.group(1).upper()}-{m.group(2)}" if m else source_id.upper()


def _finding(rule_id: str, status: str, severity: str, req: Requirement | None, element: str,
             explanation: str, recommendation: str, evidence: str = "") -> Finding:
    return Finding(
        category="id_issue", severity=severity, explanation=explanation,
        evidence_quote=evidence or (req.text if req else ""), requirement_id=req.id if req else "",
        block_id=req.block_id if req else "", page=req.page if req else None,
        recommendation=recommendation, detected_by="rule", rule_id=rule_id,
        checker="requirement_ids", method="rule", status=status, element=element,
        review_required=(status == "needs_review"),
    )


def check_ids(reqs: list[Requirement], known_extra_ids: set[str] | None = None) -> list[Finding]:
    """Run ID-01..ID-05 on requirements whose source_id has been assigned."""
    findings: list[Finding] = []
    sourced = [r for r in reqs if r.id_origin == "source"]

    # ID-01 duplicate IDs (case/separator-insensitive)
    counts = Counter(_canon(r.source_id) for r in sourced)
    for req in sourced:
        if counts[_canon(req.source_id)] > 1:
            findings.append(_finding(
                "ID-01", "fail", "high", req, req.source_id,
                f"ID {req.source_id} is used by {counts[_canon(req.source_id)]} requirements.",
                "Give every requirement a unique ID."))

    # ID-02 missing IDs (only meaningful when the document uses IDs at all)
    if sourced:
        for req in reqs:
            if req.id_origin == "generated":
                findings.append(_finding(
                    "ID-02", "fail", "medium", req, req.source_id,
                    f"This requirement has no ID in the document (ReqCheck labelled it {req.source_id}; "
                    "that label is NOT part of your document).",
                    "Assign an ID that follows the document's existing ID scheme."))

    # ID-03 inconsistent format: mixed separators, mixed prefix case, or mixed zero-padding per prefix
    seps: dict[str, set[str]] = {}
    cases: dict[str, set[str]] = {}
    pads: dict[str, set[bool]] = {}
    for req in sourced:
        m = re.match(r"([A-Za-z]+)([-_ ]?)(\d+(?:\.\d+)*)$", req.source_id)
        if not m:
            continue
        key = m.group(1).upper()
        seps.setdefault(key, set()).add(m.group(2))
        cases.setdefault(key, set()).add(m.group(1))
        pads.setdefault(key, set()).add(len(m.group(3).split(".")[0]) > 1 and m.group(3).startswith("0"))
    for req in sourced:
        m = re.match(r"([A-Za-z]+)([-_ ]?)(\d+(?:\.\d+)*)$", req.source_id)
        if not m:
            continue
        key = m.group(1).upper()
        why = []
        if len(seps[key]) > 1:
            why.append("mixed separators (" + ", ".join(repr(s) or "none" for s in sorted(seps[key])) + ")")
        if len(cases[key]) > 1:
            why.append("mixed upper/lower case in the prefix")
        if len(pads[key]) > 1:
            why.append("mixed zero-padding of numbers")
        if why:
            findings.append(_finding("ID-03", "fail", "low", req, req.source_id,
                                     f"ID format is inconsistent for prefix {key}: " + "; ".join(why) + ".",
                                     "Use one ID format per requirement type."))

    # ID-04 numbering gaps (warning: gaps can be legitimate after deletions)
    by_prefix: dict[str, list[tuple[int, Requirement]]] = {}
    for req in sourced:
        m = re.match(r"([A-Za-z]+)[-_ ]?(\d+)$", req.source_id)      # flat numbers only
        if m:
            by_prefix.setdefault(m.group(1).upper(), []).append((int(m.group(2)), req))
    for prefix, items in by_prefix.items():
        numbers = sorted({n for n, _ in items})
        missing = [n for n in range(numbers[0], numbers[-1] + 1) if n not in set(numbers)]
        if missing:
            anchor = items[-1][1]
            findings.append(_finding(
                "ID-04", "warning", "low", anchor, prefix,
                f"Numbering gap for {prefix}: missing " + ", ".join(f"{prefix}-{n}" for n in missing[:10])
                + ("..." if len(missing) > 10 else "") + ".",
                "Confirm the gap is intentional (e.g. a deleted requirement) or fill it.",
                evidence=f"{prefix}: " + ", ".join(str(n) for n in numbers)))
        order = [n for n, _ in items]
        if order != sorted(order) and not any(f.rule_id == "ID-04" and f.element == prefix + "-order" for f in findings):
            findings.append(_finding(
                "ID-04", "warning", "low", items[0][1], prefix + "-order",
                f"{prefix} requirements are not numbered in ascending order of appearance.",
                "Renumber or reorder so IDs ascend through the document."))

    # ID-05 references to IDs that do not exist
    known = {_canon(r.source_id) for r in sourced} | {_canon(x) for x in (known_extra_ids or set())}
    prefixes = {_canon(r.source_id).split("-")[0] for r in sourced}
    for req in reqs:
        _, body = split_source_id(req.text)
        for m in _ID_ANYWHERE.finditer(body):
            if m.group(1).lower() in _STOP_PREFIXES or m.group(1).upper() not in prefixes:
                continue                     # only look at tokens that use one of the document's own prefixes
            ref = _canon(f"{m.group(1)}{m.group(2)}{m.group(3)}")
            if ref not in known:
                findings.append(_finding(
                    "ID-05", "fail", "high", req, ref,
                    f"The requirement refers to {ref}, which does not exist in the document.",
                    "Correct the reference or add the missing requirement.", evidence=m.group(0)))
    return findings
