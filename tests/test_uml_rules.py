"""UML use-case rule engine tests (UCD-*). Positive and negative cases; all deterministic, no AI."""
import pytest

from reqcheck.checkers.uml_rules import check_use_case_name, problems, validate_model
from reqcheck.usecase_model import Actor, Relationship, UseCase, UseCaseModel


def model(actors=(), ucs=(), rels=(), **kw):
    return UseCaseModel(system_name=kw.pop("system_name", "Shop"), actors=list(actors),
                        use_cases=[UseCase(id=i, name=n, **extra) for i, n, extra in
                                   [(u + ({},))[:3] if len(u) == 2 else u for u in ucs]],
                        relationships=list(rels), **kw)


def rule_status(findings):
    return {(f.rule_id, f.status) for f in findings}


# -------------------------------------------------------------- naming (UCD-U01/U02/U04)
@pytest.mark.parametrize("name", ["Register User", "Submit Application", "Generate Report",
                                  "Update Profile", "Verify Payment"])
def test_good_verb_noun_names_pass(name):
    assert check_use_case_name(name)[0] == "pass"


@pytest.mark.parametrize("name", ["User Registration", "Application", "Report", "Payment", "Login"])
def test_noun_only_names_fail(name):
    assert check_use_case_name(name)[0] == "fail"


def test_vague_verbs_warn_but_do_not_fail():
    for name in ("Manage Inventory", "Handle Payment", "Process Order"):
        status, why, suggestion = check_use_case_name(name)
        assert status == "warning", name
        assert "vague" in why


def test_profile_management_flagged_for_review_not_failed():
    assert check_use_case_name("Profile Management")[0] == "needs_review"


def test_compound_goal_warns():
    assert check_use_case_name("Register and Pay")[0] == "warning"


def test_unknown_first_word_needs_review_not_pass():
    assert check_use_case_name("Frobnicate Widget")[0] == "needs_review"      # shape check cannot prove a verb


def test_verb_without_noun_fails():
    assert check_use_case_name("Register")[0] == "fail"


# -------------------------------------------------------------- duplicates
def test_duplicate_use_case_names_fail():
    m = model(ucs=[("U1", "Register User"), ("U2", "register  user")])
    assert ("UCD-U03", "fail") in rule_status(validate_model(m))


def test_distinct_names_not_flagged_duplicate():
    m = model(ucs=[("U1", "Register User"), ("U2", "Cancel Order")])
    assert not any(f.rule_id == "UCD-U03" for f in validate_model(m))


# -------------------------------------------------------------- associations
def base_model(rels, extra_ucs=()):
    return model(actors=[Actor("A1", "Customer")],
                 ucs=[("U1", "Place Order"), ("U2", "Verify Payment"), ("U3", "Apply Coupon"), *extra_ucs],
                 rels=rels)


def test_actor_association_passes():
    m = base_model([Relationship("R1", "association", "A1", "U1")])
    assert ("UCD-R01", "pass") in rule_status(validate_model(m))


def test_association_between_use_cases_warns():
    m = base_model([Relationship("R1", "association", "U1", "U2")])
    assert ("UCD-R01", "warning") in rule_status(validate_model(m))


# -------------------------------------------------------------- include / extend direction
def test_correct_include_direction_passes():
    m = base_model([Relationship("R1", "include", "U1", "U2", base="U1", behavior="mandatory")])
    assert ("UCD-R02", "pass") in rule_status(validate_model(m))


def test_reversed_include_fails():
    m = base_model([Relationship("R1", "include", "U2", "U1", base="U1")])    # arrow drawn included->including
    assert ("UCD-R02", "fail") in rule_status(validate_model(m))


def test_correct_extend_direction_passes():
    m = base_model([Relationship("R1", "extend", "U3", "U1", base="U1", condition="customer has a coupon")])
    s = rule_status(validate_model(m))
    assert ("UCD-R03", "pass") in s and ("UCD-R05", "warning") not in s


def test_reversed_extend_fails():
    m = base_model([Relationship("R1", "extend", "U1", "U3", base="U1", condition="x")])
    assert ("UCD-R03", "fail") in rule_status(validate_model(m))


def test_direction_not_guessed_when_base_unconfirmed():
    m = base_model([Relationship("R1", "include", "U1", "U2")])
    findings = validate_model(m)
    f = next(f for f in findings if f.rule_id == "UCD-R02")
    assert f.status == "needs_review" and f.review_required       # never silently passes


def test_include_used_for_optional_behaviour_fails():
    m = base_model([Relationship("R1", "include", "U1", "U3", base="U1", behavior="optional")])
    assert ("UCD-R04", "fail") in rule_status(validate_model(m))


def test_extend_used_for_mandatory_behaviour_fails():
    m = base_model([Relationship("R1", "extend", "U3", "U1", base="U1", behavior="mandatory", condition="c")])
    assert ("UCD-R04", "fail") in rule_status(validate_model(m))


