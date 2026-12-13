"""Evidence-grounded PRD validation and verification assessment."""
from __future__ import annotations

from typing import Any

from . import config, prompts
from .models import Document
from .validator import normalize_text

SCORE_DIMENSIONS = (
    "problem_clarity",
    "market_fit_evidence",
    "business_value",
    "customer_alignment",
    "structural_completeness",
    "requirement_clarity",
    "acceptance_criteria",
    "metric_measurability",
    "internal_consistency",
    "scope_control",
)

SCORE_LABELS = {
    "problem_clarity": "Problem clarity",
    "market_fit_evidence": "Product-market fit evidence",
    "business_value": "Business value",
    "customer_alignment": "Customer alignment",
    "structural_completeness": "Structural completeness",
    "requirement_clarity": "Requirement clarity",
    "acceptance_criteria": "Acceptance criteria",
    "metric_measurability": "Metric measurability",
    "internal_consistency": "Internal consistency",
    "scope_control": "Scope control",
}

PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2}
VERDICTS = {
    "ready": "Ready for Engineering Handoff",
    "refine": "Needs Product Refinement",
    "rescope": "Major Gaps / Re-scope Required",
}


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _contains_exact_quote(quote: str, text: str) -> bool:
    normalized_quote = normalize_text(quote)
    return bool(normalized_quote) and normalized_quote in normalize_text(text)


def _as_records(value: Any, label: str, warnings: list[str]) -> list[dict]:
    if not isinstance(value, list):
        warnings.append(f"The assessment response did not contain a valid {label} list.")
        return []
    records = []
    for item in value:
        if isinstance(item, dict):
            records.append(item)
        else:
            warnings.append(f"A malformed item in the {label} list was skipped.")
    return records


def _score_value(value: Any, dimension: str, warnings: list[str]) -> int:
    if isinstance(value, bool) or (isinstance(value, float) and not value.is_integer()):
        warnings.append(f"An out-of-range score was returned for {SCORE_LABELS[dimension]}; scored conservatively as 1.")
        return 1
    try:
        score = int(value)
    except (TypeError, ValueError):
        warnings.append(f"No valid score was returned for {SCORE_LABELS[dimension]}; scored conservatively as 1.")
        return 1
    if score < 1 or score > 5:
        warnings.append(f"An out-of-range score was returned for {SCORE_LABELS[dimension]}; scored conservatively as 1.")
        return 1
    return score


def _read_scores(raw: Any, warnings: list[str]) -> dict[str, int]:
    if not isinstance(raw, dict):
        warnings.append("The assessment response did not contain section scores.")
        raw = {}
    return {dimension: _score_value(raw.get(dimension), dimension, warnings)
            for dimension in SCORE_DIMENSIONS}


def _read_features(raw: Any, prd: Document, warnings: list[str]) -> list[dict]:
    features = []
    for item in _as_records(raw, "feature traceability", warnings):
        feature_quote = _text(item.get("feature_quote"))
        if not feature_quote or not _contains_exact_quote(feature_quote, prd.full_text):
            warnings.append("A feature mapping without a source-verified feature quote was omitted.")
            continue

        verified_quotes = {}
        for field in ("user_pain_quote", "business_objective_quote"):
            quote = _text(item.get(field))
            if quote and not _contains_exact_quote(quote, prd.full_text):
                warnings.append(f"An unverified {field.replace('_', ' ')} was removed from a feature mapping.")
                quote = ""
            verified_quotes[field] = quote

        value = _text(item.get("value")).lower()
        if value not in {"high", "medium", "low", "unproven"}:
            warnings.append("An invalid feature-value label was replaced with 'unproven'.")
            value = "unproven"
        features.append({
            "feature_quote": feature_quote,
            **verified_quotes,
            "value": value,
            "assessment": _text(item.get("assessment")) or
                          "The PRD does not explain this feature's connection to user or business value.",
        })
    return features


