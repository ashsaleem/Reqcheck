"""Streamlit screens for the Use Case Checker (diagram, written specifications, consistency)."""
from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from . import config
from .checkers import uc_ai
from .checkers.uc_diagram import DiagramError, MODEL_TEMPLATE, extract_model, model_from_dict
from .checkers.uc_spec import check_consistency, parse_specs, validate_specs
from .checkers.uml_rules import validate_model
from .llm import GeminiClient, LLMError
from .parsers import ParseError, parse_document, parse_text
from .reporting_uc import STATUS_LABEL, STATUS_ORDER, build_uc_report, finding_rows, status_counts
from .uc_tables import ACTOR_KINDS, BEHAVIOR, REL_TYPES, frames_to_model, model_to_frames
from .usecase_model import UseCaseModel

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ss = st.session_state
_DEFAULTS = {"uc_model": None, "uc_model_warnings": [], "uc_diagram_findings": None, "uc_specs": None,
             "uc_spec_findings": None, "uc_consistency": None, "uc_ai_diagram": [], "uc_ai_spec": []}


def _init_state() -> None:
    """Must run on EVERY script run: module-level code only runs once per server process, not per session."""
    for key, default in _DEFAULTS.items():
        ss.setdefault(key, list(default) if isinstance(default, list) else default)


def _llm() -> GeminiClient:
    return GeminiClient(config.get_api_key(), config.DEFAULT_MODEL)


def show_findings(findings, key: str) -> None:
    counts = status_counts(findings)
    cols = st.columns(4)
    for col, s in zip(cols, STATUS_ORDER):
        col.metric(STATUS_LABEL[s], counts[s])
    chosen = st.multiselect("Show statuses", [STATUS_LABEL[s] for s in STATUS_ORDER],
                            default=[STATUS_LABEL[s] for s in STATUS_ORDER if s != "pass"], key=f"flt_{key}")
    rows = [r for r in finding_rows(findings) if r["Status"] in chosen]
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True)
    else:
        st.success("Nothing to show for the selected statuses.")


def diagram_tab() -> None:
    st.subheader("Use case diagram")
    st.write("1. Provide the diagram  →  2. check/correct the model that was read  →  3. run the checks.")
    src = st.radio("Input", ["Upload image / PDF (read by AI)", "Upload or paste structured JSON", "Start from the example"],
                   horizontal=True, key="uc_src")
    if src.startswith("Upload image"):
        up = st.file_uploader("PNG, JPG or PDF", type=["png", "jpg", "jpeg", "pdf"], key="uc_img")
        if st.button("Read diagram with AI", disabled=up is None, type="primary"):
            try:
                with st.spinner("Reading the diagram..."):
                    model, warns = extract_model(_llm(), up.getvalue(), up.name)
                ss.uc_model, ss.uc_model_warnings, ss.uc_diagram_findings = model, warns, None
            except (DiagramError, LLMError) as exc:
                st.error(str(exc))
    elif src.startswith("Upload or paste"):
        up = st.file_uploader("JSON file", type=["json"], key="uc_json")
        text = st.text_area("...or paste JSON", height=120, key="uc_json_text")
        if st.button("Load model", type="primary"):
            raw = up.getvalue().decode("utf-8", "replace") if up else text
            try:
                model, warns = model_from_dict(json.loads(raw))
                ss.uc_model, ss.uc_model_warnings, ss.uc_diagram_findings = model, warns, None
            except (json.JSONDecodeError, DiagramError) as exc:
                st.error(f"Invalid model: {exc}")
        st.download_button("Download JSON template", MODEL_TEMPLATE, "usecase_model_template.json", "application/json")
    else:
        if st.button("Load example", type="primary"):
            ss.uc_model, ss.uc_model_warnings = model_from_dict(json.loads(MODEL_TEMPLATE))[0], []
            ss.uc_diagram_findings = None

    model: UseCaseModel | None = ss.uc_model
    if model is None:
        st.info("No diagram loaded yet.")
        return
    for w in ss.uc_model_warnings:
        st.warning(w)
    for lim in model.limitations:
        st.error(f"Limitation: {lim}")

    st.markdown("**Model to be checked** (edit anything that was read wrongly; set *Base use case* for every include/extend)")
    c1, c2 = st.columns([3, 1])
    name = c1.text_input("System boundary name", model.system_name, key="uc_sysname")
    boundary = c2.checkbox("Boundary drawn", model.has_boundary, key="uc_boundary")
    actors, ucs, rels = model_to_frames(model)
    names = [""] + [a.name for a in model.actors] + [u.name for u in model.use_cases]
    t1, t2 = st.columns(2)
    actors_e = t1.data_editor(actors, num_rows="dynamic", key="uc_ed_actors", use_container_width=True,
                              column_config={"Kind": st.column_config.SelectboxColumn(options=ACTOR_KINDS)})
    ucs_e = t2.data_editor(ucs, num_rows="dynamic", key="uc_ed_ucs", use_container_width=True)
    rels_e = st.data_editor(rels, num_rows="dynamic", key="uc_ed_rels", use_container_width=True, column_config={
        "Type": st.column_config.SelectboxColumn(options=REL_TYPES),
        "From (arrow tail)": st.column_config.SelectboxColumn(options=names),
        "To (arrow head)": st.column_config.SelectboxColumn(options=names),
        "Base use case": st.column_config.SelectboxColumn(options=names),
        "Behaviour": st.column_config.SelectboxColumn(options=BEHAVIOR)})
    st.caption("Arrow convention: include = including → included · extend = extending → base · generalization = child → parent.")

    if st.button("Run diagram checks", type="primary"):
        confirmed = frames_to_model(name, boundary, actors_e, ucs_e, rels_e, model.limitations, model.source)
        ss.uc_model = confirmed
        ss.uc_diagram_findings = validate_model(confirmed)
        ss.uc_ai_diagram = []
    if ss.uc_diagram_findings is not None:
        st.divider()
        st.subheader("Diagram quality report")
        if st.button("Add AI semantic review (needs Gemini)"):
            try:
                with st.spinner("AI is reviewing the model..."):
                    ss.uc_ai_diagram = uc_ai.review_model(_llm(), ss.uc_model)
            except LLMError as exc:
                st.error(str(exc))
        allf = ss.uc_diagram_findings + ss.uc_ai_diagram
        show_findings(allf, "diagram")
        st.caption("Method column: Rule-based = deterministic; AI-based = needs your judgement. "
                   "'Needs Review' is never a pass.")
        st.download_button("Download diagram report (.docx)",
                           build_uc_report("Use Case Diagram Quality Report", allf, ss.uc_model_warnings, ss.uc_model), "usecase_diagram_report.docx", DOCX)


