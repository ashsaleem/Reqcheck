"""Tests that run WITHOUT calling Gemini (a FakeLLM gives canned answers).

Run with:   python -m pytest -q
"""
import io
import json
import re

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument

from reqcheck import config, database
from reqcheck.analyzer import SRSAnalyzer
from reqcheck.alignment import AlignmentValidator
from reqcheck.exporter import build_improved_docx, build_report_docx
from reqcheck.models import AnalysisResult, Change, Finding, Requirement
from reqcheck.parsers import ParseError, parse_document, parse_text, parse_verification_document
from reqcheck.prd_validator import PRDValidator
from reqcheck.validator import check_rewrite, quote_in_text, sanitize_rewrite
from reqcheck.verifier import compare_results

SRS_LINES = [
    "FR-1: The system shall allow users to log in quickly.",
    "FR-2: The system shall provide a fast and user-friendly dashboard.",
    "FR-3: The system shall allow users to log in quickly.",      # duplicate of FR-1
    "NFR-1: The system shall respond to every request within 5 seconds.",
    "NFR-2: The system shall respond to every request within 2 seconds.",  # conflict
    "The system should be easy to use.",
]


def make_docx() -> bytes:
    doc = DocxDocument()
    doc.add_heading("Software Requirements Specification", 1)
    for line in SRS_LINES:
        doc.add_paragraph(line)
    table = doc.add_table(rows=1, cols=1)
    table.rows[0].cells[0].text = "FR-4: The system shall export reports as PDF."
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class FakeLLM:
    """Pretends to be Gemini. Routes on the TASK line of each prompt."""

    def __init__(self):
        self.reqs = {}

    def generate_json(self, system, prompt):
        task = prompt.splitlines()[0]
        if "EXTRACT_REQUIREMENTS" in task:
            out = []
            for bid, text in re.findall(r"^\[(B\d+)\] (.+)$", prompt, flags=re.M):
                if re.search(r"\b(shall|should)\b", text):
                    out.append({"block_id": bid, "text": text, "type": "NFR" if "NFR" in text else "FR",
                                "subtype": "functional"})
            out.append({"block_id": "B1", "text": "This sentence was invented by the AI", "type": "FR"})
            return {"requirements": out}
        if "ANALYZE_REQUIREMENTS" in task:
            reqs = json.loads(prompt.split("REQUIREMENTS (JSON):")[1].split("RULE-BASED HINTS")[0])
            results = []
            for r in reqs:
                self.reqs[r["id"]] = r["text"]
                issues, rewrite = [], ""
                if "quickly" in r["text"]:
                    issues = [{"category": "untestable", "severity": "high", "evidence_quote": "quickly",
                               "explanation": "'quickly' is not measurable", "recommendation": "give a time limit"}]
                    rewrite = "The system shall allow users to log in within 2 seconds."   # invented number
                if "fast" in r["text"]:
                    issues = [{"category": "ambiguous", "severity": "medium",
                               "evidence_quote": "this quote does not exist in the requirement",
                               "explanation": "hallucinated evidence"}]
                results.append({"req_id": r["id"], "scores": {"clarity": 3, "testability": 2},
                                "issues": issues, "suggested_rewrite": rewrite})
            return {"results": results}
        if "FIND_DUPLICATES_AND_CONFLICTS" in task:
            ids = {t: i for i, t in self.reqs.items()}
            original_dup = "FR-1: The system shall allow users to log in quickly."
            if original_dup not in ids:
                return {"issues": []}
            dup_a = ids[original_dup]
            dup_b = [i for i, t in self.reqs.items() if t.startswith("FR-3")][0]
            n1 = [i for i, t in self.reqs.items() if t.startswith("NFR-1")][0]
            n2 = [i for i, t in self.reqs.items() if t.startswith("NFR-2")][0]
            return {"issues": [
                {"category": "duplicate", "severity": "medium", "primary_req_id": dup_b,
                 "other_req_ids": [dup_a],
                 "evidence": [{"req_id": dup_a, "quote": "log in quickly"}, {"req_id": dup_b, "quote": "log in quickly"}],
                 "explanation": "Same requirement twice", "recommendation": "Remove one"},
                {"category": "conflicting", "severity": "high", "primary_req_id": n2,
                 "other_req_ids": [n1],
                 "evidence": [{"req_id": n1, "quote": "within 5 seconds"}, {"req_id": n2, "quote": "within 2 seconds"}],
                 "explanation": "5 s vs 2 s", "recommendation": "Decide the value"},
            ]}
        if "FIND_MISSING_REQUIREMENTS" in task:
            return {"missing": [{"checklist_key": "security", "title": "Security", "severity": "high",
                                 "explanation": "Nothing covers security",
                                 "suggested_requirement": "The system shall protect user data using [TBD: mechanism]."},
                                {"checklist_key": "not_in_checklist", "suggested_requirement": "bogus"}]}
        if "EXTRACT_RULES" in task:
            return {"rules": [
                {"text": "The PRD includes a risk section.", "source_quote": "PRD must include risks", "category": "content"},
                {"text": "The PRD names an owner.", "source_quote": "PRD must name an owner", "category": "content"},
                {"text": "Invented rule", "source_quote": "this is not in the reference", "category": "content"},
            ]}
        if "CHECK_PRD_AGAINST_RULES" in task:
            rules = json.loads(prompt.split("RULES (JSON):")[1].split("PRD:")[0])
            checks = []
            for rule in rules:
                if "risk" in rule["rule"]:
                    checks.append({"rule_id": rule["id"], "status": "met", "evidence_block_id": "B2",
                                   "evidence_quote": "Risks: server downtime", "explanation": "ok",
                                   "fix_type": "none"})
                else:
                    checks.append({"rule_id": rule["id"], "status": "not_met", "explanation": "No owner named",
                                   "fix_type": "add",
                                   "suggested_text": "Document owner: [TBD: name]. Review date: 14 days."})
            return {"checks": checks}
        if "ASSESS_PRD_READINESS" in task:
            return {
                "summary": "The document provides a problem hypothesis but leaves core decisions unmeasured.",
                "section_scores": {
                                   "problem_clarity": 3, "market_fit_evidence": 1, "business_value": 2,
                                   "customer_alignment": 2, "structural_completeness": 2, "requirement_clarity": 1,
                                   "acceptance_criteria": 1, "metric_measurability": 1, "internal_consistency": 2,
                                   "scope_control": 1,
                },
                "features": [],
                "findings": [{
                                   "priority": "P0", "category": "scope", "title": "Out-of-scope boundary is missing",
                                   "section": "Out-of-Scope", "source_refs": [], "evidence_quote": "",
                                   "explanation": "No boundary is defined.", "recommendation": "Define excluded work.",
                                   "rewrite": "Out of scope: [TBD: excluded features].",
                }],
            }
        raise AssertionError(f"unexpected task {task}")


