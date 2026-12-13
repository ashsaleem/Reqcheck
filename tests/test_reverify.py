"""Regression tests for audit defect D1: 'resolved' must mean the corrected content satisfies the rule."""
from reqcheck.models import AnalysisResult, Change, Finding, Requirement
from reqcheck.verifier import compare_results


def before_result(new_text, category="ambiguous", detected_by="rule"):
    req = Requirement(id="R1", text="The system shall respond quickly.", block_id="B1")
    f = Finding(id="F1", category=category, explanation="vague", requirement_id="R1", change_id="C1",
                detected_by=detected_by)
    c = Change(id="C1", action="rewrite", requirement_id="R1", original_text="quickly", new_text=new_text,
               status="accepted", finding_ids=["F1"])
    return AnalysisResult(requirements=[req], findings=[f], changes=[c])


LOG = [{"change_id": "C1", "status": "applied"}]


def test_applied_change_that_still_violates_is_NOT_resolved():
    before = before_result("in a timely manner")
    after = AnalysisResult(
        requirements=[Requirement(id="R1", text="The system shall respond in a timely manner.")],
        findings=[Finding(id="F9", category="ambiguous", requirement_id="R1", explanation="still vague")])
    r = compare_results(before, after, LOG)
    assert (len(r["resolved"]), len(r["remaining"])) == (0, 1)


def test_rule_still_failing_is_caught_even_if_reanalysis_misses_it():
    before = before_result("in a timely manner")                 # 'timely' is on the vague list, no number
    after = AnalysisResult(requirements=[Requirement(id="R1", text="The system shall respond in a timely manner.")])
    r = compare_results(before, after, LOG)
    assert len(r["remaining"]) == 1 and len(r["resolved"]) == 0


def test_genuine_fix_is_resolved_and_attributed():
    before = before_result("within 3 seconds")
    after = AnalysisResult(requirements=[Requirement(id="R1", text="The system shall respond within 3 seconds.")])
    r = compare_results(before, after, LOG)
    assert len(r["resolved"]) == 1 and r["resolved_by"] == {"F1": "C1"}


def test_accepted_but_not_applied_change_does_not_resolve():
    before = before_result("within 3 seconds")
    after = AnalysisResult(findings=[Finding(id="F9", category="ambiguous", requirement_id="R1", explanation="same")],
                           requirements=[Requirement(id="R1", text="The system shall respond quickly.")])
    r = compare_results(before, after, [{"change_id": "C1", "status": "failed"}])
    assert len(r["remaining"]) == 1 and len(r["resolved"]) == 0


def test_removed_duplicate_is_resolved():
    req = Requirement(id="R2", text="The system shall log in users.", block_id="B2")
    f = Finding(id="F1", category="duplicate", requirement_id="R2", change_id="C1")
    c = Change(id="C1", action="remove", requirement_id="R2", original_text=req.text, status="accepted")
    r = compare_results(AnalysisResult(requirements=[req], findings=[f], changes=[c]), AnalysisResult(), LOG)
    assert len(r["resolved"]) == 1


def test_new_problem_introduced_by_correction_is_reported():
    before = before_result("within 3 seconds")
    after = AnalysisResult(requirements=[Requirement(id="R1", text="The system shall respond within 3 seconds.")],
                           findings=[Finding(id="F5", category="untestable", requirement_id="R1", explanation="new")])
    r = compare_results(before, after, LOG)
    assert len(r["new"]) == 1 and len(r["resolved"]) == 1