def test_extend_without_condition_warns():
    m = base_model([Relationship("R1", "extend", "U3", "U1", base="U1")])
    assert ("UCD-R05", "warning") in rule_status(validate_model(m))


def test_include_with_actor_is_invalid():
    m = base_model([Relationship("R1", "include", "A1", "U1")])
    assert ("UCD-R07", "fail") in rule_status(validate_model(m))


def test_include_cycle_detected():
    m = base_model([Relationship("R1", "include", "U1", "U2", base="U1"),
                    Relationship("R2", "include", "U2", "U1", base="U2")])
    assert ("UCD-R08", "fail") in rule_status(validate_model(m))


def test_unreadable_connection_is_reported_not_guessed():
    m = base_model([Relationship("R1", "include", "U1", "U2", unclear=True)])
    f = next(f for f in validate_model(m) if f.rule_id == "UCD-Q02")
    assert f.status == "needs_review"


# -------------------------------------------------------------- generalization
def test_valid_actor_generalization_passes():
    m = model(actors=[Actor("A1", "Customer"), Actor("A2", "Premium Customer")], ucs=[("U1", "Place Order")],
              rels=[Relationship("R1", "generalization", "A2", "A1"), Relationship("R2", "association", "A1", "U1")])
    assert ("UCD-A03", "pass") in rule_status(validate_model(m))


def test_generalization_between_actor_and_use_case_fails():
    m = model(actors=[Actor("A1", "Customer")], ucs=[("U1", "Place Order")],
              rels=[Relationship("R1", "generalization", "U1", "A1")])
    assert ("UCD-R06", "fail") in rule_status(validate_model(m))


def test_generalization_cycle_detected():
    m = model(actors=[Actor("A1", "Customer"), Actor("A2", "Premium Customer")], ucs=[("U1", "Place Order")],
              rels=[Relationship("R1", "generalization", "A2", "A1"), Relationship("R2", "generalization", "A1", "A2")])
    assert ("UCD-R06", "fail") in rule_status(validate_model(m))


# -------------------------------------------------------------- boundary & actors
def test_missing_boundary_fails_and_named_boundary_passes():
    assert ("UCD-B01", "fail") in rule_status(validate_model(model(ucs=[("U1", "Place Order")], has_boundary=False)))
    assert ("UCD-B01", "pass") in rule_status(validate_model(model(ucs=[("U1", "Place Order")])))
    assert ("UCD-B01", "fail") in rule_status(validate_model(model(ucs=[("U1", "Place Order")], system_name=" ")))


def test_use_case_outside_boundary_and_actor_inside_boundary_fail():
    m = model(actors=[Actor("A1", "Customer", inside_boundary=True)],
              ucs=[("U1", "Place Order", {"inside_boundary": False})])
    assert len([f for f in validate_model(m) if f.rule_id == "UCD-B02"]) == 2


def test_internal_component_as_actor_fails():
    m = model(actors=[Actor("A1", "Database", kind="internal_component")], ucs=[("U1", "Place Order")])
    assert ("UCD-A02", "fail") in rule_status(validate_model(m))


def test_external_system_actor_passes():
    m = model(actors=[Actor("A1", "Payment Gateway", kind="external_system")], ucs=[("U1", "Verify Payment")])
    assert ("UCD-A02", "pass") in rule_status(validate_model(m))


def test_use_case_drawn_as_actor_is_flagged():
    m = model(actors=[Actor("A1", "Generate Report")], ucs=[("U1", "Place Order")])
    assert ("UCD-A02", "warning") in rule_status(validate_model(m))


def test_unconnected_elements_need_review_not_fail():
    m = model(actors=[Actor("A1", "Customer")], ucs=[("U1", "Place Order")])
    found = [f for f in validate_model(m) if f.rule_id == "UCD-Q01"]
    assert len(found) == 2 and all(f.status == "needs_review" for f in found)


def test_low_resolution_limitation_is_reported():
    m = model(ucs=[("U1", "Place Order")], limitations=["image is 120x80 px; text is unreadable"])
    assert ("UCD-Q03", "needs_review") in rule_status(validate_model(m))


# -------------------------------------------------------------- a fully correct diagram
def test_clean_diagram_has_no_failures():
    m = model(actors=[Actor("A1", "Customer"), Actor("A2", "Payment Gateway", kind="external_system")],
              ucs=[("U1", "Place Order"), ("U2", "Verify Payment"), ("U3", "Apply Coupon")],
              rels=[Relationship("R1", "association", "A1", "U1"),
                    Relationship("R2", "association", "A2", "U2"),
                    Relationship("R3", "include", "U1", "U2", base="U1", behavior="mandatory"),
                    Relationship("R4", "extend", "U3", "U1", base="U1", behavior="optional", condition="has coupon")])
    assert [f for f in problems(validate_model(m)) if f.status == "fail"] == []
