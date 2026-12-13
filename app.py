"""ReqCheck AI - Streamlit screen.

This file only draws the interface and calls the modules in reqcheck/.
Run it with:   streamlit run app.py
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from reqcheck import config, database
from reqcheck.alignment import AlignmentValidator
from reqcheck.analyzer import SRSAnalyzer
from reqcheck.exporter import CATEGORY_LABELS, build_improved_docx, build_report_docx
from reqcheck.llm import GeminiClient, LLMError
from reqcheck.parsers import ParseError, parse_document, parse_text, parse_verification_document
from reqcheck.prd_validator import PRDValidator
from reqcheck.reference import load_reference
from reqcheck.verifier import compare_results

st.set_page_config(page_title="ReqCheck AI", page_icon="✅", layout="wide")
database.init_db()

DECISIONS = {"Pending": "pending", "Accept": "accepted", "Reject": "rejected"}
STATUS_TO_LABEL = {v: k for k, v in DECISIONS.items()}

# ----------------------------------------------------------------- session
for key, default in {
    "result": None, "document": None, "file_bytes": b"", "reference_doc": None,
    "reference_text": "", "improved": None, "apply_log": [],
}.items():
    st.session_state.setdefault(key, default)


def label(category: str) -> str:
    return CATEGORY_LABELS.get(category, category.replace("_", " ").title())


def reset_outputs() -> None:
    st.session_state.improved = None
    st.session_state.apply_log = []
    for key in [k for k in st.session_state if k.startswith("dec_")]:
        del st.session_state[key]


# ----------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("ReqCheck AI")
    mode_label = st.radio("What do you want to check?",
                          ["SRS analysis", "PRD validation", "Requirement alignment", "Use case checker"])
    mode = {"SRS analysis": "srs", "PRD validation": "prd",
            "Requirement alignment": "alignment", "Use case checker": "usecase"}[mode_label]
    if config.OFFLINE_DEMO:
        st.caption("This offline demo uses fixed sample output; it does not contact Gemini.")
        st.warning(
            "OFFLINE DEMO: fixed sample output only. No Gemini request is made; "
            "this is not a live AI assessment."
        )
    else:
        st.caption("Your document text is sent to Google's Gemini API for analysis.")


if mode == "usecase":
    from reqcheck import ui_usecase
    ui_usecase.render()
    st.stop()


# ------------------------------------------------------------- analysis run
def run_analysis(upload, ref_file, ref_url, ref_text, pasted_text: str = "") -> None:
    if upload is not None:
        file_bytes = upload.getvalue()
        document = parse_document(file_bytes, upload.name)
    elif mode == "prd" and pasted_text.strip():
        file_bytes = pasted_text.encode("utf-8")
        document = parse_text(pasted_text, "pasted_prd.txt")
    else:
        raise ParseError("Upload a document or paste PRD text before analysing.")

    reference_doc, reference_name = None, ""
    if mode in ("prd", "alignment"):
        reference_doc, reference_name = load_reference(
            ref_file.getvalue() if ref_file else None, ref_file.name if ref_file else "", ref_url, ref_text)

    if mode == "prd" and config.OFFLINE_DEMO:
        from reqcheck.offline_demo import run_offline_demo
        result = run_offline_demo(document)
    else:
        llm = GeminiClient(config.get_api_key(), config.DEFAULT_MODEL)
        bar = st.progress(0.0, text="Starting...")

        def progress(fraction: float, message: str) -> None:
            bar.progress(min(max(fraction, 0.0), 1.0), text=message)

        if mode == "srs":
            result = SRSAnalyzer(llm, progress).run(document)
        elif mode == "prd":
            result = PRDValidator(llm, progress).run(document, reference_doc, reference_name)
        else:
            if reference_doc is None:
                raise ParseError("Requirement alignment needs a reference file, link, or pasted text.")
            result = AlignmentValidator(llm, progress).run(document, reference_doc, reference_name)
        bar.empty()

    reference_text = reference_doc.full_text if reference_doc else ""
    database.save_run(result, file_bytes, reference_text)
    reset_outputs()
    st.session_state.update(result=result, document=document, file_bytes=file_bytes,
                            reference_doc=reference_doc, reference_text=reference_text)


# -------------------------------------------------------------------- tabs
st.title("ReqCheck AI")
st.caption("AI-powered PRD and SRS analysis, improvement and verification")
tab_upload, tab_results, tab_review, tab_output, tab_history = st.tabs(
    ["1. Upload & analyse", "2. Results", "3. Review changes", "4. Document & report", "History"])

# ============================================================ 1. upload
with tab_upload:
    st.caption("Tip: re-uploading a document starts a fresh analysis. To compare it with the previous "
               "version, generate it in **Document & report**, then use **Verify the improved document again**.")
    pasted_text = ""
    input_method = "Upload file"
    if mode == "prd":
        st.markdown(
            "**PRD assessment includes:** product/problem evidence, business value, customer alignment, "
            "required sections, user journeys, edge cases, acceptance criteria, measurable KPIs, "
            "scope boundaries, and cross-section consistency."
        )
        input_method = st.radio(
            "PRD input method", ["Upload file", "Paste text"], horizontal=True, key="prd_input_method"
        )
    if mode == "srs":
        st.subheader("Upload an SRS document")
    elif mode == "prd":
        st.subheader("Provide a PRD document")
    else:
        st.subheader("Upload the requirements document")
    if mode == "prd" and input_method == "Paste text":
        pasted_text = st.text_area("Paste PRD text", height=260, key="prd_pasted_text",
                                   placeholder="Paste the PRD, including headings and requirements.")
        upload = None
    else:
        upload = st.file_uploader("PDF or Word file", type=["pdf", "docx"], key=f"upload_{mode}")

    ref_file, ref_url, ref_text = None, "", ""
    if mode in ("prd", "alignment"):
        st.subheader("Reference document to validate against")
        if mode == "prd":
            st.write("Give the rules your PRD must follow (for example PUCIT's PRD guidelines). "
                     "Use any combination below. If you give nothing, a built-in PRD checklist is used.")
        else:
            st.write("Supply the document that each extracted requirement must align with. "
                     "Use a file, link, pasted text, or combine all three.")
        ref_file = st.file_uploader("Reference / rules file (PDF, DOCX, TXT)", type=["pdf", "docx", "txt", "md"],
                                    key="ref_file")
        ref_url = st.text_input("...or a link to the rules (web page or PDF)", placeholder="https://...")
        ref_text = st.text_area("...or paste the rules here", height=120)

    can_analyse = upload is not None if input_method == "Upload file" else True
    if st.button("Analyse", type="primary", disabled=not can_analyse):
        try:
            run_analysis(upload, ref_file, ref_url, ref_text, pasted_text=pasted_text)
            st.success("Analysis finished. Open the **Results** tab.")
        except (ParseError, LLMError) as exc:
            st.error(str(exc))
        except Exception as exc:  # noqa: BLE001 - show anything unexpected instead of crashing
            st.exception(exc)

result = st.session_state.result
document = st.session_state.document

# ============================================================ 2. results
with tab_results:
    if result is None:
        st.info("Run an analysis first.")
    else:
        st.subheader(f"{result.filename}")
        if result.mode == "prd":
            st.caption(f"Validated against: {result.reference_name or 'Built-in PRD checklist'}")
        elif result.mode == "alignment":
            st.caption(f"Aligned against: {result.reference_name}")
        assessment_warnings = (
            result.prd_assessment.get("warnings", [])
            if result.mode == "prd" and result.prd_assessment else []
        )
        for warning in result.warnings:
            if warning not in assessment_warnings:
                st.warning(warning)

        severity = result.counts_by_severity()
        cols = st.columns(4)
        if result.mode == "srs":
            cols[0].metric("Requirements", result.stats.get("requirements", 0))
        elif result.mode == "alignment":
            cols[0].metric("Alignment", f"{result.scores.get('alignment', 0)} %")
        elif result.mode == "prd" and result.prd_assessment:
            assessment = result.prd_assessment
            assessment_p0 = sum(item["priority"] == "P0" for item in assessment["findings"])
            cols[0].metric("Score", f"{assessment['score']}/5")
            cols[1].metric("Findings", len(assessment["findings"]))
            cols[2].metric("P0 blockers", assessment_p0)
            cols[3].metric("Features", len(assessment["features"]))
        else:
            cols[0].metric("Compliance", f"{result.scores.get('compliance', 0)} %")
        if not (result.mode == "prd" and result.prd_assessment):
            cols[1].metric("Problems found", len(result.findings))
            cols[2].metric("High severity", severity["high"])
            cols[3].metric("Suggested changes", len(result.changes))

        if result.mode == "srs" and result.scores:
            st.markdown("**Average quality scores** (1 = poor, 5 = excellent)")
            st.bar_chart(pd.Series(result.scores, name="score"))

        if result.mode == "srs" and result.requirements:
            with st.expander(f"Extracted requirements ({len(result.requirements)})"):
                st.dataframe(pd.DataFrame([{
                    "ID": r.id, "Type": r.type, "Subtype": r.subtype, "Requirement": r.text,
                    "Page": r.page or "", **{k.capitalize(): v for k, v in r.scores.items()},
                } for r in result.requirements]))

        if result.mode == "alignment" and result.rule_checks:
            st.markdown("**Requirement alignment**")
            st.dataframe(pd.DataFrame([{
                "Requirement": c.id, "Source requirement": c.text,
                "Status": c.status.replace("_", " "), "Explanation": c.explanation,
                "Evidence from reference": c.evidence_quote,
            } for c in result.rule_checks]))

        if result.mode == "prd" and result.rule_checks:
            st.markdown("**Rule compliance**")
            st.dataframe(pd.DataFrame([{
                "Rule": c.id, "Requirement of the reference": c.text,
                "Status": c.status.replace("_", " "), "Explanation": c.explanation,
                "Evidence from PRD": c.evidence_quote, "Reference quote": c.source_quote,
            } for c in result.rule_checks]))

        if result.mode == "prd" and result.prd_assessment:
            assessment = result.prd_assessment
            st.markdown("### PRD readiness assessment")
            verdict = assessment["verdict"]
            if verdict == "Ready for Engineering Handoff":
                st.success(f"**{verdict}** · Assessment score: {assessment['score']}/5")
            elif verdict == "Needs Product Refinement":
                st.warning(f"**{verdict}** · Assessment score: {assessment['score']}/5")
            else:
                st.error(f"**{verdict}** · Assessment score: {assessment['score']}/5")
            st.write(assessment["summary"])
            st.caption(
                "Validation reviews evidence for user problem, customer alignment, product-market fit "
                "hypotheses and business value. Verification checks the PRD's completeness, clarity, "
                "measurability and consistency. A PRD cannot prove real-world product-market fit by itself."
            )
            st.markdown("**Section scores** (1 = major gap, 5 = specific and well-supported)")
            score_labels = {
                "problem_clarity": "Problem clarity",
                "market_fit_evidence": "Product-market fit evidence",
                "business_value": "Business value",
                "customer_alignment": "Customer alignment",
                "structural_completeness": "Structural completeness",
                "requirement_clarity": "Requirement clarity",
                "acceptance_criteria": "Acceptance criteria",
                "metric_measurability": "Metric measurability",
                "internal_consistency": "Internal consistency",
                "scope_control": "Scope control",
            }
            scores = assessment["section_scores"]
            st.dataframe(pd.DataFrame([
                {"Dimension": score_labels[key], "Score (1-5)": value}
                for key, value in scores.items()
            ]), hide_index=True)

            if assessment["features"]:
                st.markdown("**Feature-to-value traceability**")
                st.dataframe(pd.DataFrame([{
                    "Proposed feature": item["feature_quote"],
                    "User pain evidence": item["user_pain_quote"] or "Not stated",
                    "Business objective evidence": item["business_objective_quote"] or "Not stated",
                    "Value": item["value"],
                    "Assessment": item["assessment"],
                } for item in assessment["features"]]), hide_index=True)

            st.markdown("**Prioritized assessment findings**")
            if assessment["findings"]:
                st.dataframe(pd.DataFrame([{
                    "Priority": item["priority"],
                    "Finding": item["title"],
                    "Section / feature": item["section"],
                    "Source blocks": ", ".join(item["source_refs"]) or "Missing / not located",
                    "Verified evidence": item["evidence_quote"] or "No exact quote (missing-content finding)",
                    "Why it matters": item["explanation"],
                    "Recommended fix": item["recommendation"],
                    "Concrete rewrite": item["rewrite"],
                } for item in assessment["findings"]]), hide_index=True)
            else:
                st.success("The assessment found no priority gaps in the provided PRD.")

            for warning in assessment["warnings"]:
                st.warning(warning)

        st.markdown("**Reference / checklist findings**" if result.mode == "prd" else "**Detected problems**")
        if not result.findings:
            if result.mode == "prd":
                st.info("No additional reference-rule findings. Review the prioritized assessment above.")
            else:
                st.success("No problems detected.")
        else:
            categories = sorted({f.category for f in result.findings})
            chosen = st.multiselect("Filter by category", categories, default=categories, format_func=label)
            rows = []
            for f in result.findings:
                if f.category not in chosen:
                    continue
                req = result.get_requirement(f.requirement_id) if f.requirement_id else None
                rows.append({
                    "ID": f.id, "Category": label(f.category), "Severity": f.severity,
                    "Requirement / Rule": f"{req.id}: {req.text}" if req else f.reference,
                    "Evidence (quoted from document)": f.evidence_quote or "(absent from the document)",
                    "Explanation": f.explanation, "Recommendation": f.recommendation,
                    "Found by": "rule check" if f.detected_by == "rule" else "AI",
                    "Page": f.page or "",
                })
            st.dataframe(pd.DataFrame(rows))

# ============================================================ 3. review
with tab_review:
    if result is None:
        st.info("Run an analysis first.")
    elif not result.changes:
        st.info("There are no suggested changes to review.")
    else:
        st.write("Check each suggestion and choose **Accept** or **Reject**. "
                 "Only accepted changes go into the improved document.")

        def set_all(value: str, only_valid: bool = False) -> None:
            for c in st.session_state.result.changes:
                if only_valid and not c.validation_ok:
                    continue
                st.session_state[f"dec_{c.id}"] = value

        b1, b2, b3 = st.columns(3)
        b1.button("Accept all", on_click=set_all, args=("Accept",))
        b2.button("Reject all", on_click=set_all, args=("Reject",))
        b3.button("Reset to pending", on_click=set_all, args=("Pending",))

        action_text = {"rewrite": "Rewrite", "remove": "Remove", "add": "Add new text"}
        for change in result.changes:
            key = f"dec_{change.id}"
            st.session_state.setdefault(key, STATUS_TO_LABEL[change.status])
            with st.container(border=True):
                st.markdown(f"**{change.id} - {action_text.get(change.action, change.action)}**  ·  {change.rationale}")
                for fid in change.finding_ids:
                    finding = result.get_finding(fid)
                    if finding:
                        st.caption(f"{label(finding.category)} ({finding.severity}): {finding.explanation}")
                        if finding.evidence_quote and finding.category not in ("duplicate", "conflicting"):
                            st.caption(f"Evidence: “{finding.evidence_quote}”")
                left, right = st.columns(2)
                left.markdown("**Original**")
                left.write(change.original_text or "—")
                right.markdown("**Suggested**")
                right.write(change.new_text or "(delete this text)")
                for note in change.validation_notes:
                    st.warning(note)
                choice = st.radio("Decision", list(DECISIONS), key=key, horizontal=True,
                                  label_visibility="collapsed")
                change.status = DECISIONS[choice]
        database.update_run(result)

# ======================================================= 4. output
with tab_output:
    if result is None or document is None:
        st.info("Run an analysis first.")
    elif result.mode == "alignment":
        st.subheader("Alignment report")
        st.metric("Overall alignment", f"{result.scores.get('alignment', 0)} %")
        st.download_button("Download alignment report (.docx)",
                           build_report_docx(result, None, []),
                           file_name=f"alignment_report_{document.filename.rsplit('.', 1)[0]}.docx",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    else:
        accepted = sum(c.status == "accepted" for c in result.changes)
        st.write(f"**{accepted}** of {len(result.changes)} suggested changes are accepted.")

        if st.button("Generate improved document", type="primary"):
            data, log = build_improved_docx(document, st.session_state.file_bytes, result.changes, result.mode)
            st.session_state.improved = data
            st.session_state.apply_log = log
            result.verification = None

        if st.session_state.improved:
            failed = [e for e in st.session_state.apply_log if e["status"] == "failed"]
            for entry in failed:
                st.warning(f"{entry['change_id']} could not be applied: {entry['detail']}")
            st.success("Improved document created. Changed text is highlighted in yellow "
                       "and a change log is added at the end.")
            st.download_button("Download improved document (.docx)", st.session_state.improved,
                               file_name=f"improved_{document.filename.rsplit('.', 1)[0]}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

            if st.button("Verify the improved document again"):
                try:
                    llm = GeminiClient(config.get_api_key(), config.DEFAULT_MODEL)
                    improved_doc = parse_verification_document(st.session_state.improved, "improved.docx")
                    bar = st.progress(0.0, text="Re-verifying...")
                    progress = lambda f, m: bar.progress(min(max(f, 0.0), 1.0), text=m)  # noqa: E731
                    if result.mode == "srs":
                        after = SRSAnalyzer(llm, progress).run(improved_doc)
                    elif result.mode == "prd":
                        after = PRDValidator(llm, progress).run(
                            improved_doc, st.session_state.reference_doc, result.reference_name)
                    else:
                        after = AlignmentValidator(llm, progress).run(
                            improved_doc, st.session_state.reference_doc, result.reference_name)
                    bar.empty()
                    result.verification = compare_results(
                        result, after, st.session_state.apply_log)
                    database.update_run(result)
                except (ParseError, LLMError) as exc:
                    st.error(str(exc))

        verification = result.verification
        if verification:
            st.subheader("Re-verification result")
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Problems before", verification["before_total"])
            m2.metric("Problems after", verification["after_total"],
                      delta=verification["after_total"] - verification["before_total"], delta_color="inverse")
            m3.metric("Resolved", len(verification["resolved"]))
            m4.metric("Newly detected", len(verification["new"]))
            st.dataframe(pd.DataFrame(
                [{"Category": label(c), "Before": v["before"], "After": v["after"]}
                 for c, v in verification["by_category"].items()]))
            for title, key in (("Still present", "remaining"), ("Newly detected", "new")):
                if verification[key]:
                    with st.expander(f"{title} ({len(verification[key])})"):
                        st.dataframe(pd.DataFrame([{
                            "Category": label(i["category"]), "Subject": i["subject"],
                            "Explanation": i["explanation"]} for i in verification[key]]))
            st.caption("Note: [TBD] placeholders are reported as incomplete until you fill in the real values.")
            st.caption("Resolved findings require a matching accepted change that was successfully applied.")

        st.divider()
        st.download_button("Download verification report (.docx)",
                           build_report_docx(result, result.verification, st.session_state.apply_log),
                           file_name=f"report_{document.filename.rsplit('.', 1)[0]}.docx",
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")

# ========================================================== history
with tab_history:
    runs = database.list_runs()
    if not runs:
        st.info("No saved analyses yet.")
    else:
        st.dataframe(pd.DataFrame(runs).rename(columns={
            "id": "Run", "created_at": "Date", "mode": "Mode", "filename": "File",
            "reference": "Reference", "findings": "Problems", "verified": "Re-verified"}))
        run_id = st.selectbox("Open a saved run", [r["id"] for r in runs],
                              format_func=lambda i: next(f"#{r['id']} - {r['filename']} ({r['created_at']})"
                                                         for r in runs if r["id"] == i))
        c1, c2 = st.columns(2)
        if c1.button("Open this run"):
            loaded = database.load_run(run_id)
            if loaded:
                saved_result, saved_bytes, saved_reference = loaded
                try:
                    saved_doc = parse_document(saved_bytes, saved_result.filename)
                except ParseError as exc:
                    st.error(str(exc))
                else:
                    reset_outputs()
                    st.session_state.update(
                        result=saved_result, document=saved_doc, file_bytes=saved_bytes,
                        reference_doc=parse_text(saved_reference, "reference") if saved_reference else None,
                        reference_text=saved_reference)
                    st.rerun()
        if c2.button("Delete this run"):
            database.delete_run(run_id)
            st.rerun()
