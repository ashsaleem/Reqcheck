"""SRS analysis pipeline.

Steps (each one is a small method you can read on its own):
  1. _extract_requirements  - Gemini finds + classifies requirements (FR / NFR)
  2. _analyze_quality       - Gemini scores each one and lists problems with evidence
                              (+ rule-based checks from rules.py)
  3. _find_cross_issues     - Gemini finds duplicate and conflicting requirements
  4. _find_missing          - Gemini compares against a checklist to find gaps
  5. _finalize              - average scores and statistics

Every quote returned by Gemini is verified against the real text (validator.py);
anything that cannot be verified is dropped and counted in result.stats.
"""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from . import config, prompts
from .models import AnalysisResult, Change, Document, Finding, Requirement
from .checkers.requirement_ids import assign_ids, check_ids
from .rules import find_placeholders, find_vague_terms_in_context as find_vague_terms, has_modal_verb
from .validator import check_rewrite, normalize_text, quote_in_text, sanitize_rewrite

ProgressFn = Callable[[float, str], None]

QUALITY_CATEGORIES = {"ambiguous", "incomplete", "untestable", "infeasible", "inconsistent", "compound"}
SEVERITIES = {"high", "medium", "low"}
SCORE_KEYS = ("clarity", "consistency", "completeness", "feasibility", "testability")


def _as_list(data, key: str) -> list:
    """Gemini should return {"key": [...]}, but be forgiving."""
    if isinstance(data, dict):
        value = data.get(key, [])
    else:
        value = data
    return value if isinstance(value, list) else []


def chunk_blocks(blocks, max_chars: int) -> list[list]:
    """Group blocks so each group has about max_chars characters."""
    chunks, current, size = [], [], 0
    for block in blocks:
        if current and size + len(block.text) > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(block)
        size += len(block.text) + 8
    if current:
        chunks.append(current)
    return chunks


def _severity(value) -> str:
    value = str(value or "").lower().strip()
    return value if value in SEVERITIES else "medium"


