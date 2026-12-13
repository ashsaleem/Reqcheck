"""Build the screenshot-embedded tutorial PDF from its Markdown source."""
from __future__ import annotations

import base64
import html
import re
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "PRD_ASSESSMENT_AGENT_TUTORIAL.md"
OUTPUT = HERE / "PRD_ASSESSMENT_AGENT_TUTORIAL.pdf"
PAGE_BREAK = "<!-- PDF_PAGE_BREAK -->"
PAGE_SIZE = (595, 842)
CONTENT_RECT = pymupdf.Rect(46, 58, 549, 798)

CSS = """
body { font-family: sans-serif; font-size: 9.5pt; line-height: 1.28; color: #172033; }
h1 { color: #12355b; font-size: 21pt; margin: 0 0 12pt 0; }
h2 { color: #087e8b; font-size: 15pt; margin: 2pt 0 7pt 0; }
h3 { color: #244b70; font-size: 11pt; margin: 9pt 0 4pt 0; }
p { margin: 0 0 6pt 0; }
ul, ol { margin: 2pt 0 7pt 15pt; padding-left: 8pt; }
li { margin: 0 0 3pt 0; }
table { border-collapse: collapse; width: 100%; margin: 5pt 0 8pt 0; font-size: 8.1pt; }
th { background-color: #e6f3f5; color: #12355b; font-weight: bold; }
th, td { border: 0.6pt solid #b8c5d1; padding: 4pt; vertical-align: top; }
pre { background-color: #f0f4f8; border: 0.5pt solid #d5dee7; padding: 6pt; white-space: pre-wrap; font-size: 7.7pt; }
code { font-family: monospace; background-color: #f0f4f8; }
blockquote { border-left: 3pt solid #12a0a8; margin: 5pt 0; padding: 3pt 9pt; color: #425466; }
img { display: block; max-width: 100%; max-height: 640pt; margin: 5pt auto; }
a { color: #087e8b; text-decoration: underline; }
strong { color: #132d4f; }
"""


def _inline(source: str) -> str:
    replacements: dict[str, str] = {}

    def save(markup: str) -> str:
        token = f"XHTMLTOKEN{len(replacements)}X"
        replacements[token] = markup
        return token

    def image(match: re.Match) -> str:
        alt, relative = match.groups()
        path = (HERE / relative).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"Tutorial image not found: {path}")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return save(f'<img alt="{html.escape(alt, quote=True)}" src="data:image/png;base64,{encoded}">')

    def link(match: re.Match) -> str:
        label, target = match.groups()
        return save(f'<a href="{html.escape(target, quote=True)}">{html.escape(label)}</a>')

    source = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", image, source)
    source = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", link, source)
    escaped = html.escape(source)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*(.+?)\*", r"<em>\1</em>", escaped)
    for token, markup in replacements.items():
        escaped = escaped.replace(token, markup)
    return escaped


def _table_rows(lines: list[str]) -> str:
    rows = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            continue
        rows.append(cells)
    if not rows:
        return ""
    head = "".join(f"<th>{_inline(cell)}</th>" for cell in rows[0])
    body = "".join(
        "<tr>" + "".join(f"<td>{_inline(cell)}</td>" for cell in row) + "</tr>"
        for row in rows[1:]
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def markdown_page_to_html(markdown: str) -> str:
    lines = markdown.splitlines()
    blocks: list[str] = []
    paragraph: list[str] = []
    list_kind = ""
    code_lines: list[str] | None = None

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append("<p>" + _inline(" ".join(paragraph)) + "</p>")
            paragraph.clear()

    def close_list() -> None:
        nonlocal list_kind
        if list_kind:
            blocks.append(f"</{list_kind}>")
            list_kind = ""

    i = 0
    while i < len(lines):
        line = lines[i]
        if code_lines is not None:
            if line.startswith("```"):
                blocks.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
                code_lines = None
            else:
                code_lines.append(line)
            i += 1
            continue
        if line.startswith("```"):
            flush_paragraph()
            close_list()
            code_lines = []
            i += 1
            continue
        if line.startswith("|"):
            flush_paragraph()
            close_list()
            table = []
            while i < len(lines) and lines[i].startswith("|"):
                table.append(lines[i])
                i += 1
            blocks.append(_table_rows(table))
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            blocks.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            i += 1
            continue
        bullet = re.match(r"^\s*[-*]\s+(.+)$", line)
        ordered = re.match(r"^\s*\d+\.\s+(.+)$", line)
        if bullet or ordered:
            flush_paragraph()
            kind = "ul" if bullet else "ol"
            if list_kind != kind:
                close_list()
                list_kind = kind
                blocks.append(f"<{kind}>")
            content = bullet.group(1) if bullet else ordered.group(1)
            blocks.append(f"<li>{_inline(content)}</li>")
            i += 1
            continue
        if not line.strip():
            flush_paragraph()
            close_list()
            i += 1
            continue
        if line.startswith("<!--"):
            i += 1
            continue
        flush_paragraph_if_needed = False
        if paragraph and paragraph[-1].endswith("  "):
            flush_paragraph_if_needed = True
        if flush_paragraph_if_needed:
            flush_paragraph()
        paragraph.append(line.strip())
        i += 1

    if code_lines is not None:
        blocks.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
    flush_paragraph()
    close_list()
    return "<html><body>" + "\n".join(blocks) + "</body></html>"


def build_pdf() -> Path:
    source = SOURCE.read_text(encoding="utf-8")
    sections = [section.strip() for section in source.split(PAGE_BREAK) if section.strip()]
    if not sections:
        raise ValueError("The tutorial source contains no PDF pages.")

    document = pymupdf.open()
    document.set_metadata({
        "title": "Building and Testing the ReqCheck PRD Assessment Agent",
        "author": "ReqCheck AI",
        "subject": "Repeatable PRD assessment agent tutorial",
        "keywords": "PRD, product requirements, validation, verification, tutorial",
    })
    for page_number, section in enumerate(sections, start=1):
        page = document.new_page(width=PAGE_SIZE[0], height=PAGE_SIZE[1])
        page.draw_rect(pymupdf.Rect(0, 0, PAGE_SIZE[0], 43), color=None, fill=(0.07, 0.21, 0.36))
        page.insert_text((46, 27), "REQCHECK AI  /  PRD ASSESSMENT AGENT", fontsize=9, color=(1, 1, 1))
        page.insert_text((46, 824), "Repeatable build guide  •  14 Dec 2026", fontsize=8, color=(0.3, 0.38, 0.46))
        page.insert_text((532, 824), str(page_number), fontsize=8, color=(0.3, 0.38, 0.46))
        spare, scale = page.insert_htmlbox(CONTENT_RECT, markdown_page_to_html(section), css=CSS, scale_low=0.78)
        if spare < -0.1:
            raise ValueError(
                f"PDF page {page_number} overflows its layout (remaining height {spare:.1f}, scale {scale:.2f}); "
                "add another PDF_PAGE_BREAK to the Markdown source."
            )
    document.save(OUTPUT, garbage=4, deflate=True)
    document.close()
    return OUTPUT


if __name__ == "__main__":
    print(build_pdf())
