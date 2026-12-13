import io
from pathlib import Path

from docx import Document as DocxDocument

from reqcheck import config
from reqcheck.exporter import build_report_docx
from reqcheck.models import AnalysisResult
from reqcheck.offline_demo import run_offline_demo
from reqcheck.parsers import parse_text
from reqcheck.prd_assessor import PRDAssessmentAgent, SCORE_DIMENSIONS, VERDICTS

SAMPLE_PATH = Path(__file__).parents[1] / "sample_docs" / "flawed_prd_assessment.txt"


class AssessmentLLM:
    def generate_json(self, system, prompt):
        assert "TASK: ASSESS_PRD_READINESS" in prompt
        scores = {dimension: 4 for dimension in SCORE_DIMENSIONS}
        return {
            "summary": "The PRD has a clear customer pain but does not support several proposed features.",
            "section_scores": scores,
            "features": [{
                "feature_quote": "Add a social shopping feed.",
                "user_pain_quote": "This quote is not in the PRD.",
                "business_objective_quote": "Product objective: Increase checkout completion and repeat purchases.",
                "value": "low",
                "assessment": "The PRD does not connect the feed to its checkout objective.",
            }],
            "findings": [{
                "priority": "P0",
                "category": "scope",
                "title": "Out-of-scope boundary is missing",
                "section": "Out-of-Scope",
                "source_refs": ["B2", "B999"],
                "evidence_quote": "fabricated evidence",
                "explanation": "The PRD does not exclude deferred work.",
                "recommendation": "Define what will not ship in this release.",
                "rewrite": "Out of scope: [TBD: excluded features].",
            }],
        }


def test_assessment_verifies_quotes_and_references_and_computes_readiness():
    document = parse_text(SAMPLE_PATH.read_text(encoding="utf-8"), SAMPLE_PATH.name)

    assessment = PRDAssessmentAgent(AssessmentLLM()).run(document)

    assert assessment["score"] == 4
    assert assessment["verdict"] == VERDICTS["rescope"]
    assert assessment["section_scores"]["scope_control"] == 4
    assert assessment["features"][0]["feature_quote"] == "Add a social shopping feed."
    assert assessment["features"][0]["user_pain_quote"] == ""
    assert assessment["features"][0]["business_objective_quote"].startswith("Product objective:")
    finding = assessment["findings"][0]
    assert finding["source_refs"] == []
    assert finding["evidence_quote"] == ""
    assert finding["evidence_verified"] is False
    assert any("unverified" in warning.lower() for warning in assessment["warnings"])


def test_near_match_is_not_accepted_as_exact_source_evidence():
    class SimilarQuoteLLM(AssessmentLLM):
        def generate_json(self, system, prompt):
            response = super().generate_json(system, prompt)
            response["features"][0]["user_pain_quote"] = (
                "Mobile shoppers abandon checkout when their card is blocked or their address is rejected."
            )
            return response

    document = parse_text(SAMPLE_PATH.read_text(encoding="utf-8"), SAMPLE_PATH.name)

    assessment = PRDAssessmentAgent(SimilarQuoteLLM()).run(document)

    assert assessment["features"][0]["user_pain_quote"] == ""
    assert any("unverified user pain quote" in warning.lower() for warning in assessment["warnings"])


def test_non_integer_scores_are_rejected_conservatively():
    class NonIntegerScoreLLM(AssessmentLLM):
        def generate_json(self, system, prompt):
            response = super().generate_json(system, prompt)
            response["section_scores"]["scope_control"] = 4.5
            return response

    document = parse_text(SAMPLE_PATH.read_text(encoding="utf-8"), SAMPLE_PATH.name)

    assessment = PRDAssessmentAgent(NonIntegerScoreLLM()).run(document)

    assert assessment["section_scores"]["scope_control"] == 1
    assert any("out-of-range score" in warning.lower() for warning in assessment["warnings"])


def test_assessment_survives_result_persistence():
    result = AnalysisResult(mode="prd", prd_assessment={
        "verdict": VERDICTS["refine"], "score": 3.2, "section_scores": {"scope_control": 3},
    })

    restored = AnalysisResult.from_dict(result.to_dict())

    assert restored.prd_assessment == result.prd_assessment


def test_offline_demo_uses_fixed_sample_without_calling_gemini(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_DEMO", True)
    document = parse_text(SAMPLE_PATH.read_text(encoding="utf-8"), SAMPLE_PATH.name)

    result = run_offline_demo(document)

    assert result.prd_assessment["verdict"] == VERDICTS["rescope"]
    assert len(result.prd_assessment["findings"]) == 8
    assert any("no Gemini API request" in warning for warning in result.warnings)


def test_offline_demo_rejects_modified_sample(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_DEMO", True)
    document = parse_text("# QuickCart Checkout Refresh\nDifferent content", "modified.txt")

    try:
        run_offline_demo(document)
    except ValueError as exc:
        assert "only supports the included" in str(exc)
    else:
        raise AssertionError("Offline demo must reject PRDs other than the included sample.")


def test_prd_report_includes_assessment_and_traceability():
    result = AnalysisResult(mode="prd", filename="sample.txt", prd_assessment={
        "verdict": VERDICTS["refine"],
        "score": 3.2,
        "summary": "Evidence summary.",
        "section_scores": {"scope_control": 3},
        "features": [{
            "feature_quote": "Save a card.",
            "user_pain_quote": "Checkout takes too long.",
            "business_objective_quote": "Increase completion.",
            "value": "medium",
            "assessment": "Partially aligned.",
        }],
        "findings": [],
        "warnings": [],
    })

    report = DocxDocument(io.BytesIO(build_report_docx(result)))
    content = "\n".join(paragraph.text for paragraph in report.paragraphs)
    content += "\n" + "\n".join(cell.text for table in report.tables for row in table.rows for cell in row.cells)

    assert "PRD readiness assessment" in content
    assert "Needs Product Refinement" in content
    assert "Feature-to-value traceability" in content
    assert "Checkout takes too long." in content
