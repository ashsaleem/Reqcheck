"""PRD validation against a reference document (e.g. PUCIT's PRD rules).

Steps:
  1. _load_rules   - Gemini extracts checkable rules FROM the reference
                     (each rule must carry a quote that really exists in the reference).
                     No reference supplied -> built-in checklist from config.py.
  2. _check_rules  - Gemini checks the PRD against the rules, in small batches.
                     "met" is only accepted if the evidence quote is found in the PRD.
  3. Every rule that is partial / not met becomes a Finding plus (if possible) a Change.
"""
from __future__ import annotations

from datetime import datetime
from difflib import SequenceMatcher
from typing import Callable

from . import config, prompts
from .analyzer import _as_list, chunk_blocks
from .models import AnalysisResult, Change, Document, Finding, RuleCheck
from .prd_assessor import PRDAssessmentAgent
from .validator import check_rewrite, normalize_text, quote_in_text, sanitize_rewrite

ProgressFn = Callable[[float, str], None]


class PRDValidator:
    def __init__(self, llm, progress: ProgressFn | None = None):
        self.llm = llm
        self.progress = progress or (lambda fraction, message: None)
        self._finding_no = 0
        self._change_no = 0
        self._rewritten_blocks: set[str] = set()
        self._added_texts: set[str] = set()

    # ------------------------------------------------------------------ main
    def run(self, prd: Document, reference: Document | None, reference_name: str) -> AnalysisResult:
        self._finding_no = self._change_no = 0
        self._rewritten_blocks, self._added_texts = set(), set()
        result = AnalysisResult(mode="prd", filename=prd.filename, reference_name=reference_name,
                                warnings=list(prd.warnings))

        self.progress(0.03, "Reading the validation rules...")
        rules = self._load_rules(reference, result)

        blocks = prd.blocks
        total = 0
        for i, block in enumerate(blocks):
            total += len(block.text)
            if total > config.MAX_PRD_CHARS:
                blocks = blocks[:i]
                result.warnings.append("The PRD is very long; only the first part was checked.")
                break
        numbered = prd.numbered_text(blocks)

        self._check_rules(prd, numbered, rules, result)
        self.progress(0.96, "Validating product value and verifying PRD quality...")
        result.prd_assessment = PRDAssessmentAgent(self.llm).run(prd)
        result.warnings.extend(result.prd_assessment["warnings"])
        self._finalize(result)
        self.progress(1.0, "Validation complete")
        return result

    # ------------------------------------------------------- 1. load rules
    def _load_rules(self, reference: Document | None, result: AnalysisResult) -> list[dict]:
        if reference is None:
            return [{"id": f"P{i + 1}", "text": text, "category": cat, "source_quote": "(built-in checklist)"}
                    for i, (cat, text) in enumerate(config.DEFAULT_PRD_RULES)]

        rules: list[dict] = []
        dropped = 0
        chunks = chunk_blocks(reference.blocks, config.MAX_CHARS_PER_CHUNK * 2)
        for i, chunk in enumerate(chunks):
            self.progress(0.03 + 0.12 * i / len(chunks), f"Extracting rules from reference ({i + 1}/{len(chunks)})...")
            chunk_text = "\n".join(b.text for b in chunk)
            data = self.llm.generate_json(prompts.SYSTEM, prompts.rules_prompt(chunk_text))
            for item in _as_list(data, "rules"):
                if not isinstance(item, dict):
                    continue
                text = " ".join(str(item.get("text", "")).split())
                quote = str(item.get("source_quote", "")).strip()
                # anti-hallucination: a rule must be backed by a real quote from the reference
                if not text or not quote_in_text(quote, chunk_text):
                    dropped += 1
                    continue
                if any(SequenceMatcher(None, normalize_text(text), normalize_text(r["text"])).ratio() > 0.9
                       for r in rules):
                    continue
                rules.append({"text": text, "source_quote": quote,
                              "category": str(item.get("category", "content")).lower()})

        if dropped:
            result.warnings.append(
                f"{dropped} rule(s) were discarded because their source quote was not found in the reference."
            )
        if not rules:
            result.warnings.append(
                "No usable rules could be extracted from the reference, so the built-in PRD checklist was used."
            )
            return self._load_rules(None, result)
        if len(rules) > config.MAX_RULES:
            result.warnings.append(f"The reference has {len(rules)} rules; only the first {config.MAX_RULES} were used.")
            rules = rules[: config.MAX_RULES]
        for i, rule in enumerate(rules):
            rule["id"] = f"P{i + 1}"
        return rules

    # ------------------------------------------------------ 2. check rules
    def _check_rules(self, prd: Document, numbered: str, rules: list[dict], result: AnalysisResult) -> None:
        batches = [rules[i: i + config.RULES_PER_BATCH] for i in range(0, len(rules), config.RULES_PER_BATCH)]
        for b, batch in enumerate(batches):
            self.progress(0.15 + 0.80 * b / len(batches), f"Checking PRD against rules (batch {b + 1}/{len(batches)})...")
            payload = [{"id": r["id"], "rule": r["text"]} for r in batch]
            data = self.llm.generate_json(prompts.SYSTEM, prompts.check_prd_prompt(payload, numbered))
            checks = {str(c.get("rule_id", "")).strip(): c for c in _as_list(data, "checks") if isinstance(c, dict)}

            for rule in batch:
                check = checks.get(rule["id"])
                if check is None:
                    result.rule_checks.append(RuleCheck(
                        id=rule["id"], text=rule["text"], category=rule["category"],
                        source_quote=rule["source_quote"], status="not_checked",
                        explanation="The AI returned no answer for this rule."))
                    continue
                self._handle_check(prd, rule, check, result)

    def _handle_check(self, prd: Document, rule: dict, check: dict, result: AnalysisResult) -> None:
        status = str(check.get("status", "")).lower().strip()
        if status not in ("met", "partial", "not_met"):
            status = "not_met"
        explanation = str(check.get("explanation", "")).strip()

        # verify the evidence against the PRD itself
        quote = str(check.get("evidence_quote", "")).strip()
        block = prd.get_block(str(check.get("evidence_block_id", "")).strip().strip("[]"))
        verified = False
        if quote:
            if block is not None and quote_in_text(quote, block.text):
                verified = True
            elif quote_in_text(quote, prd.full_text):
                verified = True
                block = next((b for b in prd.blocks if quote_in_text(quote, b.text)), None)
        if quote and not verified:
            explanation += " (The AI's evidence quote could not be found in the PRD and was removed.)"
            quote, block = "", None
        if status == "met" and not verified:
            status = "partial"
            explanation += " Compliance could not be confirmed with a verifiable quote from the PRD."

        rule_check = RuleCheck(id=rule["id"], text=rule["text"], category=rule["category"],
                               source_quote=rule["source_quote"], status=status,
                               explanation=explanation, evidence_quote=quote)
        result.rule_checks.append(rule_check)
        if status == "met":
            return

        self._finding_no += 1
        finding = Finding(
            id=f"F{self._finding_no}",
            category="non_compliant" if status == "not_met" else "partially_compliant",
            severity="high" if status == "not_met" else "medium",
            explanation=explanation or "The PRD does not satisfy this rule.",
            evidence_quote=quote,
            block_id=block.id if block else "",
            page=block.page if block else None,
            reference=rule["text"],
            recommendation="Add or revise the PRD content so that it satisfies this rule.",
        )
        result.findings.append(finding)
        rule_check.finding_id = finding.id
        self._add_change(prd, rule, check, finding, result)

    # --------------------------------------------------- 3. build changes
    def _add_change(self, prd: Document, rule: dict, check: dict, finding: Finding, result: AnalysisResult) -> None:
        suggested = " ".join(str(check.get("suggested_text", "")).split())
        if not suggested:
            return
        allowed = f"{rule['text']} {rule['source_quote']}"
        fix_type = str(check.get("fix_type", "")).lower().strip()
        target = prd.get_block(str(check.get("target_block_id", "")).strip().strip("[]"))
        original = " ".join(str(check.get("original_text", "")).split())

        can_rewrite = (
            fix_type == "rewrite" and target is not None and original
            and quote_in_text(original, target.text, threshold=0.95)
            and target.id not in self._rewritten_blocks
        )
        if can_rewrite:
            new_text, notes = sanitize_rewrite(original, suggested, allowed)
            ok, check_notes = check_rewrite(original, new_text, require_modal=False)
            if ok:
                self._rewritten_blocks.add(target.id)
                self._append_change(result, finding, "rewrite", target.id, original, new_text, notes + check_notes)
                return

        new_text, notes = sanitize_rewrite("", suggested, allowed)
        ok, check_notes = check_rewrite("", new_text, require_modal=False)
        key = normalize_text(new_text)
        if ok and key not in self._added_texts:
            self._added_texts.add(key)
            self._append_change(result, finding, "add", "", "", new_text,
                                notes + check_notes + ["New content suggested by AI; it is NOT in your original PRD."])

    def _append_change(self, result, finding, action, block_id, original, new_text, notes) -> None:
        self._change_no += 1
        change = Change(
            id=f"C{self._change_no}", action=action, block_id=block_id, original_text=original,
            new_text=new_text, rationale=f"Rule: {finding.reference}", finding_ids=[finding.id],
            validation_notes=notes,
        )
        finding.change_id = change.id
        result.changes.append(change)

    # ------------------------------------------------------- finish
    def _finalize(self, result: AnalysisResult) -> None:
        checks = result.rule_checks
        checked = [c for c in checks if c.status != "not_checked"]
        met = sum(1 for c in checked if c.status == "met")
        partial = sum(1 for c in checked if c.status == "partial")
        if checked:
            result.scores["compliance"] = round((met + 0.5 * partial) / len(checked) * 100, 1)
        result.stats = {
            "rules": len(checks), "met": met, "partial": partial,
            "not_met": sum(1 for c in checked if c.status == "not_met"),
            "findings": len(result.findings), "changes": len(result.changes),
            "analysed_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
