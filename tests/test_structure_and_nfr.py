import io

from docx import Document as DocxDocument

from reqcheck.checkers.nfr import check_nfr, problems_only
from reqcheck.checkers.structure import check_structure
from reqcheck.models import Requirement
from reqcheck.parsers import parse_document, parse_text


def docx_doc(sections: dict[str, str]):
    d = DocxDocument()
    for title, body in sections.items():
        d.add_heading(title, 1)
        if body:
            d.add_paragraph(body)
    buf = io.BytesIO()
    d.save(buf)
    return parse_document(buf.getvalue(), "x.docx")


BODY = "This section contains enough descriptive content to count as written."


def status_of(findings, element):
    return next(f.status for f in findings if f.element == element)


# ------------------------------------------------------------------ structure
def test_complete_prd_required_sections_pass():
    names = ["1. Product Overview", "2. Problem Statement", "3. Business Objectives", "4. Goals and Success Metrics",
             "5. Target Users", "6. Scope", "7. Functional Requirements", "8. Non-Functional Requirements",
             "9. Constraints and Assumptions", "10. Risks", "11. Acceptance Criteria"]
    findings = check_structure(docx_doc({n: BODY for n in names}), "prd")
    assert [f for f in findings if f.status == "fail"] == []


def test_missing_required_prd_section_fails_but_asks_for_confirmation():
    findings = check_structure(docx_doc({"Overview": BODY, "Scope": BODY}), "prd")
    risks = next(f for f in findings if f.element == "Risks")
    assert risks.status == "fail" and risks.review_required
    assert "different heading" in risks.explanation


def test_optional_missing_section_is_only_a_warning():
    findings = check_structure(docx_doc({"Overview": BODY}), "prd")
    assert status_of(findings, "Release / Delivery Considerations") == "warning"


def test_heading_synonym_is_recognised():
    findings = check_structure(docx_doc({"Hazards and Risk Register": BODY}), "prd")
    assert status_of(findings, "Risks") == "pass"


def test_empty_section_is_warned():
    findings = check_structure(docx_doc({"Risks": ""}), "prd")
    assert status_of(findings, "Risks") == "warning"


def test_profile_can_change_required_sections():
    doc = docx_doc({"Overview": BODY})
    assert status_of(check_structure(doc, "prd", required={"risks"}), "Risks") == "fail"
    assert status_of(check_structure(doc, "prd", required=set()), "Risks") == "warning"


def test_srs_sections_checked_and_text_headings_detected():
    doc = parse_text("1. Introduction\n" + BODY + "\n2. Overall Description\n" + BODY + "\n3. Functional Requirements\n" + BODY)
    findings = check_structure(doc, "srs")
    assert status_of(findings, "Introduction") == "pass"
    assert status_of(findings, "External Interface Requirements") == "fail"


# ------------------------------------------------------------------ NFR
def req(text):
    return Requirement(id="R1", text=text, block_id="B1", source_id="NFR-1")


def rules_failing(text):
    return {f.rule_id for f in check_nfr(req(text)) if f.status == "fail"}


def test_fast_requirement_has_no_measurable_target():
    assert {"NFR-02", "NFR-03"} <= rules_failing("The system should be fast.")


def test_missing_target_is_a_clarification_never_an_invented_value():
    f = next(f for f in check_nfr(req("The system shall respond quickly.")) if f.rule_id == "NFR-03")
    assert "will not invent" in f.recommendation or "Clarification" in f.recommendation
    assert not any(ch.isdigit() for ch in f.recommendation.replace("NFR-03", ""))


def test_fully_specified_nfr_passes_all_slots():
    text = ("The system shall return search results within 3 seconds for 95% of requests under a load of "
            "500 concurrent users, as measured by load testing.")
    findings = check_nfr(req(text))
    assert problems_only(findings) == []


def test_conditions_and_verification_missing_are_warnings():
    findings = check_nfr(req("The system shall respond within 3 seconds."))
    status = {f.rule_id: f.status for f in findings}
    assert status["NFR-02"] == "pass" and status["NFR-04"] == "warning" and status["NFR-05"] == "warning"


def test_unidentifiable_attribute_needs_review():
    f = next(f for f in check_nfr(req("The system shall be nice.")) if f.rule_id == "NFR-01")
    assert f.status == "needs_review"


def test_security_requirement_without_measure_is_flagged():
    assert "NFR-02" in rules_failing("The system shall be secure.")