def spec_tab() -> None:
    st.subheader("Written use case specifications")
    up = st.file_uploader("Word, PDF or text file", type=["docx", "pdf", "txt", "md"], key="uc_spec_file")
    text = st.text_area("...or paste the specification(s)", height=160, key="uc_spec_text",
                        placeholder="Use Case ID: UC-01\nUse Case Name: Place Order\nPrimary Actor: ...")
    if st.button("Parse and check", type="primary", disabled=up is None and not text.strip()):
        try:
            doc = parse_document(up.getvalue(), up.name) if up else parse_text(text, "pasted")
            specs = parse_specs(doc)
            ss.uc_specs = specs
            ss.uc_spec_findings = validate_specs(specs) if specs else []
            ss.uc_ai_spec = []
            if not specs:
                st.error("No use case fields were recognised. Use labels such as 'Use Case ID:', 'Primary Actor:', "
                         "'Main Success Scenario:' (or a two-column table).")
        except ParseError as exc:
            st.error(str(exc))
    specs = ss.uc_specs
    if not specs:
        return
    st.success(f"{len(specs)} use case specification(s) found.")
    with st.expander("What was understood from your document (check the parser read it correctly)"):
        for s in specs:
            st.markdown(f"**{s.label}** — primary actor: {s.primary_actor or '—'}; secondary: {', '.join(s.secondary_actors) or '—'}; "
                        f"{len(s.main_flow)} main steps, {len(s.alt_flows)} alternative, {len(s.exception_flows)} exception flows")
    if st.button("Add AI semantic review (needs Gemini)", key="uc_ai_spec_btn"):
        try:
            with st.spinner("AI is reviewing the specifications..."):
                ss.uc_ai_spec = [f for s in specs for f in uc_ai.review_spec(_llm(), s)]
        except LLMError as exc:
            st.error(str(exc))
    allf = (ss.uc_spec_findings or []) + (ss.uc_ai_spec or [])
    st.subheader("Written use case quality report")
    show_findings(allf, "spec")
    st.download_button("Download specification report (.docx)",
                       build_uc_report("Written Use Case Specification Quality Report", allf, []), "usecase_spec_report.docx", DOCX)


def consistency_tab() -> None:
    st.subheader("Diagram ↔ specification consistency")
    if ss.uc_model is None or not ss.uc_specs:
        st.info("Load a diagram (confirmed model) and parse written specifications first.")
        return
    if st.button("Compare diagram and specifications", type="primary"):
        ss.uc_consistency = check_consistency(ss.uc_model, ss.uc_specs)
    if ss.uc_consistency is not None:
        if not ss.uc_consistency:
            st.success("Diagram and specifications agree on names, actors and include/extend.")
        else:
            show_findings(ss.uc_consistency, "cons")
        st.download_button("Download consistency report (.docx)",
                           build_uc_report("Diagram / Specification Consistency Report", ss.uc_consistency, [], ss.uc_model),
                           "usecase_consistency_report.docx", DOCX)


def render() -> None:
    _init_state()
    st.title("Use Case Checker")
    st.caption("Checks use case diagrams (UML conventions, Verb + Noun naming, include/extend direction) and written specifications.")
    t1, t2, t3 = st.tabs(["Use Case Diagram Checker", "Use Case Specification Checker", "Diagram ↔ Spec consistency"])
    with t1:
        diagram_tab()
    with t2:
        spec_tab()
    with t3:
        consistency_tab()