# ------------------------------------------------------------- parsers
def test_docx_parsing_keeps_tables_and_order():
    doc = parse_document(make_docx(), "srs.docx")
    texts = [b.text for b in doc.blocks]
    assert texts[0].startswith("Software Requirements")
    assert any("FR-4" in t for t in texts)
    assert doc.blocks[0].kind == "heading"


def test_verification_parsing_excludes_generated_metadata():
    doc = DocxDocument()
    doc.add_paragraph("The system shall log in within [TBD: time] seconds.")
    doc.add_heading("Change Log (generated by ReqCheck AI)", 1)
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "C1"
    table.rows[0].cells[1].text = "The system shall be impossible text."
    buf = io.BytesIO()
    doc.save(buf)

    verification_doc = parse_verification_document(buf.getvalue(), "improved.docx")
    assert [b.text for b in verification_doc.blocks] == [
        "The system shall log in within [TBD: time] seconds."
    ]


def test_pdf_parsing_has_page_numbers():
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "FR-1: The system shall allow users to log in.")
    doc = parse_document(pdf.tobytes(), "x.pdf")
    assert doc.blocks and doc.blocks[0].page == 1


def test_bad_file_gives_friendly_error():
    with pytest.raises(ParseError):
        parse_document(b"not a docx", "bad.docx")
    with pytest.raises(ParseError):
        parse_document(b"abc", "file.exe")


