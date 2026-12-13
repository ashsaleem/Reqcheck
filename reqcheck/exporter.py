"""Create the two Word files:

  build_improved_docx()  - the corrected document (accepted changes only)
  build_report_docx()    - the verification report

Only changes the user ACCEPTED are applied. Changed text is highlighted yellow
and a change log is appended, so nothing happens silently.
"""
from __future__ import annotations

import io
import re
from collections import defaultdict
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from docx import Document as DocxDocument
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from .models import AnalysisResult, Change, Document
from .validator import normalize_text

CATEGORY_LABELS = {
    "ambiguous": "Ambiguous", "incomplete": "Incomplete", "untestable": "Untestable",
    "infeasible": "Infeasible", "inconsistent": "Inconsistent", "compound": "Compound",
    "duplicate": "Duplicate", "conflicting": "Conflicting", "missing": "Missing",
    "id_issue": "ID issue", "non_compliant": "Not compliant", "partially_compliant": "Partially compliant",
}


# ======================================================= text editing helpers
def _flex_pattern(text: str) -> str:
    """Regex that matches `text` even if the spaces differ."""
    return r"\s+".join(re.escape(token) for token in text.split())


def _apply_text_change(text: str, original: str, new: str) -> str | None:
    """Replace `original` inside `text`. Returns None if it cannot be found."""
    if not original.strip():
        return None
    match = re.search(_flex_pattern(original), text)
    if match:
        return (text[: match.start()] + new + text[match.end():]).strip()
    # fallback: the paragraph is (almost) just the original sentence
    if SequenceMatcher(None, normalize_text(text), normalize_text(original)).ratio() >= 0.9:
        return new.strip()
    return None


def _resolve_paragraph(docx, locator: str):
    """Find the paragraph a block came from, using the locator saved by parsers.py."""
    try:
        kind, *rest = locator.split(":")
        if kind == "p":
            return docx.paragraphs[int(rest[0])]
        if kind == "t":
            t, r, c, p = (int(x) for x in rest)
            return docx.tables[t].rows[r].cells[c].paragraphs[p]
    except (IndexError, ValueError):
        return None
    return None


def _set_paragraph_text(paragraph, text: str, highlight: bool = True) -> None:
    """Replace the text but keep the formatting of the first run."""
    runs = paragraph.runs
    if runs:
        runs[0].text = text
        for extra in runs[1:]:
            extra._element.getparent().remove(extra._element)
        run = runs[0]
    else:
        run = paragraph.add_run(text)
    if highlight:
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _in_table_cell(paragraph) -> bool:
    return paragraph._p.getparent().tag == qn("w:tc")


def _add_bullet(docx, text: str, highlight: bool = True) -> None:
    try:
        paragraph = docx.add_paragraph(style="List Bullet")
        run = paragraph.add_run(text)
    except KeyError:                      # template without a "List Bullet" style
        paragraph = docx.add_paragraph()
        run = paragraph.add_run("\u2022 " + text)
    if highlight:
        run.font.highlight_color = WD_COLOR_INDEX.YELLOW


def _set_cell(cell, text: str, bold: bool = False, size: int = 9) -> None:
    cell.text = ""
    run = cell.paragraphs[0].add_run(str(text))
    run.bold = bold
    run.font.size = Pt(size)


def _add_table(docx, headers: list[str], rows: list[list]) -> None:
    table = docx.add_table(rows=1, cols=len(headers))
    try:
        table.style = "Table Grid"
    except KeyError:
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            border = OxmlElement(f"w:{edge}")
            border.set(qn("w:val"), "single")
            border.set(qn("w:sz"), "4")
            border.set(qn("w:color"), "808080")
            borders.append(border)
        table._tbl.tblPr.append(borders)

    for i, header in enumerate(headers):
        _set_cell(table.rows[0].cells[i], header, bold=True)
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            _set_cell(cells[i], value)


