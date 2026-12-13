"""Data shapes shared by every module.

Think of each class as a "form" with named fields:
  Block        - one paragraph/table-cell/PDF text block of the uploaded file
  Document     - a whole parsed file (a list of Blocks)
  Requirement  - one requirement found in an SRS
  Finding      - one problem detected (the "issue", with evidence)
  Change       - one proposed edit the user can accept or reject (the "suggestion")
  RuleCheck    - result of checking one reference rule against a PRD
  AnalysisResult - everything produced by one analysis run
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime


def _build(cls, data: dict):
    """Create a dataclass from a dict, ignoring unknown keys (safe for old saved data)."""
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


@dataclass
class Block:
    id: str                      # "B1", "B2", ...
    text: str
    page: int | None = None      # PDF page number (None for DOCX)
    locator: str = ""            # where it lives inside the DOCX, used to edit it later
    kind: str = "paragraph"      # paragraph | heading | table


@dataclass
class Document:
    filename: str
    file_type: str               # pdf | docx | txt | reference
    blocks: list[Block] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def full_text(self) -> str:
        return "\n".join(b.text for b in self.blocks)

    def get_block(self, block_id: str) -> Block | None:
        index = self.__dict__.get("_index")
        if index is None or len(index) != len(self.blocks):
            index = {b.id: b for b in self.blocks}
            self.__dict__["_index"] = index
        return index.get(block_id)

    def numbered_text(self, blocks: list[Block] | None = None) -> str:
        """Text with block ids, e.g. '[B3] The system shall ...' (what we show Gemini)."""
        chosen = self.blocks if blocks is None else blocks
        return "\n".join(f"[{b.id}] {b.text}" for b in chosen)


@dataclass
class Requirement:
    id: str = ""
    text: str = ""
    type: str = "FR"             # FR | NFR | CONSTRAINT
    subtype: str = "functional"
    block_id: str = ""
    page: int | None = None
    scores: dict = field(default_factory=dict)   # clarity, consistency, ... (1-5)
    source_id: str = ""          # ID exactly as written in the source document (e.g. "FR-3")
    id_origin: str = "generated"  # "source" when source_id was read from the document


@dataclass
class Finding:
    id: str = ""
    category: str = ""           # ambiguous, incomplete, missing, duplicate, conflicting, ...
    severity: str = "medium"     # high | medium | low
    explanation: str = ""
    evidence_quote: str = ""     # exact text from the document (verified by validator.py)
    requirement_id: str = ""
    block_id: str = ""
    page: int | None = None
    related_ids: list[str] = field(default_factory=list)
    reference: str = ""          # PRD rule or checklist item this finding relates to
    recommendation: str = ""
    detected_by: str = "ai"      # ai | rule
    verified: bool = True
    change_id: str = ""          # the Change that fixes this finding (if any)
    # ---- v2 fields (all optional so old saved runs still load) -----------------
    rule_id: str = ""            # e.g. "ID-01", "UCD-R02"
    checker: str = ""            # which checker produced it
    method: str = ""             # rule | ai | rule+ai
    status: str = "fail"         # pass | fail | warning | needs_review
    review_required: bool = False  # a human must confirm (never an AI "confidence" number)
    match: str = "exact"         # exact | approximate  (how the evidence quote was matched)
    element: str = ""            # element / relationship / section the finding is about


@dataclass
class Change:
    id: str = ""
    action: str = "rewrite"      # rewrite | remove | add
    block_id: str = ""
    requirement_id: str = ""
    original_text: str = ""
    new_text: str = ""
    rationale: str = ""
    finding_ids: list[str] = field(default_factory=list)
    validation_notes: list[str] = field(default_factory=list)
    validation_ok: bool = True
    status: str = "pending"      # pending | accepted | rejected


@dataclass
class RuleCheck:
    id: str = ""
    text: str = ""
    category: str = ""
    source_quote: str = ""       # where the rule came from in the reference document
    status: str = "not_checked"  # met | partial | not_met | not_checked
    explanation: str = ""
    evidence_quote: str = ""
    finding_id: str = ""


@dataclass
class AnalysisResult:
    mode: str = "srs"            # srs | prd | alignment
    filename: str = ""
    reference_name: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))
    run_id: int | None = None
    requirements: list[Requirement] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    changes: list[Change] = field(default_factory=list)
    rule_checks: list[RuleCheck] = field(default_factory=list)
    scores: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    prd_assessment: dict | None = None
    verification: dict | None = None

    # ---- saving / loading -------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AnalysisResult":
        nested = ("requirements", "findings", "changes", "rule_checks")
        result = _build(cls, {k: v for k, v in data.items() if k not in nested})
        result.requirements = [_build(Requirement, x) for x in data.get("requirements", [])]
        result.findings = [_build(Finding, x) for x in data.get("findings", [])]
        result.changes = [_build(Change, x) for x in data.get("changes", [])]
        result.rule_checks = [_build(RuleCheck, x) for x in data.get("rule_checks", [])]
        return result

    # ---- small helpers ----------------------------------------------------
    def get_requirement(self, req_id: str) -> Requirement | None:
        return next((r for r in self.requirements if r.id == req_id), None)

    def get_finding(self, finding_id: str) -> Finding | None:
        return next((f for f in self.findings if f.id == finding_id), None)

    def counts_by_category(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for f in self.findings:
            counts[f.category] = counts.get(f.category, 0) + 1
        return counts

    def counts_by_severity(self) -> dict[str, int]:
        counts = {"high": 0, "medium": 0, "low": 0}
        for f in self.findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1
        return counts