class SRSAnalyzer:
    def __init__(self, llm, progress: ProgressFn | None = None):
        self.llm = llm
        self.progress = progress or (lambda fraction, message: None)
        self._finding_no = 0
        self._change_no = 0
        self._dropped = 0

    # ------------------------------------------------------------------ main
    def run(self, doc: Document) -> AnalysisResult:
        self._finding_no = self._change_no = self._dropped = 0
        result = AnalysisResult(mode="srs", filename=doc.filename, warnings=list(doc.warnings))

        self.progress(0.03, "Extracting and classifying requirements...")
        result.requirements = self._extract_requirements(doc)
        if not result.requirements:
            result.warnings.append("No requirements were found in this document.")
            self._finalize(result)
            return result

        assign_ids(result.requirements)          # preserve original IDs (audit D2)
        for f in check_ids(result.requirements):  # deterministic ID rules ID-01..ID-05
            self._finding_no += 1
            f.id = f"F{self._finding_no}"
            result.findings.append(f)
        self._analyze_quality(result)
        self._find_cross_issues(result)
        self._find_missing(result)
        self._finalize(result)
        self.progress(1.0, "Analysis complete")
        return result

    # --------------------------------------------------------- id generators
    def _new_finding(self, **fields) -> Finding:
        self._finding_no += 1
        return Finding(id=f"F{self._finding_no}", **fields)

    def _new_change(self, **fields) -> Change:
        self._change_no += 1
        return Change(id=f"C{self._change_no}", **fields)

    # ------------------------------------------------------ 1. extraction
    def _extract_requirements(self, doc: Document) -> list[Requirement]:
        requirements: list[Requirement] = []
        seen: set[tuple[str, str]] = set()
        chunks = chunk_blocks(doc.blocks, config.MAX_CHARS_PER_CHUNK)
        for i, chunk in enumerate(chunks):
            self.progress(0.03 + 0.17 * i / len(chunks), f"Extracting requirements (part {i + 1}/{len(chunks)})...")
            data = self.llm.generate_json(prompts.SYSTEM, prompts.extract_prompt(doc.numbered_text(chunk)))
            for item in _as_list(data, "requirements"):
                if not isinstance(item, dict):
                    continue
                block = doc.get_block(str(item.get("block_id", "")).strip().strip("[]"))
                text = " ".join(str(item.get("text", "")).split())
                # anti-hallucination: the requirement text must really be in that block
                if block is None or not text or not quote_in_text(text, block.text, threshold=0.95):
                    self._dropped += 1
                    continue
                key = (block.id, normalize_text(text))
                if key in seen:
                    continue
                seen.add(key)
                req_type = str(item.get("type", "FR")).upper()
                requirements.append(Requirement(
                    id=f"R{len(requirements) + 1}",
                    text=text,
                    type=req_type if req_type in ("FR", "NFR", "CONSTRAINT") else "FR",
                    subtype=str(item.get("subtype", "functional")).lower(),
                    block_id=block.id,
                    page=block.page,
                ))
        return requirements

    # ------------------------------------------------- 2. quality analysis
    def _analyze_quality(self, result: AnalysisResult) -> None:
        reqs = result.requirements
        by_id = {r.id: r for r in reqs}
        findings_by_req: dict[str, list[Finding]] = {r.id: [] for r in reqs}
        rewrites: dict[str, str] = {}

        batches = [reqs[i: i + config.REQS_PER_BATCH] for i in range(0, len(reqs), config.REQS_PER_BATCH)]
        for b, batch in enumerate(batches):
            self.progress(0.20 + 0.40 * b / len(batches), f"Checking quality (batch {b + 1}/{len(batches)})...")
            payload = [{"id": r.id, "type": r.type, "text": r.text} for r in batch]
            hints = {r.id: find_vague_terms(r.text) for r in batch if find_vague_terms(r.text)}
            data = self.llm.generate_json(prompts.SYSTEM, prompts.analyze_prompt(payload, hints))
            batch_ids = {r.id for r in batch}

            for item in _as_list(data, "results"):
                if not isinstance(item, dict):
                    continue
                req = by_id.get(str(item.get("req_id", "")).strip())
                if req is None or req.id not in batch_ids:
                    continue
                self._read_scores(req, item.get("scores"))
                for issue in item.get("issues") or []:
                    finding = self._issue_to_finding(req, issue)
                    if finding:
                        findings_by_req[req.id].append(finding)
                rewrite = str(item.get("suggested_rewrite") or "").strip()
                if rewrite:
                    rewrites[req.id] = rewrite

        # rule-based checks (no AI) + create one Change per requirement
        for req in reqs:
            findings = findings_by_req[req.id]
            findings.extend(self._rule_findings(req, findings))
            if findings and rewrites.get(req.id):
                self._add_rewrite_change(result, req, rewrites[req.id], findings)
            result.findings.extend(findings)

    @staticmethod
    def _read_scores(req: Requirement, scores) -> None:
        if not isinstance(scores, dict):
            return
        for key in SCORE_KEYS:
            try:
                value = int(round(float(scores.get(key))))
            except (TypeError, ValueError):
                continue
            req.scores[key] = min(5, max(1, value))

    def _issue_to_finding(self, req: Requirement, issue) -> Finding | None:
        if not isinstance(issue, dict):
            return None
        explanation = str(issue.get("explanation", "")).strip()
        if not explanation:
            return None
        quote = str(issue.get("evidence_quote", "")).strip()
        if not quote:
            quote = req.text                      # whole requirement is the evidence
        elif not quote_in_text(quote, req.text):
            self._dropped += 1                    # AI quoted something that is not there
            return None
        category = str(issue.get("category", "")).lower().strip()
        return self._new_finding(
            category=category if category in QUALITY_CATEGORIES else "ambiguous",
            severity=_severity(issue.get("severity")),
            explanation=explanation,
            evidence_quote=quote,
            requirement_id=req.id,
            block_id=req.block_id,
            page=req.page,
            recommendation=str(issue.get("recommendation", "")).strip(),
            detected_by="ai", checker="requirement_quality", method="ai", review_required=True,
        )

    def _rule_findings(self, req: Requirement, existing: list[Finding]) -> list[Finding]:
        found: list[Finding] = []
        vague = find_vague_terms(req.text)
        if vague and not any(f.category == "ambiguous" for f in existing):
            found.append(self._new_finding(
                category="ambiguous", severity="medium", detected_by="rule", rule_id="REQ-02",
                checker="requirement_quality", method="rule",
                explanation="Contains vague or unmeasurable wording: " + ", ".join(vague) + ".",
                evidence_quote=req.text, requirement_id=req.id, block_id=req.block_id, page=req.page,
                recommendation="Replace vague words with a measurable criterion (a number, unit or clear condition).",
            ))
        placeholders = find_placeholders(req.text)
        if placeholders and not any(f.category == "incomplete" for f in existing):
            found.append(self._new_finding(
                category="incomplete", severity="medium", detected_by="rule",
                explanation="Contains an unfinished placeholder (" + ", ".join(placeholders) + ").",
                evidence_quote=req.text, requirement_id=req.id, block_id=req.block_id, page=req.page,
                recommendation="Replace the placeholder with the real value.",
            ))
        if req.type in ("FR", "NFR") and not has_modal_verb(req.text):
            found.append(self._new_finding(
                category="ambiguous", severity="low", detected_by="rule",
                explanation='The requirement does not use "shall", "must" or "will", so it is unclear whether it is mandatory.',
                evidence_quote=req.text, requirement_id=req.id, block_id=req.block_id, page=req.page,
                recommendation='Use "shall" for mandatory requirements.',
            ))
        return found

    def _add_rewrite_change(self, result: AnalysisResult, req: Requirement, rewrite: str,
                            findings: list[Finding]) -> Change | None:
        new_text, notes = sanitize_rewrite(req.text, " ".join(rewrite.split()))
        ok, check_notes = check_rewrite(req.text, new_text)
        if not ok:
            return None
        categories = sorted({f.category for f in findings})
        change = self._new_change(
            action="rewrite", block_id=req.block_id, requirement_id=req.id,
            original_text=req.text, new_text=new_text,
            rationale="Fixes: " + ", ".join(categories),
            finding_ids=[f.id for f in findings],
            validation_notes=notes + check_notes,
        )
        for f in findings:
            f.change_id = change.id
        result.changes.append(change)
        return change

    # ------------------------------------------- 3. duplicates & conflicts
    def _find_cross_issues(self, result: AnalysisResult) -> None:
        reqs = result.requirements
        if len(reqs) < 2:
            return
        groups = [reqs[i: i + config.MAX_REQS_CROSS] for i in range(0, len(reqs), config.MAX_REQS_CROSS)]
        if len(groups) > 1:
            result.warnings.append(
                f"Duplicates and conflicts were only compared inside groups of {config.MAX_REQS_CROSS} "
                "requirements, so problems between distant requirements may be missed."
            )
        removed: set[str] = set()
        kept: set[str] = set()

        for g, group in enumerate(groups):
            self.progress(0.60 + 0.15 * g / len(groups), "Looking for duplicate and conflicting requirements...")
            by_id = {r.id: r for r in group}
            payload = [{"id": r.id, "text": r.text} for r in group]
            data = self.llm.generate_json(prompts.SYSTEM, prompts.cross_prompt(payload))

            for issue in _as_list(data, "issues"):
                if not isinstance(issue, dict):
                    continue
                category = str(issue.get("category", "")).lower().strip()
                if category not in ("duplicate", "conflicting"):
                    continue
                evidence = self._verify_cross_evidence(issue, by_id)
                primary = str(issue.get("primary_req_id", "")).strip()
                if len(evidence) < 2 or primary not in by_id:
                    self._dropped += 1
                    continue
                others = [rid for rid in evidence if rid != primary]
                finding = self._new_finding(
                    category=category,
                    severity=_severity(issue.get("severity")),
                    explanation=str(issue.get("explanation", "")).strip() or f"Requirements are {category}.",
                    evidence_quote="  |  ".join(f'{rid}: "{q}"' for rid, q in evidence.items()),
                    requirement_id=primary, block_id=by_id[primary].block_id, page=by_id[primary].page,
                    related_ids=others,
                    recommendation=str(issue.get("recommendation", "")).strip(),
                )
                result.findings.append(finding)

                if category == "duplicate":
                    self._add_remove_change(result, by_id[primary], others, finding, removed, kept)
                else:
                    finding.recommendation = (finding.recommendation + " ").lstrip() + (
                        "This needs a stakeholder decision, so ReqCheck does not change the text automatically."
                    )

    @staticmethod
    def _verify_cross_evidence(issue: dict, by_id: dict[str, Requirement]) -> dict[str, str]:
        verified: dict[str, str] = {}
        for item in issue.get("evidence") or []:
            if not isinstance(item, dict):
                continue
            rid, quote = str(item.get("req_id", "")).strip(), str(item.get("quote", "")).strip()
            if rid in by_id and quote_in_text(quote, by_id[rid].text):
                verified[rid] = quote
        return verified

    def _add_remove_change(self, result, req, others, finding, removed, kept) -> None:
        # Never remove both copies: a requirement that is kept stays kept.
        if req.id in kept or any(o in removed for o in others):
            return
        existing = next((c for c in result.changes if c.requirement_id == req.id), None)
        if existing:                        # removing beats rewriting
            existing.action, existing.new_text = "remove", ""
            existing.rationale = f"Duplicate of {', '.join(others)}"
            existing.validation_notes = []
            existing.finding_ids.append(finding.id)
            finding.change_id = existing.id
        else:
            change = self._new_change(
                action="remove", block_id=req.block_id, requirement_id=req.id,
                original_text=req.text, new_text="",
                rationale=f"Duplicate of {', '.join(others)}", finding_ids=[finding.id],
            )
            finding.change_id = change.id
            result.changes.append(change)
        removed.add(req.id)
        kept.update(others)

    # ------------------------------------------------ 4. missing topics
    def _find_missing(self, result: AnalysisResult) -> None:
        self.progress(0.78, "Checking for missing requirement topics...")
        checklist = [{"key": k, "topic": t} for k, t in config.SRS_CHECKLIST]
        labels = dict(config.SRS_CHECKLIST)
        payload = [{"id": r.id, "type": r.type, "text": r.text[:250]} for r in result.requirements]
        data = self.llm.generate_json(prompts.SYSTEM, prompts.missing_prompt(payload, checklist))

        done: set[str] = set()
        for item in _as_list(data, "missing"):
            if not isinstance(item, dict):
                continue
            key = str(item.get("checklist_key", "")).strip()
            suggestion = " ".join(str(item.get("suggested_requirement", "")).split())
            if key not in labels or key in done or not suggestion:
                continue
            done.add(key)
            new_text, notes = sanitize_rewrite("", suggestion)
            ok, check_notes = check_rewrite("", new_text)
            finding = self._new_finding(
                category="missing",
                severity=_severity(item.get("severity")),
                explanation=str(item.get("explanation", "")).strip() or f"No requirement covers: {labels[key]}.",
                evidence_quote="",
                reference=labels[key],
                recommendation="Add a requirement for this topic.",
            )
            result.findings.append(finding)
            if ok:
                change = self._new_change(
                    action="add", new_text=new_text,
                    rationale=f"Missing topic: {labels[key]}",
                    finding_ids=[finding.id],
                    validation_notes=notes + check_notes
                    + ["Suggested by AI as a gap. It is NOT in your original document."],
                )
                finding.change_id = change.id
                result.changes.append(change)

    # ------------------------------------------------------- 5. finish
    def _finalize(self, result: AnalysisResult) -> None:
        for key in SCORE_KEYS:
            values = [r.scores[key] for r in result.requirements if key in r.scores]
            if values:
                result.scores[key] = round(sum(values) / len(values), 2)
        result.stats = {
            "requirements": len(result.requirements),
            "functional": sum(1 for r in result.requirements if r.type == "FR"),
            "non_functional": sum(1 for r in result.requirements if r.type == "NFR"),
            "findings": len(result.findings),
            "changes": len(result.changes),
            "dropped_unverified": self._dropped,
            "analysed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        if self._dropped:
            result.warnings.append(
                f"{self._dropped} AI statement(s) were discarded because their quotes could not be "
                "found in your document (hallucination protection)."
            )
