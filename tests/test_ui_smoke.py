"""Streamlit smoke tests: the pages must run without exceptions and show the Use Case Checker."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

from reqcheck.uc_tables import frames_to_model, model_to_frames
from reqcheck.checkers.uc_diagram import MODEL_TEMPLATE, model_from_dict
from reqcheck.checkers.uml_rules import validate_model
import json


def app():
    return AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=30)


def test_default_page_runs_without_exception():
    at = app().run()
    assert not at.exception


def test_use_case_page_loads_example_and_runs_checks():
    at = app().run()
    at.sidebar.radio[0].set_value("Use case checker").run()
    assert not at.exception and any("Use Case Checker" in t.value for t in at.title)
    at.radio(key="uc_src").set_value("Start from the example").run()
    next(b for b in at.button if b.label == "Load example").click().run()
    assert not at.exception
    next(b for b in at.button if b.label == "Run diagram checks").click().run()
    assert not at.exception
    assert at.session_state["uc_diagram_findings"], "findings should be stored"
    assert any(m.label == "Fail" for m in at.metric)


def test_spec_tab_parses_pasted_text_and_reports():
    from pathlib import Path
    text = (Path(__file__).parent / "fixtures" / "bad_spec.txt").read_text()
    at = app().run()
    at.sidebar.radio[0].set_value("Use case checker").run()
    at.text_area(key="uc_spec_text").set_value(text).run()
    next(b for b in at.button if b.label == "Parse and check").click().run()
    assert not at.exception
    assert len(at.session_state["uc_specs"]) == 1
    assert any(f.status == "fail" for f in at.session_state["uc_spec_findings"])


def test_table_round_trip_keeps_model_and_findings():
    model, _ = model_from_dict(json.loads(MODEL_TEMPLATE))
    a, u, r = model_to_frames(model)
    back = frames_to_model(model.system_name, True, a, u, r)
    assert [(x.type, x.base) for x in back.relationships] == [(x.type, x.base) for x in model.relationships]
    assert [f.status == "fail" for f in validate_model(back)].count(True) == 0
