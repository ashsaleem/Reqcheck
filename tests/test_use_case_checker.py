"""Written use-case spec checker, diagram loading/extraction (fake vision LLM), diagram<->spec consistency, AI review guards."""
import io
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument
from PIL import Image

from reqcheck.checkers import uc_ai
from reqcheck.checkers.uc_diagram import DiagramError, MODEL_TEMPLATE, extract_model, load_images, model_from_dict
from reqcheck.checkers.uc_spec import check_consistency, parse_specs, validate_spec, validate_specs
from reqcheck.checkers.uml_rules import validate_model
from reqcheck.parsers import parse_document, parse_text
import json

FIX = Path(__file__).parent / "fixtures"


def specs_from(name):
    return parse_specs(parse_text((FIX / name).read_text(), name))


def failing(findings):
    return {(f.rule_id, f.element.split(" / ")[-1]) for f in findings if f.status == "fail"}


def rules(findings, status=None):
    return {f.rule_id for f in findings if status is None or f.status == status}


# ------------------------------------------------------------------ parsing
def test_two_specs_parsed_with_all_fields():
    specs = specs_from("good_spec.txt")
    assert [s.id for s in specs] == ["UC-01", "UC-02"]
    uc1 = specs[0]
    assert uc1.primary_actor == "Customer" and uc1.secondary_actors == ["Payment Gateway"]
    assert len(uc1.main_flow) == 5 and uc1.alt_flows[0].num == "4a" and uc1.exception_flows[0].num == "2a"
    assert len(uc1.preconditions) == 2 and len(uc1.postconditions) == 2 and uc1.trigger


def test_table_layout_docx_is_parsed():
    d = DocxDocument()
    t = d.add_table(rows=0, cols=2)
    for k, v in [("Use Case ID", "UC-9"), ("Use Case Name", "Cancel Order"), ("Primary Actor", "Customer"),
                 ("Description", "Customer cancels an order."), ("Trigger", "Customer selects cancel."),
                 ("Postconditions", "The order is cancelled.")]:
        r = t.add_row().cells
        r[0].text, r[1].text = k, v
    buf = io.BytesIO()
    d.save(buf)
    spec = parse_specs(parse_document(buf.getvalue(), "t.docx"))[0]
    assert (spec.id, spec.name, spec.primary_actor) == ("UC-9", "Cancel Order", "Customer")


# ------------------------------------------------------------------ positive
def test_good_spec_has_no_failures():
    findings = validate_specs(specs_from("good_spec.txt"))
    assert [f for f in findings if f.status == "fail"] == []
    assert not [f for f in findings if f.status == "warning" and f.rule_id.startswith(("UCS-M", "UCS-A", "UCS-P"))]


# ------------------------------------------------------------------ negative (bad spec)
@pytest.fixture(scope="module")
def bad():
    return validate_specs(specs_from("bad_spec.txt"))


def test_missing_trigger_detected(bad):
    assert ("UCS-F06", "Trigger") in failing(bad)


def test_noun_name_detected(bad):
    assert any(f.rule_id == "UCS-N01" and f.status == "fail" for f in bad)


def test_numbering_gap_detected(bad):
    assert any(f.rule_id == "UCS-M01" and f.status == "fail" for f in bad)


def test_ui_detail_and_multi_action_step_detected(bad):
    assert "UCS-M04" in rules(bad, "warning") and any("more than one action" in f.explanation for f in bad)


def test_alt_flow_pointing_to_missing_step_fails(bad):
    assert sum(1 for f in bad if f.rule_id == "UCS-A01" and f.status == "fail") == 2


def test_alt_flow_without_condition_response_return_is_warned(bad):
    msgs = " ".join(f.explanation for f in bad if f.rule_id == "UCS-A02")
    assert "No condition" in msgs and "No system response" in msgs and "resumes" in msgs


def test_action_style_pre_and_postconditions_warned(bad):
    assert {"UCS-P01", "UCS-P02"} <= rules(bad, "warning")


def test_primary_actor_missing_from_flow_is_warned(bad):
    assert any(f.rule_id == "UCS-C01" and "primary actor" in f.explanation.lower() for f in bad)


def test_duplicate_ids_detected():
    specs = specs_from("good_spec.txt")
    specs[1].id = specs[0].id
    assert any(f.rule_id == "UCS-F01" and f.status == "fail" for f in validate_specs(specs))


def test_no_alt_or_exception_flows_is_needs_review_not_fail():
    spec = specs_from("good_spec.txt")[1]
    st = {f.rule_id: f.status for f in validate_spec(spec)}
    assert st["UCS-F09"] == "needs_review" and st["UCS-F10"] == "needs_review"


# ------------------------------------------------------------------ diagram <-> spec
def model():
    m, w = model_from_dict(json.loads(MODEL_TEMPLATE))
    assert w == []
    return m


