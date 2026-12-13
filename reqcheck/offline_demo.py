"""Reproducible, offline PRD assessment demo using the included flawed sample."""
from __future__ import annotations

import re

from . import config, prompts
from .models import AnalysisResult, Document
from .prd_assessor import PRDAssessmentAgent, SCORE_DIMENSIONS


def _block_ref(numbered_text: str, quote: str) -> list[str]:
    for line in numbered_text.splitlines():
        match = re.match(r"^\[(B\d+)\]\s+(.*)$", line)
        if match and quote in match.group(2):
            return [match.group(1)]
    return []


class _SampleAssessmentModel:
    def generate_json(self, system, prompt):
        if "TASK: ASSESS_PRD_READINESS" not in prompt:
            raise ValueError("The offline PRD demo only supplies the PRD assessment response.")
        if "QuickCart Checkout Refresh" not in prompt:
            raise ValueError("Offline demo mode only supports sample_docs/flawed_prd_assessment.txt.")

        numbered_text = prompt.split("PRD (each source line starts with a block id):\n", 1)[1]
        pain = "Mobile shoppers abandon checkout when their card is declined or their address is rejected."
        objective = "Product objective: Increase checkout completion and repeat purchases."
        feature_quotes = (
            "Add saved cards and one-click checkout.",
            "Add a social shopping feed.",
            "Add an AI-powered shopping assistant.",
        )
        return {
            "summary": (
                "The PRD names a real checkout pain and target customers, but offers anecdotal evidence only. "
                "The success KPI is a vanity proxy, acceptance criteria are subjective, and two features lack "
                "a demonstrated connection to the stated checkout objective."
            ),
            "section_scores": {
                "problem_clarity": 3,
                "market_fit_evidence": 1,
                "business_value": 2,
                "customer_alignment": 2,
                "structural_completeness": 2,
                "requirement_clarity": 1,
                "acceptance_criteria": 1,
                "metric_measurability": 1,
                "internal_consistency": 1,
                "scope_control": 1,
            },
            "features": [
                {
                    "feature_quote": feature_quotes[0],
                    "user_pain_quote": pain,
                    "business_objective_quote": objective,
                    "value": "medium",
                    "assessment": "Addresses the payment-failure pain, but the PRD needs a measurable acceptance criterion.",
                },
                {
                    "feature_quote": feature_quotes[1],
                    "user_pain_quote": "",
                    "business_objective_quote": objective,
                    "value": "low",
                    "assessment": "No user pain or checkout outcome justifies building a social feed in this MVP.",
                },
                {
                    "feature_quote": feature_quotes[2],
                    "user_pain_quote": "",
                    "business_objective_quote": objective,
                    "value": "unproven",
                    "assessment": "No customer need, business case, or testable outcome is stated for this feature.",
                },
            ],
            "findings": [
                {
                    "priority": "P0",
                    "category": "scope",
                    "title": "Out-of-scope boundaries are undefined",
                    "section": "Out-of-Scope",
                    "source_refs": _block_ref(numbered_text, "Out of scope: TBD."),
                    "evidence_quote": "Out of scope: TBD.",
                    "explanation": "The PRD leaves exclusions undecided, so MVP boundaries and change control are unclear.",
                    "recommendation": "Name what will not ship and identify which owner approves scope changes.",
                    "rewrite": "Out of scope: [TBD: features and user journeys explicitly excluded from this release].",
                },
                {
                    "priority": "P0",
                    "category": "validation",
                    "title": "Product-market fit is asserted, not evidenced",
                    "section": "Product Hypothesis",
                    "source_refs": _block_ref(numbered_text, "If checkout is seamless"),
                    "evidence_quote": "If checkout is seamless, customers will love the product and we will achieve product-market fit.",
                    "explanation": "A broad claim does not provide customer evidence, a falsifiable hypothesis, or a test for demand.",
                    "recommendation": "State the customer evidence, target segment, riskiest assumption, and experiment that could disprove it.",
                    "rewrite": "We believe [TBD: target segment] will [TBD: measurable behavior] because [TBD: customer evidence]. "
                                "We will test this with [TBD: experiment] and consider the hypothesis supported if [TBD: threshold].",
                },
                {
                    "priority": "P1",
                    "category": "metrics",
                    "title": "Daily active users do not measure checkout success",
                    "section": "Business Objective and Success Metrics",
                    "source_refs": _block_ref(numbered_text, "KPI: Increase daily active users."),
                    "evidence_quote": "KPI: Increase daily active users. Baseline, target, measurement window, and owner are TBD.",
                    "explanation": "The stated business objective is checkout completion and repeat purchases; daily active users can rise without either outcome.",
                    "recommendation": "Choose a primary checkout outcome metric and provide its baseline, target, window, and owner.",
                    "rewrite": "Primary KPI: [TBD: checkout outcome] from [TBD: baseline] to [TBD: target] by [TBD: date], "
                                "measured using [TBD: event/source] and owned by [TBD: role].",
                },
                {
                    "priority": "P1",
                    "category": "ambiguity",
                    "title": "The user story and acceptance criteria are not testable",
                    "section": "User Stories and Acceptance Criteria",
                    "source_refs": _block_ref(numbered_text, "As a customer, I want a seamless checkout"),
                    "evidence_quote": "As a customer, I want a seamless checkout so that I can finish quickly.",
                    "explanation": "“Customer,” “seamless,” and “quickly” do not define a persona, observable behavior, or pass/fail condition.",
                    "recommendation": "Specify the user, triggering condition, expected result, failure state, and measurable completion criterion.",
                    "rewrite": "As a [TBD: persona], when [TBD: checkout condition], I want [TBD: observable action] so that "
                                "[TBD: user outcome]. Acceptance: Given [TBD: state], when [TBD: action], then [TBD: measurable result].",
                },
                {
                    "priority": "P1",
                    "category": "scope",
                    "title": "MVP scope and two-week timeline conflict",
                    "section": "Rollout Plan",
                    "source_refs": _block_ref(numbered_text, "The MVP ships in two weeks"),
                    "evidence_quote": "The MVP ships in two weeks with saved cards, one-click checkout, a social shopping feed, and an AI-powered shopping assistant.",
                    "explanation": "The short timeline includes four substantial capabilities, two without demonstrated user value, and a global launch.",
                    "recommendation": "Prioritize a thin MVP tied to the checkout problem; estimate and phase the remaining features with engineering.",
                    "rewrite": "MVP: [TBD: smallest validated scope]. Rollout: [TBD: staged audience and milestones]. "
                                "Deferred features: [TBD: items with owners and revisit criteria].",
                },
                {
                    "priority": "P2",
                    "category": "edge_cases",
                    "title": "Failure journeys and edge cases are unspecified",
                    "section": "User Journeys and Edge Cases",
                    "source_refs": _block_ref(numbered_text, "## User Journeys and Edge Cases"),
                    "evidence_quote": "TBD.",
                    "explanation": "Payment failure and rejected addresses are named as user pain, but recovery behavior and alternate paths are not defined.",
                    "recommendation": "Map the successful and failed checkout journeys, including retry, correction, cancellation, and recovery states.",
                    "rewrite": "For [TBD: failure state], the product shall [TBD: user-visible recovery behavior] and preserve [TBD: user data/state].",
                },
                {
                    "priority": "P1",
                    "category": "risk",
                    "title": "The payment dependency has no owner or contingency",
                    "section": "Dependencies and Risks",
                    "source_refs": _block_ref(numbered_text, "Payment provider approval is pending."),
                    "evidence_quote": "Payment provider approval is pending. No owner, mitigation, or contingency is stated.",
                    "explanation": "A pending external approval can block the MVP, but the PRD does not assign an owner or define a fallback.",
                    "recommendation": "Assign a dependency owner, decision date, mitigation, and launch-blocking fallback.",
                    "rewrite": "Dependency: [TBD: provider approval]. Owner: [TBD: role]. Due: [TBD: date]. "
                                "If blocked: [TBD: fallback or scope reduction].",
                },
                {
                    "priority": "P2",
                    "category": "rollout",
                    "title": "The rollout has no staged release or rollback criteria",
                    "section": "Rollout Plan",
                    "source_refs": _block_ref(numbered_text, "Launch to all customers globally"),
                    "evidence_quote": "Launch to all customers globally on the same day.",
                    "explanation": "A simultaneous global launch provides no staged validation, monitoring gate, or rollback trigger.",
                    "recommendation": "Define rollout cohorts, health checks, go/no-go owners, and rollback thresholds.",
                    "rewrite": "Rollout: [TBD: cohort sequence]. Expand when [TBD: health metrics] meet [TBD: thresholds]. "
                                "Rollback owner: [TBD: role]; trigger: [TBD: condition].",
                },
            ],
        }


def run_offline_demo(prd: Document) -> AnalysisResult:
    if not config.OFFLINE_DEMO:
        raise RuntimeError("Enable REQCHECK_OFFLINE_DEMO to run the scripted offline demo.")
    sample_path = config.BASE_DIR / "sample_docs" / "flawed_prd_assessment.txt"
    expected_lines = [
        " ".join(line.split())
        for line in sample_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if prd.full_text.splitlines() != expected_lines:
        raise ValueError("Offline demo mode only supports the included flawed QuickCart sample PRD.")
    model = _SampleAssessmentModel()
    assessment = PRDAssessmentAgent(model).run(prd)
    if len(assessment["section_scores"]) != len(SCORE_DIMENSIONS):
        raise ValueError("Offline sample assessment did not return every score dimension.")
    return AnalysisResult(
        mode="prd",
        filename=prd.filename,
        reference_name="Offline scripted demonstration (not a live Gemini run)",
        prd_assessment=assessment,
        warnings=[
            "Offline scripted demonstration: fixed sample model output was used; no Gemini API request was made.",
            "The built-in checklist was not evaluated in this presentation mode.",
        ],
    )
