"""Use-case diagram input: image/PDF loading, AI extraction into a UseCaseModel, JSON model validation.

The image is NEVER judged directly. Gemini only *reads* the picture into a UseCaseModel; the user then
confirms/edits that model; only the confirmed model goes through checkers/uml_rules.py.
"""
from __future__ import annotations

import io
import json

import pymupdf
from PIL import Image

from ..usecase_model import Actor, Relationship, UseCase, UseCaseModel

MIN_SIDE_PX = 300
MIN_PIXELS = 120_000
MAX_PDF_PAGES = 3
REL_TYPES = {"association", "include", "extend", "generalization"}
ACTOR_KINDS = {"human", "external_system", "internal_component", "unknown"}

EXTRACT_SYSTEM = """You read UML use case diagrams and transcribe them into JSON. You do NOT evaluate them.
STRICT RULES: 1. Transcribe only what is visibly drawn. 2. Never invent elements, names or connections.
3. Copy labels exactly as written. 4. If a connection's type, ends or arrow direction is not clearly readable, set "unclear": true instead of guessing.
5. Reply with valid JSON only."""

EXTRACT_PROMPT = """TASK: TRANSCRIBE_USE_CASE_DIAGRAM
Transcribe the diagram(s) in the image(s) into this JSON shape:
{"system_name": "text of the system boundary label, or empty", "has_boundary": true,
 "actors": [{"id": "A1", "name": "...", "kind": "human|external_system|internal_component|unknown", "inside_boundary": false}],
 "use_cases": [{"id": "U1", "name": "...", "inside_boundary": true}],
 "relationships": [{"id": "R1", "type": "association|include|extend|generalization", "source": "A1", "target": "U1",
                    "stereotype": "label as drawn, e.g. <<include>>", "condition": "", "extension_point": "", "unclear": false}],
 "limitations": ["anything unreadable, cut off or ambiguous"]}
Direction convention for source -> target (arrow tail -> arrow head):
- include: source = the use case that INCLUDES, target = the included use case (dashed arrow head at the included one).
- extend: source = the EXTENDING use case, target = the BASE use case (dashed arrow head at the base).
- generalization: source = child, target = parent (hollow triangle at the parent).
- association: solid line, order does not matter.
Do not fill in a "base" field. If something cannot be read reliably, add a sentence to "limitations"."""


class DiagramError(Exception):
    pass


