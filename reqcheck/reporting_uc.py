"""Use-case quality reports (DOCX): one for the diagram, one for the written specifications."""
from __future__ import annotations

import io
from datetime import datetime

from docx import Document as DocxDocument
from docx.enum.section import WD_ORIENT

from .exporter import _add_table
from .models import Finding
from .usecase_model import UseCaseModel

STATUS_ORDER = ["fail", "warning", "needs_review", "pass"]
STATUS_LABEL = {"fail": "Fail", "warning": "Warning", "needs_review": "Needs Review", "pass": "Pass"}
METHOD_LABEL = {"rule": "Rule-based", "ai": "AI-based", "rule+ai": "Rule + AI"}


def status_counts(findings: list[Finding]) -> dict[str, int]:
    return {s: sum(1 for f in findings if f.status == s) for s in STATUS_ORDER}


def finding_rows(findings: list[Finding]) -> list[dict]:
    order = {s: i for i, s in enumerate(STATUS_ORDER)}
    rows = []
    for f in sorted(findings, key=lambda f: (order.get(f.status, 9), f.rule_id)):
        rows.append({"Use case / element": f.element, "Rule": f.rule_id, "Status": STATUS_LABEL.get(f.status, f.status),
                     "Method": METHOD_LABEL.get(f.method, f.method),
                     "Human review": "Yes" if f.review_required else "", "Severity": f.severity,
                     "Evidence": f.evidence_quote, "Explanation": f.explanation, "Recommended correction": f.recommendation})
    return rows


def build_uc_report(title: str, findings: list[Finding], notes: list[str], model: UseCaseModel | None = None) -> bytes:
    d = DocxDocument()
    sec = d.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    d.add_heading(f"ReqCheck AI - {title}", 0)
    d.add_paragraph(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}    |    Rule profile: default (not the instructor's)")
    d.add_heading("1. Summary", 1)
    counts = status_counts(findings)
    _add_table(d, ["Status", "Count"], [[STATUS_LABEL[s], counts[s]] for s in STATUS_ORDER])
    if model is not None:
        d.add_paragraph(f"System: {model.system_name or '(unnamed)'}  |  Actors: {len(model.actors)}  |  "
                        f"Use cases: {len(model.use_cases)}  |  Relationships: {len(model.relationships)}  |  Source: {model.source}")
        for lim in model.limitations:
            d.add_paragraph(f"Limitation: {lim}", style="List Bullet")
    d.add_heading("2. Findings", 1)
    rows = finding_rows([f for f in findings if f.status != "pass"])
    if rows:
        keys = list(rows[0])
        _add_table(d, keys, [[r[k] for k in keys] for r in rows])
    else:
        d.add_paragraph("No failures, warnings or review items.")
    passed = [f for f in findings if f.status == "pass"]
    d.add_heading(f"3. Checks passed ({len(passed)})", 1)
    if passed:
        _add_table(d, ["Element", "Rule", "Method", "Note"], [[f.element, f.rule_id, METHOD_LABEL.get(f.method, f.method), f.explanation] for f in passed])
    d.add_heading("4. Notes and limitations", 1)
    for n in notes:
        d.add_paragraph(n, style="List Bullet")
    d.add_paragraph("Rule-based results prove only what a program can check (shape, structure, direction against a confirmed base). "
                    "AI-based items and every 'Needs Review' item require a human decision. A passing naming check does not prove "
                    "that a use case is meaningful.", style="List Bullet")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()