def _read_findings(raw: Any, prd: Document, warnings: list[str]) -> list[dict]:
    valid_block_ids = {block.id for block in prd.blocks}
    findings = []
    for item in _as_records(raw, "findings", warnings):
        title = _text(item.get("title"))
        if not title:
            warnings.append("A finding without a title was skipped.")
            continue

        priority = _text(item.get("priority")).upper()
        if priority not in PRIORITY_ORDER:
            warnings.append(f"Finding '{title}' had an invalid priority and was set to P1.")
            priority = "P1"

        refs = item.get("source_refs")
        if not isinstance(refs, list):
            refs = []
            if item.get("source_refs") not in (None, ""):
                warnings.append(f"Invalid source references were removed from finding '{title}'.")
        valid_refs = [str(ref).strip() for ref in refs if str(ref).strip() in valid_block_ids]
        if len(valid_refs) != len(refs):
            warnings.append(f"Unknown source references were removed from finding '{title}'.")

        evidence_quote = _text(item.get("evidence_quote"))
        evidence_verified = False
        explanation = _text(item.get("explanation"))
        if evidence_quote:
            matching_blocks = [
                block.id for block in prd.blocks
                if _contains_exact_quote(evidence_quote, block.text)
            ]
            if not matching_blocks:
                evidence_quote = ""
                valid_refs = []
                explanation = (explanation + " The model's quote did not match the PRD and was removed.").strip()
                warnings.append(f"Unverified evidence was removed from finding '{title}'.")
            else:
                evidence_verified = True
                mismatched_refs = [ref for ref in valid_refs if ref not in matching_blocks]
                if mismatched_refs:
                    warnings.append(f"Source references that did not contain the quote were removed from finding '{title}'.")
                valid_refs = [ref for ref in valid_refs if ref in matching_blocks] or matching_blocks

        findings.append({
            "priority": priority,
            "category": _text(item.get("category")) or "other",
            "title": title,
            "section": _text(item.get("section")) or "PRD section not specified",
            "source_refs": valid_refs,
            "evidence_quote": evidence_quote,
            "evidence_verified": evidence_verified,
            "explanation": explanation,
            "recommendation": _text(item.get("recommendation")) or "Review and clarify this item with its owner.",
            "rewrite": _text(item.get("rewrite")),
        })
    return sorted(findings, key=lambda finding: (PRIORITY_ORDER[finding["priority"]], finding["title"].lower()))


def _verdict(scores: dict[str, int], findings: list[dict]) -> str:
    average = sum(scores.values()) / len(SCORE_DIMENSIONS)
    critical = min(scores["problem_clarity"], scores["customer_alignment"],
                   scores["structural_completeness"], scores["scope_control"])
    if any(finding["priority"] == "P0" for finding in findings) or critical <= 1 or average < 2:
        return VERDICTS["rescope"]
    if average >= 4 and critical >= 3:
        return VERDICTS["ready"]
    return VERDICTS["refine"]


class PRDAssessmentAgent:
    """Assess PRD evidence and verify quotes/references against the source."""

    def __init__(self, llm):
        self.llm = llm

    def run(self, prd: Document) -> dict:
        text = prd.numbered_text()
        if len(text) > config.MAX_PRD_CHARS:
            text = text[:config.MAX_PRD_CHARS]
        raw = self.llm.generate_json(prompts.SYSTEM, prompts.prd_assessment_prompt(text))
        if not isinstance(raw, dict):
            raise ValueError("The PRD assessment model returned an invalid response.")

        warnings: list[str] = []
        scores = _read_scores(raw.get("section_scores"), warnings)
        findings = _read_findings(raw.get("findings"), prd, warnings)
        features = _read_features(raw.get("features"), prd, warnings)
        score = round(sum(scores.values()) / len(SCORE_DIMENSIONS), 2)
        return {
            "summary": _text(raw.get("summary")) or
                       "The PRD was assessed using the evidence present in the document.",
            "verdict": _verdict(scores, findings),
            "score": score,
            "section_scores": scores,
            "findings": findings,
            "features": features,
            "warnings": warnings,
        }
