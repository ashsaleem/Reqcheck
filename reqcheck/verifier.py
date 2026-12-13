"""Compare the analysis of the ORIGINAL document with the analysis of the IMPROVED one.

A finding from the first run counts as "resolved" if no similar finding
(same category, similar subject text) shows up in the second run.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from difflib import SequenceMatcher

from .models import AnalysisResult, Finding
from .rules import find_placeholders, find_vague_terms_in_context
from .validator import normalize_text


def _subject(finding: Finding, result: AnalysisResult) -> str:
    """The text a finding is 'about', used to match findings between two runs."""
    if finding.requirement_id:
        req = result.get_requirement(finding.requirement_id)
        if req:
            return req.text
    return finding.reference or finding.evidence_quote or finding.explanation


def _applied_change(finding: Finding, before: AnalysisResult, apply_log: list[dict]):
    """The accepted+applied Change tied to this finding, or None. Used for ATTRIBUTION only."""
    change = next((c for c in before.changes if c.id == finding.change_id), None) if finding.change_id else None
    if change is None or change.status != "accepted":
        return None
    if not any(e.get("change_id") == change.id and e.get("status") == "applied" for e in apply_log):
        return None
    return change


def _corrected_subject(finding: Finding, before: AnalysisResult, change) -> str:
    """The text the finding is about AFTER the applied change (what the revised document now says)."""
    subject = _subject(finding, before)
    if change is None:
        return subject
    if change.action == "remove":
        return ""
    if change.action == "rewrite" and change.original_text:
        replaced = subject.replace(change.original_text, change.new_text)
        return replaced if replaced != subject else change.new_text
    return subject


def _still_violates(finding: Finding, corrected_text: str) -> bool:
    """Deterministic re-check of the corrected text for rule-detectable categories.

    This is what makes "resolved" mean "the corrected content satisfies the rule" (audit D1):
    an applied change is never accepted as proof by itself.
    """
    if not corrected_text:
        return False
    if finding.category == "ambiguous" and finding.detected_by == "rule" and find_vague_terms_in_context(corrected_text):
        return True
    if finding.category == "incomplete" and find_placeholders(corrected_text):
        return True
    return False


def compare_results(before: AnalysisResult, after: AnalysisResult,
                   apply_log: list[dict] | None = None) -> dict:
    """Independent comparison. A finding is resolved only if the re-analysis of the revised
    document no longer reports it AND deterministic rules pass on the corrected text."""
    unmatched = list(after.findings)
    resolved, remaining = [], []
    apply_log = apply_log or []
    resolved_by: dict[str, str] = {}

    for f in before.findings:
        change = _applied_change(f, before, apply_log)
        corrected = _corrected_subject(f, before, change)

        if change is not None and change.action == "remove":
            resolved.append(f)                       # the text no longer exists in the document
            resolved_by[f.id] = change.id
            continue

        subject = normalize_text(corrected)
        match = None
        for g in unmatched:
            if g.category == f.category and SequenceMatcher(
                    None, subject, normalize_text(_subject(g, after))).ratio() >= 0.65:
                match = g
                break
        if match is None and _still_violates(f, corrected):
            remaining.append(f)                      # re-analysis missed it but the rule still fails
        elif match is None:
            resolved.append(f)
            if change is not None:
                resolved_by[f.id] = change.id
        else:
            unmatched.remove(match)
            remaining.append(f)

    def pack(findings: list[Finding], result: AnalysisResult) -> list[dict]:
        rows = []
        for f in findings:
            row = asdict(f)
            row["subject"] = _subject(f, result)
            rows.append(row)
        return rows

    categories = sorted({f.category for f in before.findings} | {f.category for f in after.findings})
    return {
        "verified_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "before_total": len(before.findings),
        "after_total": len(after.findings),
        "resolved": pack(resolved, before),
        "resolved_by": resolved_by,
        "remaining": pack(remaining, before),
        "new": pack(unmatched, after),
        "scores_before": dict(before.scores),
        "scores_after": dict(after.scores),
        "by_category": {
            c: {"before": sum(1 for f in before.findings if f.category == c),
                "after": sum(1 for f in after.findings if f.category == c)}
            for c in categories
        },
    }