def test_alignment_requires_verifiable_reference_evidence(monkeypatch):
    from reqcheck.models import Requirement

    source = parse_text("The system shall export reports as PDF.", "requirements.txt")
    reference = parse_text("The product must export reports as PDF.", "reference.txt")

    monkeypatch.setattr(SRSAnalyzer, "_extract_requirements", lambda self, doc: [
        Requirement(id="R1", text="The system shall export reports as PDF.",
                    type="FR", subtype="functional", block_id="B1")
    ])

    class AlignmentLLM:
        def generate_json(self, system, prompt):
            if "ALIGN_REQUIREMENTS_TO_REFERENCE" not in prompt:
                raise AssertionError("unexpected prompt")
            return {"checks": [{"requirement_id": "R1", "status": "met",
                                "evidence_block_id": "B1",
                                "evidence_quote": "invented evidence",
                                "explanation": "This quote is not in the reference."}]}

    result = AlignmentValidator(AlignmentLLM()).run(source, reference, "reference.txt")
    assert result.rule_checks[0].status == "partial"
    assert result.rule_checks[0].evidence_quote == ""
    assert result.stats["partial"] == 1
    assert result.stats["requirements"] == 1


# ----------------------------------------------------------- validator
def test_quote_checker_and_sanitizer():
    assert quote_in_text("log in  QUICKLY", "The user shall log in quickly.")
    assert not quote_in_text("something invented", "The user shall log in quickly.")
    text, notes = sanitize_rewrite("log in quickly", "log in within 2 seconds and [TBD: x] 99.9% uptime")
    assert "[TBD: value]" in text and "2 seconds" not in text and notes
    ok, _ = check_rewrite("abc def ghi jkl", "abc def ghi jkl")
    assert not ok


def test_applied_change_marks_original_finding_resolved():
    original_requirement = Requirement(
        id="R1",
        text="The system shall respond quickly.",
        block_id="B1",
    )
    finding = Finding(
        id="F1",
        category="untestable",
        explanation="quickly is not measurable",
        requirement_id="R1",
        change_id="C1",
    )
    change = Change(
        id="C1",
        action="rewrite",
        requirement_id="R1",
        original_text="quickly",
        new_text="within 5 seconds",
        status="accepted",
        finding_ids=["F1"],
    )
    before = AnalysisResult(
        mode="srs",
        requirements=[original_requirement],
        findings=[finding],
        changes=[change],
    )
    after = AnalysisResult(
        mode="srs",
        findings=[Finding(id="F2", category="ambiguous",
                          explanation="A separate problem found in the improved text")],
    )

    comparison = compare_results(
        before,
        after,
        [{"change_id": "C1", "status": "applied"}],
    )

    assert len(comparison["resolved"]) == 1
    assert len(comparison["remaining"]) == 0
    assert len(comparison["new"]) == 1


# -------------------------------------------------------- SRS pipeline
def run_srs():
    doc = parse_document(make_docx(), "srs.docx")
    result = SRSAnalyzer(FakeLLM()).run(doc)
    return doc, result


def test_srs_pipeline_detects_and_protects():
    doc, result = run_srs()
    cats = result.counts_by_category()
    assert len(result.requirements) == 7                      # invented sentence was dropped
    assert {"untestable", "duplicate", "conflicting", "missing", "ambiguous"} <= set(cats)
    assert result.stats["dropped_unverified"] >= 2            # fake requirement + fake quote
    rewrite = next(c for c in result.changes if c.action == "rewrite" and "log in" in c.original_text
                   and c.requirement_id == "R1")
    assert "[TBD: value]" in rewrite.new_text                 # invented "2 seconds" replaced
    assert any(c.action == "remove" for c in result.changes)
    conflict = next(f for f in result.findings if f.category == "conflicting")
    assert conflict.change_id == ""                           # conflicts are never auto-changed
    assert result.scores["clarity"] == 3