def load_images(data: bytes, filename: str) -> tuple[list[tuple[bytes, str]], list[str]]:
    """Return ([(png_or_jpeg_bytes, mime)], limitations). PDF pages are rendered at 2x. Low-res images are refused."""
    name = filename.lower()
    limitations: list[str] = []
    images: list[tuple[bytes, str]] = []
    if name.endswith(".pdf"):
        try:
            pdf = pymupdf.open(stream=data, filetype="pdf")
        except Exception as exc:  # noqa: BLE001
            raise DiagramError(f"Could not open the PDF: {exc}") from exc
        if pdf.page_count > MAX_PDF_PAGES:
            limitations.append(f"Only the first {MAX_PDF_PAGES} PDF pages were read.")
        for page in list(pdf)[:MAX_PDF_PAGES]:
            images.append((page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png"), "image/png"))
    elif name.endswith((".png", ".jpg", ".jpeg")):
        images.append((data, "image/png" if name.endswith(".png") else "image/jpeg"))
    else:
        raise DiagramError("Unsupported diagram file. Upload PNG, JPG/JPEG or PDF.")
    checked = []
    for blob, mime in images:
        try:
            w, h = Image.open(io.BytesIO(blob)).size
        except Exception as exc:  # noqa: BLE001
            raise DiagramError(f"Could not read the image: {exc}") from exc
        if min(w, h) < MIN_SIDE_PX or w * h < MIN_PIXELS:
            limitations.append(f"Image is only {w}x{h} px; too small to read reliably. Provide a larger/clearer image "
                               f"(at least {MIN_SIDE_PX} px on the short side).")
        else:
            checked.append((blob, mime))
    return checked, limitations


def model_from_dict(data: dict, source: str = "structured") -> tuple[UseCaseModel, list[str]]:
    """Validate a model dict (from Gemini or user JSON). Invalid items are dropped and reported, never silently kept."""
    warnings: list[str] = []
    if not isinstance(data, dict):
        raise DiagramError("The diagram model must be a JSON object.")
    model = UseCaseModel(system_name=str(data.get("system_name") or "").strip(), has_boundary=bool(data.get("has_boundary", True)),
                         source=source, limitations=[str(x) for x in data.get("limitations") or []])
    ids: set[str] = set()

    def take(items, kind):
        for item in items or []:
            if not isinstance(item, dict) or not str(item.get("name", "")).strip():
                warnings.append(f"A {kind} without a name was ignored.")
                continue
            eid = str(item.get("id") or f"{kind[0].upper()}{len(ids) + 1}").strip()
            if eid in ids:
                warnings.append(f"Duplicate element id {eid} ignored.")
                continue
            ids.add(eid)
            yield eid, item

    for eid, item in take(data.get("actors"), "actor"):
        kind = str(item.get("kind", "unknown")).lower()
        model.actors.append(Actor(eid, str(item["name"]).strip(), kind if kind in ACTOR_KINDS else "unknown",
                                  str(item.get("role", "unknown")), bool(item.get("inside_boundary", False))))
    for eid, item in take(data.get("use_cases"), "use case"):
        model.use_cases.append(UseCase(eid, str(item["name"]).strip(), bool(item.get("inside_boundary", True))))
    for n, item in enumerate(data.get("relationships") or [], start=1):
        if not isinstance(item, dict):
            continue
        rtype = str(item.get("type", "")).lower().strip()
        src, tgt = str(item.get("source", "")).strip(), str(item.get("target", "")).strip()
        if rtype not in REL_TYPES:
            warnings.append(f"Relationship {item.get('id', n)} has an unknown type '{rtype}' and was ignored.")
            continue
        if src not in ids or tgt not in ids:      # kept on purpose: uml_rules reports it (UCD-R09) instead of hiding it
            warnings.append(f"Relationship {item.get('id', n)} refers to an element that does not exist ({src} -> {tgt}).")
        behavior = str(item.get("behavior", "")).lower()
        model.relationships.append(Relationship(
            str(item.get("id") or f"R{n}"), rtype, src, tgt, str(item.get("stereotype", "")), str(item.get("condition", "")),
            str(item.get("extension_point", "")), str(item.get("base", "")), behavior if behavior in ("mandatory", "optional") else "",
            bool(item.get("unclear", False))))
    return model, warnings


def extract_model(llm, data: bytes, filename: str) -> tuple[UseCaseModel, list[str]]:
    """Image/PDF -> UseCaseModel through Gemini vision. Returns (model, warnings). Never guesses on bad images."""
    images, limitations = load_images(data, filename)
    if not images:
        return UseCaseModel(source="image-extracted", limitations=limitations or ["No readable image."]), \
            ["The image could not be analysed: " + "; ".join(limitations)]
    raw = llm.generate_vision_json(EXTRACT_SYSTEM, EXTRACT_PROMPT, images)
    model, warnings = model_from_dict(raw if isinstance(raw, dict) else {}, source="image-extracted")
    model.limitations += limitations
    if not model.use_cases and not model.actors:
        warnings.append("Nothing could be read from the diagram.")
    warnings.append("This model was read from an image by AI. Please check actors, names and every arrow direction, "
                    "and confirm the base use case of each include/extend, before running the checks.")
    return model, warnings


MODEL_TEMPLATE = json.dumps({
    "system_name": "Online Shop", "has_boundary": True,
    "actors": [{"id": "A1", "name": "Customer", "kind": "human"}, {"id": "A2", "name": "Payment Gateway", "kind": "external_system"}],
    "use_cases": [{"id": "U1", "name": "Place Order"}, {"id": "U2", "name": "Verify Payment"}, {"id": "U3", "name": "Apply Coupon"}],
    "relationships": [
        {"id": "R1", "type": "association", "source": "A1", "target": "U1"},
        {"id": "R2", "type": "association", "source": "A2", "target": "U2"},
        {"id": "R3", "type": "include", "source": "U1", "target": "U2", "base": "U1", "behavior": "mandatory"},
        {"id": "R4", "type": "extend", "source": "U3", "target": "U1", "base": "U1", "behavior": "optional", "condition": "customer has a coupon"}],
}, indent=2)
