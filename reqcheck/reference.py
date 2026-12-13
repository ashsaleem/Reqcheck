"""Load the REFERENCE a PRD is validated against (e.g. PUCIT's PRD guidelines).

The reference can be any mix of:
  - an uploaded file (PDF, DOCX, TXT, MD)
  - a web page or PDF link (URL)
  - pasted text
All sources are merged into one Document of text blocks.
"""
from __future__ import annotations

import requests
from bs4 import BeautifulSoup

from .models import Block, Document
from .parsers import ParseError, parse_document, parse_text

MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024


def fetch_url(url: str) -> Document:
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise ParseError("The reference link must start with http:// or https://")
    try:
        response = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0 ReqCheckAI"})
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ParseError(f"Could not download the reference link: {exc}") from exc
    if len(response.content) > MAX_DOWNLOAD_BYTES:
        raise ParseError("The reference link is too large (over 10 MB).")

    content_type = response.headers.get("Content-Type", "").lower()
    if "pdf" in content_type or url.lower().split("?")[0].endswith(".pdf"):
        return parse_document(response.content, "reference.pdf")

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "form"]):
        tag.decompose()
    return parse_text(soup.get_text("\n"), url)


def load_reference(file_bytes: bytes | None = None, filename: str = "",
                   url: str = "", pasted_text: str = "") -> tuple[Document | None, str]:
    """Combine all supplied sources. Returns (document or None, display name)."""
    sources: list[tuple[Document, str]] = []
    if file_bytes:
        sources.append((parse_document(file_bytes, filename), filename))
    if url.strip():
        sources.append((fetch_url(url), url.strip()))
    if pasted_text.strip():
        sources.append((parse_text(pasted_text, "pasted reference"), "pasted text"))
    if not sources:
        return None, "Built-in PRD checklist"

    blocks: list[Block] = []
    for doc, _ in sources:
        for block in doc.blocks:
            blocks.append(Block(id=f"B{len(blocks) + 1}", text=block.text, page=block.page))
    if not blocks:
        raise ParseError("The reference contains no readable text.")
    name = " + ".join(name for _, name in sources)
    return Document(filename=name, file_type="reference", blocks=blocks), name
