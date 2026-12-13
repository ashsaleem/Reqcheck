"""Requirement-to-reference alignment validation."""
from __future__ import annotations

from datetime import datetime
from typing import Callable

from . import config, prompts
from .analyzer import SRSAnalyzer, _as_list
from .models import AnalysisResult, Finding, Requirement, RuleCheck
from .validator import quote_in_text

ProgressFn = Callable[[float, str], None]


class AlignmentValidator:
    def __init__(self, llm, progress: ProgressFn | None = None):
        self.llm = llm
        self.progress = progress or (lambda fraction, message: None)

    def run(self, source: object, reference: object | None, reference_name: str) -> AnalysisResult:
        result = AnalysisResult(mode="alignment", filename=getattr(source, "filename", ""),
                                reference_name=reference_name,
                                warnings=list(getattr(source, "warnings", [])))
        if reference is None:
            result.warnings.append("No reference document was supplied.")
            result.stats = {"requirements": 0, "met": 0, "partial": 0, "not_met": 0,
                            "analysed_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
            return result

        extraction = SRSAnalyzer(self.llm, self.progress)
        result.requirements = extraction._extract_requirements(source)
        if not result.requirements:
            result.warnings.append("No requirements were found in the source document.")
            result.stats = {"requirements": 0, "met": 0, "partial": 0, "not_met": 0,
                            "analysed_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
            return result

        blocks = reference.blocks
        total = 0
        for i, block in enumerate(blocks):
            total += len(block.text)
            if total > config.MAX_PRD_CHARS:
                blocks = blocks[:i]
                result.warnings.append("The reference is very long; only the first part was checked.")
                break

        numbered = reference.numbered_text(blocks)
        batch_size = config.RULES_PER_BATCH
        finding_no = 0
        for start in range(0, len(result.requirements), batch_size):
            batch = result.requirements[start:start + batch_size]
            payload = [{"id": req.id, "type": req.type, "text": req.text} for req in batch]
            self.progress(0.15 + 0.80 * start / len(result.requirements),
                          f"Aligning requirements ({start + 1}-{min(start + batch_size, len(result.requirements))})...")
            data = self.llm.generate_json(prompts.SYSTEM,
                                          prompts.align_requirements_prompt(payload, numbered))
            checks = {str(item.get("requirement_id", "")).strip(): item
                      for item in _as_list(data, "checks") if isinstance(item, dict)}

            for req in batch:
                check = checks.get(req.id)
                status = "not_met"
                explanation = "The AI returned no answer for this requirement."
                evidence = ""
                if check:
                    status = str(check.get("status", "not_met")).lower().strip()
                    if status not in ("met", "partial", "not_met"):
                        status = "not_met"
                    explanation = str(check.get("explanation", "")).strip() or "No explanation was returned."
                    evidence = str(check.get("evidence_quote", "")).strip()

                verified = False
                evidence_block_id = ""
                if evidence:
                    evidence_block_id = str(check.get("evidence_block_id", "")).strip().strip("[]")
                    evidence_block = reference.get_block(evidence_block_id)
                    if evidence_block is not None and quote_in_text(evidence, evidence_block.text):
                        verified = True
                    elif quote_in_text(evidence, reference.full_text):
                        verified = True
                        matching = next((b for b in reference.blocks if quote_in_text(evidence, b.text)), None)
                        evidence_block_id = matching.id if matching else ""

                if status == "met" and not verified:
                    status = "partial"
                    explanation += " Compliance could not be confirmed with a verifiable quote from the reference."
                    evidence = evidence if verified else ""
                if status != "met" and evidence and not verified:
                    evidence = ""
                    explanation += " The AI's evidence quote could not be found in the reference and was removed."

                check_result = RuleCheck(id=req.id, text=req.text,
                                         category=req.type.lower(),
                                         source_quote=evidence,
                                         status=status,
                                         explanation=explanation,
                                         evidence_quote=evidence)
                result.rule_checks.append(check_result)

                if status != "met":
                    finding_no += 1
                    finding = Finding(
                        id=f"F{finding_no}",
                        category="aligned" if status == "met" else ("partially_aligned" if status == "partial" else "not_aligned"),
                        severity="medium" if status == "partial" else "high",
                        explanation=explanation,
                        evidence_quote=evidence,
                        requirement_id=req.id,
                        block_id=evidence_block_id,
                        page=req.page,
                        reference=req.text,
                        recommendation="Revise or document the requirement so it matches the supplied reference.",
                    )
                    result.findings.append(finding)
                    check_result.finding_id = finding.id

        checked = result.rule_checks
        met = sum(check.status == "met" for check in checked)
        partial = sum(check.status == "partial" for check in checked)
        not_met = sum(check.status == "not_met" for check in checked)
        if checked:
            result.scores["alignment"] = round((met + 0.5 * partial) / len(checked) * 100, 1)
        result.stats = {"requirements": len(result.requirements), "met": met,
                        "partial": partial, "not_met": not_met,
                        "analysed_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
        self.progress(1.0, "Requirement alignment complete")
        return result