def test_consistent_diagram_and_spec_have_no_failures():
    f = check_consistency(model(), specs_from("good_spec.txt"))
    assert [x for x in f if x.status == "fail"] == []


def test_spec_without_diagram_use_case_fails():
    specs = specs_from("good_spec.txt")
    specs[1].name = "Audit Ledger"
    assert any(f.rule_id == "UCS-C02" and f.status == "fail" for f in check_consistency(model(), specs))


def test_unknown_actor_in_spec_fails():
    specs = specs_from("good_spec.txt")
    specs[0].primary_actor = "Warehouse Clerk"
    assert any(f.rule_id == "UCS-C03" and f.status == "fail" for f in check_consistency(model(), specs))


def test_actor_not_associated_in_diagram_fails():
    m = model()
    m.relationships = [r for r in m.relationships if not (r.type == "association" and r.source == "A1")]
    assert any(f.rule_id == "UCS-C02" and "association" in f.explanation for f in check_consistency(m, specs_from("good_spec.txt")))


def test_diagram_use_case_without_spec_is_needs_review():
    f = check_consistency(model(), specs_from("good_spec.txt"))
    assert any(x.status == "needs_review" and "Apply Coupon" in x.evidence_quote for x in f)


def test_include_not_mentioned_in_flow_is_warned():
    specs = specs_from("good_spec.txt")
    for s in specs[0].main_flow:
        s.text = s.text.replace("verifies payment", "checks the card")
    assert any(f.rule_id == "UCS-C02" and "include" in f.explanation.lower() for f in check_consistency(model(), specs))


# ------------------------------------------------------------------ model validation / images
def test_template_model_is_clean():
    assert [f for f in validate_model(model()) if f.status == "fail"] == []


def test_invalid_model_items_dropped_and_reported():
    m, w = model_from_dict({"actors": [{"id": "A1", "name": ""}, {"id": "A1", "name": "X"}, {"id": "A1", "name": "Y"}],
                            "use_cases": [{"id": "U1", "name": "Place Order"}],
                            "relationships": [{"type": "teleport", "source": "A1", "target": "U1"},
                                              {"type": "association", "source": "A1", "target": "U9"}]})
    assert len(m.actors) == 1 and len(w) >= 3
    assert any(f.rule_id == "UCD-R09" and f.status == "fail" for f in validate_model(m))      # dangling end is reported


def png(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, "PNG")
    return buf.getvalue()


def test_low_resolution_image_is_refused_not_guessed():
    class Boom:
        def generate_vision_json(self, *a):
            raise AssertionError("the model must not be called for an unreadable image")
    m, w = extract_model(Boom(), png(120, 80), "d.png")
    assert m.limitations and any(f.rule_id == "UCD-Q03" for f in validate_model(m))


def test_unsupported_format_rejected():
    with pytest.raises(DiagramError):
        load_images(b"x", "d.gif")


def test_pdf_pages_are_rendered():
    pdf = pymupdf.open()
    pdf.new_page(width=600, height=800)
    imgs, lim = load_images(pdf.tobytes(), "d.pdf")
    assert len(imgs) == 1 and lim == []


class FakeVision:
    def __init__(self, reply):
        self.reply, self.seen = reply, None

    def generate_vision_json(self, system, prompt, images):
        self.seen = images
        return self.reply


def test_image_extraction_returns_validated_model_with_review_warning():
    reply = json.loads(MODEL_TEMPLATE)
    reply["relationships"][2]["unclear"] = True
    m, w = extract_model(FakeVision(reply), png(800, 600), "d.png")
    assert m.source == "image-extracted" and len(m.use_cases) == 3
    assert any("check actors" in x for x in w)
    assert any(f.rule_id == "UCD-Q02" and f.status == "needs_review" for f in validate_model(m))


# ------------------------------------------------------------------ AI review guards
class FakeText:
    def __init__(self, reply):
        self.reply = reply

    def generate_json(self, system, prompt):
        return self.reply


def test_ai_concerns_are_labelled_and_invented_elements_dropped():
    reply = {"concerns": [
        {"rule": "UCD-U05", "element": "Apply Coupon", "explanation": "Reads like a step, not a goal.", "severity": "low"},
        {"rule": "UCD-U05", "element": "Teleport Cat", "explanation": "invented", "severity": "high"}]}
    f = uc_ai.review_model(FakeText(reply), model())
    assert len(f) == 1 and f[0].method == "ai" and f[0].review_required and f[0].status == "needs_review"


def test_ai_review_of_spec_is_never_a_pass():
    spec = specs_from("good_spec.txt")[0]
    reply = {"concerns": [{"rule": "UCS-M03", "element": "Step 3", "explanation": "Missing decision.", "severity": "medium"}]}
    f = uc_ai.review_spec(FakeText(reply), spec)
    assert f and all(x.status == "needs_review" and x.method == "ai" for x in f)