# ========================================================= improved document
def build_improved_docx(document: Document, original_bytes: bytes | None,
                        changes: list[Change], mode: str = "srs") -> tuple[bytes, list[dict]]:
    """Apply accepted changes. Returns (docx bytes, log of applied/failed changes)."""
    accepted = [c for c in changes if c.status == "accepted"]
    log: list[dict] = []

    if document.file_type == "docx" and original_bytes:
        docx = DocxDocument(io.BytesIO(original_bytes))
        # find all paragraphs FIRST, because deleting one shifts the numbering of the rest
        targets = {}
        for change in accepted:
            if change.action in ("rewrite", "remove"):
                block = document.get_block(change.block_id)
                targets[change.id] = _resolve_paragraph(docx, block.locator) if block else None

        for change in accepted:
            if change.action == "add":
                continue
            paragraph = targets.get(change.id)
            if paragraph is None:
                log.append({"change_id": change.id, "status": "failed", "detail": "Original paragraph not found."})
                continue
            new_full = _apply_text_change(
                paragraph.text, change.original_text, change.new_text if change.action == "rewrite" else "")
            if new_full is None:
                log.append({"change_id": change.id, "status": "failed",
                            "detail": "Original text was not found in the paragraph (maybe already changed)."})
            elif not new_full.strip():
                if _in_table_cell(paragraph):
                    _set_paragraph_text(paragraph, "", highlight=False)
                else:
                    paragraph._p.getparent().remove(paragraph._p)
                log.append({"change_id": change.id, "status": "applied", "detail": "Removed."})
            else:
                _set_paragraph_text(paragraph, new_full)
                log.append({"change_id": change.id, "status": "applied", "detail": "Rewritten."})
    else:
        # PDF / TXT: rebuild the content as a new Word document
        docx = DocxDocument()
        docx.add_heading(f"{Path(document.filename).stem} (improved)", 0)
        by_block: dict[str, list[Change]] = defaultdict(list)
        for change in accepted:
            if change.action in ("rewrite", "remove"):
                by_block[change.block_id].append(change)
        for block in document.blocks:
            text, changed = block.text, False
            for change in by_block.get(block.id, []):
                new_full = _apply_text_change(
                    text, change.original_text, change.new_text if change.action == "rewrite" else "")
                if new_full is None:
                    log.append({"change_id": change.id, "status": "failed", "detail": "Original text not found."})
                else:
                    text, changed = new_full, True
                    log.append({"change_id": change.id, "status": "applied",
                                "detail": "Rewritten." if change.action == "rewrite" else "Removed."})
            if not text.strip():
                continue
            run = docx.add_paragraph().add_run(text)
            if changed:
                run.font.highlight_color = WD_COLOR_INDEX.YELLOW

    additions = [c for c in accepted if c.action == "add"]
    if additions:
        title = "Additional Requirements (suggested)" if mode == "srs" else "Proposed Additions (suggested)"
        docx.add_heading(title, 1)
        docx.add_paragraph("The items below were suggested by ReqCheck AI and accepted by the reviewer. "
                           "Replace every [TBD: ...] placeholder with real information.")
        for change in additions:
            _add_bullet(docx, change.new_text)
            log.append({"change_id": change.id, "status": "applied", "detail": "Added at the end."})

    if accepted:
        docx.add_heading("Change Log (generated by ReqCheck AI)", 1)
        docx.add_paragraph("Highlighted text was modified after reviewer approval. "
                           "Please review the whole document before using it.")
        rows = [[c.id, c.action, c.original_text or "-", c.new_text or "(removed)"] for c in accepted]
        _add_table(docx, ["ID", "Action", "Original", "New"], rows)

    buffer = io.BytesIO()
    docx.save(buffer)
    return buffer.getvalue(), log


