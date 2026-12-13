"""PRD / SRS section-presence checks (PRD-S01.., SRS-S01..). Deterministic, heading-based.

A missing HEADING does not prove missing CONTENT, so every absence is flagged review_required and
the explanation says the content may sit under a different heading. Which sections are required is a
profile decision (the instructor's template wins); optional sections only produce warnings.
"""
from __future__ import annotations

import re

from ..models import Document, Finding

# section key -> (display name, synonyms matched as whole-word phrases in a heading)
PRD_SECTIONS = {
    "overview": ("Product Overview", ["overview", "introduction", "product summary", "executive summary"]),
    "problem": ("Problem Statement", ["problem statement", "problem", "pain point", "opportunity"]),
    "vision": ("Product Vision", ["vision", "product vision"]),
    "objectives": ("Business Objectives", ["business objective", "objectives", "business goal"]),
    "goals_metrics": ("Goals and Success Metrics", ["goals", "success metric", "metrics", "kpi", "success criteria"]),
    "users": ("Target Users", ["target user", "users", "personas", "target audience", "user profile"]),
    "needs": ("User Needs", ["user need", "needs", "user stories", "user problems"]),
    "stakeholders": ("Stakeholders", ["stakeholder"]),
    "scope": ("Product Scope", ["scope"]),
    "in_scope": ("In-Scope Features", ["in scope", "in-scope", "features", "feature list", "included"]),
    "out_scope": ("Out-of-Scope Features", ["out of scope", "out-of-scope", "non-goals", "not included", "exclusions"]),
    "functional": ("Functional Requirements", ["functional requirement", "features", "user stories", "requirements"]),
    "nonfunctional": ("Non-Functional Requirements", ["non-functional", "nonfunctional", "non functional", "quality attribute", "nfr"]),
    "business_rules": ("Business Rules", ["business rule"]),
    "constraints": ("Constraints and Assumptions", ["constraint", "assumption"]),
    "dependencies": ("Dependencies", ["dependenc"]),
    "risks": ("Risks", ["risk"]),
    "acceptance": ("Acceptance Criteria", ["acceptance criteria", "acceptance"]),
    "release": ("Release / Delivery Considerations", ["release", "delivery", "milestone", "timeline", "roadmap", "rollout"]),
}
SRS_SECTIONS = {
    "introduction": ("Introduction", ["introduction"]),
    "purpose": ("Purpose", ["purpose"]),
    "scope": ("Scope", ["scope"]),
    "definitions": ("Definitions and Acronyms", ["definition", "acronym", "glossary", "abbreviation"]),
    "references": ("References", ["reference"]),
    "overall": ("Overall Description", ["overall description", "general description"]),
    "perspective": ("Product Perspective", ["product perspective", "perspective"]),
    "functions": ("Product Functions", ["product function", "functions summary"]),
    "user_classes": ("User Classes", ["user class", "user characteristics", "users and characteristics"]),
    "environment": ("Operating Environment", ["operating environment", "environment"]),
    "design_constraints": ("Design and Implementation Constraints", ["design constraint", "implementation constraint", "constraints"]),
    "assumptions": ("Assumptions and Dependencies", ["assumption", "dependenc"]),
    "interfaces": ("External Interface Requirements", ["external interface", "interface"]),
    "functional": ("Functional Requirements", ["functional requirement", "system features", "specific requirements"]),
    "nonfunctional": ("Non-Functional Requirements", ["non-functional", "nonfunctional", "non functional", "quality attribute"]),
    "data": ("Data Requirements", ["data requirement", "data model", "logical database"]),
    "business_rules": ("Business Rules", ["business rule"]),
    "system_constraints": ("System Constraints", ["system constraint", "constraints"]),
    "acceptance": ("Acceptance Criteria", ["acceptance"]),
    "appendices": ("Appendices", ["appendix", "appendices"]),
}
# Default profile = the brief's lists. Everything else is "optional" (warning). An instructor profile
# replaces these sets; nothing else in the code changes.
DEFAULT_REQUIRED = {
    "prd": {"overview", "problem", "objectives", "goals_metrics", "users", "scope", "functional",
            "nonfunctional", "constraints", "risks", "acceptance"},
    "srs": {"introduction", "purpose", "scope", "definitions", "overall", "functional", "nonfunctional",
            "interfaces"},
}
_NUMBERED_HEADING = re.compile(r"^\s*(\d+(?:\.\d+)*\.?|[A-Z]\.|[IVX]+\.)\s+\S")


def headings(doc: Document) -> list[tuple[int, str]]:
    """Return [(block_index, heading_text)]. DOCX uses real heading styles; PDF/TXT use a shape heuristic."""
    found = []
    for i, b in enumerate(doc.blocks):
        text = b.text.strip()
        if b.kind == "heading":
            found.append((i, text))
        elif doc.file_type != "docx" and len(text) <= 80 and not text.endswith((".", ",", ";")) \
                and (_NUMBERED_HEADING.match(text) or (text.istitle() and len(text.split()) <= 6)):
            found.append((i, text))
    return found


def _matches(heading: str, synonyms: list[str]) -> bool:
    h = re.sub(r"[^a-z0-9\- ]+", " ", heading.lower())
    return any(re.search(r"(?<![a-z])" + re.escape(s), h) for s in synonyms)


def check_structure(doc: Document, kind: str, required: set[str] | None = None,
                    profile_name: str = "default") -> list[Finding]:
    """kind is 'prd' or 'srs'. Returns one finding per section (pass / fail / warning)."""
    sections = PRD_SECTIONS if kind == "prd" else SRS_SECTIONS
    required = DEFAULT_REQUIRED[kind] if required is None else required
    hs = headings(doc)
    out: list[Finding] = []
    prefix = "PRD-S" if kind == "prd" else "SRS-S"
    for n, (key, (display, synonyms)) in enumerate(sections.items(), start=1):
        rule_id = f"{prefix}{n:02d}"
        hit = next(((i, t) for i, t in hs if _matches(t, synonyms)), None)
        if hit:
            idx, text = hit
            next_heading = min((i for i, _ in hs if i > idx), default=len(doc.blocks))
            body_chars = sum(len(b.text) for b in doc.blocks[idx + 1: next_heading])
            if body_chars < 20:
                out.append(_f(rule_id, "warning", "medium", display, text,
                              f'The "{text}" heading exists but has almost no content under it.',
                              f"Add content for {display}.", review=False))
            else:
                out.append(_f(rule_id, "pass", "low", display, text,
                              f'Section "{display}" found under the heading "{text}".'))
            continue
        is_req = key in required
        out.append(_f(rule_id, "fail" if is_req else "warning", "high" if is_req else "low", display, "(no matching heading)",
                      f'No heading matching "{display}" was found ({profile_name} profile: '
                      f'{"required" if is_req else "optional"}). The content may exist under a different heading, '
                      "so please confirm.", f"Add a {display} section or rename the existing heading.", review=True))
    return out


def _f(rule, status, sev, element, evidence, explanation, recommendation="", review=False) -> Finding:
    return Finding(category="structure", severity=sev, explanation=explanation, evidence_quote=evidence,
                   recommendation=recommendation, detected_by="rule", rule_id=rule, checker="structure",
                   method="rule", status=status, element=element, review_required=review)