def test_improved_docx_applies_only_accepted_changes():
    doc, result = run_srs()
    for change in result.changes:
        change.status = "accepted"
    rejected = next(c for c in result.changes if c.action == "add")
    rejected.status = "rejected"
    data, log = build_improved_docx(doc, make_docx(), result.changes, "srs")
    text = "\n".join(p.text for p in DocxDocument(io.BytesIO(data)).paragraphs)
    assert "within [TBD: value] seconds" in text
    assert "fast and user-friendly" in text                   # no change was proposed for it
    assert "Change Log" in text
    assert "Additional Requirements" not in text              # the only addition was rejected
    assert "protect user data" not in text
    assert text.count("log in quickly") == 0                  # FR-1 rewritten, FR-3 removed
    assert all(e["status"] == "applied" for e in log), log


def test_pdf_input_is_rebuilt_as_docx():
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "FR-1: The system shall allow users to log in quickly.")
    raw = pdf.tobytes()
    doc = parse_document(raw, "x.pdf")
    from reqcheck.models import Change
    block = doc.blocks[0]
    change = Change(id="C1", action="rewrite", block_id=block.id, original_text="log in quickly",
                    new_text="log in within [TBD: time]", status="accepted")
    data, log = build_improved_docx(doc, raw, [change])
    text = "\n".join(p.text for p in DocxDocument(io.BytesIO(data)).paragraphs)
    assert "[TBD: time]" in text and log[0]["status"] == "applied"


def test_reverify_and_report(tmp_path, monkeypatch):
    doc, result = run_srs()
    for change in result.changes:
        change.status = "accepted"
    data, log = build_improved_docx(doc, make_docx(), result.changes, "srs")
    after = SRSAnalyzer(FakeLLM()).run(parse_verification_document(data, "improved.docx"))
    comparison = compare_results(result, after, log)
    assert comparison["before_total"] == len(result.findings)
    assert set(comparison) >= {"resolved", "remaining", "new", "by_category"}
    result.verification = comparison
    report = build_report_docx(result, comparison, log)
    assert len(DocxDocument(io.BytesIO(report)).tables) >= 4

    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    database.init_db()
    run_id = database.save_run(result, make_docx(), "")
    loaded, file_bytes, _ = database.load_run(run_id)
    assert len(loaded.findings) == len(result.findings) and file_bytes
    assert database.list_runs()[0]["verified"] is True
    database.delete_run(run_id)
    assert database.load_run(run_id) is None


# -------------------------------------------------------- PRD pipeline
def test_prd_validation_against_reference():
    prd = parse_text("Product Requirements Document\nRisks: server downtime\nGoals: grow users", "prd.txt")
    reference = parse_text("Rules for PRDs\nThe PRD must include risks.\nThe PRD must name an owner.", "ref")
    reference.blocks[1].text = "PRD must include risks"
    reference.blocks[2].text = "PRD must name an owner"
    result = PRDValidator(FakeLLM()).run(prd, reference, "PUCIT rules")
    assert len(result.rule_checks) == 2                       # invented rule dropped
    assert result.scores["compliance"] == 50.0
    assert [f.category for f in result.findings] == ["non_compliant"]
    change = result.changes[0]
    assert change.action == "add" and "[TBD: name]" in change.new_text
    assert "14" not in change.new_text                        # invented number removed
    assert any("discarded" in w for w in result.warnings)


def test_prd_without_reference_uses_builtin_checklist():
    class Strict(FakeLLM):
        def generate_json(self, system, prompt):
            if "ASSESS_PRD_READINESS" in prompt:
                return super().generate_json(system, prompt)
            rules = json.loads(prompt.split("RULES (JSON):")[1].split("PRD:")[0])
            return {"checks": [{"rule_id": r["id"], "status": "met", "explanation": "x"} for r in rules]}

    prd = parse_text("Some PRD text", "prd.txt")
    result = PRDValidator(Strict()).run(prd, None, "Built-in PRD checklist")
    assert len(result.rule_checks) == len(config.DEFAULT_PRD_RULES)
    # "met" without a verifiable quote is downgraded, never trusted blindly
    assert all(c.status == "partial" for c in result.rule_checks)