# ======================================================== verification report
def build_report_docx(result: AnalysisResult, verification: dict | None = None,
                      apply_log: list[dict] | None = None) -> bytes:
    docx = DocxDocument()
    section = docx.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = section.page_height, section.page_width

    kind = {"srs": "SRS Analysis Report", "prd": "PRD Validation Report",
            "alignment": "Requirement Alignment Report"}.get(result.mode, "Validation Report")
    docx.add_heading(f"ReqCheck AI - {kind}", 0)
    docx.add_paragraph(f"Document: {result.filename}")
    if result.mode == "prd":
        docx.add_paragraph(f"Validated against: {result.reference_name or 'Built-in PRD checklist'}")
    elif result.mode == "alignment":
        docx.add_paragraph(f"Aligned against: {result.reference_name}")
    docx.add_paragraph(f"Analysis date: {result.created_at}    |    Report generated: "
                       f"{datetime.now().strftime('%Y-%m-%d %H:%M')}")

    # ---- summary
    docx.add_heading("1. Summary", 1)
    severity = result.counts_by_severity()
    summary = [["Findings (total)", len(result.findings)],
               ["High / Medium / Low", f"{severity['high']} / {severity['medium']} / {severity['low']}"],
               ["Proposed changes", len(result.changes)],
               ["Accepted / Rejected / Pending",
                f"{sum(c.status == 'accepted' for c in result.changes)} / "
                f"{sum(c.status == 'rejected' for c in result.changes)} / "
                f"{sum(c.status == 'pending' for c in result.changes)}"]]
    if result.mode == "srs":
        summary.insert(0, ["Requirements found (FR / NFR)",
                           f"{result.stats.get('requirements', 0)} "
                           f"({result.stats.get('functional', 0)} / {result.stats.get('non_functional', 0)})"])
    elif result.mode == "alignment":
        summary.insert(0, ["Requirements (met / partial / not met)",
                           f"{result.stats.get('requirements', 0)} ({result.stats.get('met', 0)} / "
                           f"{result.stats.get('partial', 0)} / {result.stats.get('not_met', 0)})"])
        summary.insert(1, ["Alignment score", f"{result.scores.get('alignment', 0)} %"])
    else:
        summary.insert(0, ["Rules checked (met / partial / not met)",
                           f"{result.stats.get('rules', 0)} ({result.stats.get('met', 0)} / "
                           f"{result.stats.get('partial', 0)} / {result.stats.get('not_met', 0)})"])
        summary.insert(1, ["Compliance score", f"{result.scores.get('compliance', 0)} %"])
    _add_table(docx, ["Item", "Value"], summary)

    if result.mode == "srs" and result.scores:
        docx.add_heading("Average quality scores (1 = poor, 5 = excellent)", 2)
        _add_table(docx, ["Dimension", "Average score"], [[k.capitalize(), v] for k, v in result.scores.items()])

    # ---- alignment or PRD rule table
    if result.mode == "alignment" and result.rule_checks:
        docx.add_heading("2. Requirement alignment", 1)
        _add_table(docx, ["Requirement", "Status", "Explanation", "Evidence from reference"],
                   [[f"{c.id}: {c.text}", c.status.replace("_", " "), c.explanation, c.evidence_quote or "-"]
                    for c in result.rule_checks])

    if result.mode == "prd" and result.rule_checks:
        docx.add_heading("2. Rule compliance", 1)
        _add_table(docx, ["Rule", "Status", "Explanation", "Evidence from PRD"],
                   [[f"{c.id}: {c.text}", c.status.replace("_", " "), c.explanation, c.evidence_quote or "-"]
                    for c in result.rule_checks])

    if result.mode == "prd" and result.prd_assessment:
        assessment = result.prd_assessment
        docx.add_heading("3. PRD readiness assessment", 1)
        docx.add_paragraph(f"Verdict: {assessment['verdict']}  |  Score: {assessment['score']} / 5")
        docx.add_paragraph(assessment["summary"])
        docx.add_paragraph(
            "Validation reviews evidence for user problem, customer alignment, product-market fit hypotheses, "
            "and business value. Verification checks completeness, clarity, measurable criteria, and consistency. "
            "A PRD alone cannot prove real-world product-market fit."
        )
        _add_table(docx, ["Dimension", "Score (1-5)"],
                   [[key.replace("_", " ").capitalize(), value]
                    for key, value in assessment["section_scores"].items()])
        if assessment["features"]:
            docx.add_heading("Feature-to-value traceability", 2)
            _add_table(docx, ["Feature", "User pain evidence", "Business objective evidence", "Value", "Assessment"],
                       [[item["feature_quote"], item["user_pain_quote"] or "Not stated",
                         item["business_objective_quote"] or "Not stated", item["value"], item["assessment"]]
                        for item in assessment["features"]])
        if assessment["findings"]:
            docx.add_heading("Prioritized assessment findings", 2)
            _add_table(docx, ["Priority", "Finding", "Section", "Source refs", "Evidence", "Explanation",
                              "Recommendation", "Rewrite"],
                       [[item["priority"], item["title"], item["section"],
                         ", ".join(item["source_refs"]) or "Missing / not located",
                         item["evidence_quote"] or "(missing-content finding)", item["explanation"],
                         item["recommendation"], item["rewrite"]]
                        for item in assessment["findings"]])

    # ---- findings
    docx.add_heading("3. Detected problems", 1)
    if result.findings:
        rows = []
        for f in result.findings:
            subject = f.requirement_id or "-"
            req = result.get_requirement(f.requirement_id) if f.requirement_id else None
            if req:
                subject = f"{req.id}: {req.text}"
            elif f.reference:
                subject = f.reference
            rows.append([f.id, CATEGORY_LABELS.get(f.category, f.category), f.severity, subject,
                         f.evidence_quote or "(absent from the document)", f.explanation, f.recommendation])
        _add_table(docx, ["ID", "Category", "Severity", "Requirement / Rule", "Evidence", "Explanation", "Recommendation"], rows)
    else:
        docx.add_paragraph("No problems were detected.")

    # ---- changes
    docx.add_heading("4. Suggested changes and decisions", 1)
    if result.changes:
        _add_table(docx, ["ID", "Action", "Original", "Suggested", "Reviewer decision"],
                   [[c.id, c.action, c.original_text or "-", c.new_text or "(remove)", c.status]
                    for c in result.changes])
    else:
        docx.add_paragraph("No changes were suggested.")
    failed = [e for e in (apply_log or []) if e["status"] == "failed"]
    if failed:
        docx.add_paragraph("Changes that could not be applied automatically: "
                           + "; ".join(f"{e['change_id']} ({e['detail']})" for e in failed))

    # ---- re-verification
    docx.add_heading("5. Re-verification of the improved document", 1)
    if verification:
        docx.add_paragraph(f"Verified on {verification['verified_at']}. Findings before: "
                           f"{verification['before_total']}, after: {verification['after_total']}.")
        _add_table(docx, ["Category", "Before", "After"],
                   [[CATEGORY_LABELS.get(c, c), v["before"], v["after"]] for c, v in verification["by_category"].items()])
        for title, key in (("Resolved", "resolved"), ("Still present", "remaining"), ("Newly detected", "new")):
            items = verification[key]
            docx.add_heading(f"{title} ({len(items)})", 2)
            if items:
                _add_table(docx, ["Category", "Subject", "Explanation"],
                           [[CATEGORY_LABELS.get(i["category"], i["category"]), i["subject"], i["explanation"]]
                            for i in items])
        if verification["scores_after"]:
            _add_table(docx, ["Dimension", "Before", "After"],
                       [[k.capitalize(), verification["scores_before"].get(k, "-"), v]
                        for k, v in verification["scores_after"].items()])
    else:
        docx.add_paragraph("The improved document has not been re-verified yet.")

    # ---- warnings & limitations
    docx.add_heading("6. Notes and limitations", 1)
    for warning in result.warnings:
        docx.add_paragraph(warning, style="List Bullet")
    docx.add_paragraph(
        "This report was produced with AI assistance. Every quoted piece of evidence was automatically checked "
        "against the source document, but suggestions are proposals only and must be reviewed by a human. "
        "[TBD] placeholders mark information that the AI deliberately did not invent.",
        style="List Bullet")

    buffer = io.BytesIO()
    docx.save(buffer)
    return buffer.getvalue()
