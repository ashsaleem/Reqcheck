"""The safety net against AI hallucination.

1. quote_in_text()    - is the evidence quote REALLY in the original document?
2. sanitize_rewrite() - replaces numbers the AI invented with [TBD: value].
3. check_rewrite()    - basic quality checks on a suggested rewrite.

Nothing in this file uses AI, so its answers can be trusted and explained.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from .rules import find_vague_terms_in_context as find_vague_terms, has_modal_verb

_CHAR_MAP = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u00a0": " ", "\u2022": "-",
})
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_TBD_RE = re.compile(r"(\[TBD[^\]]*\])")


def normalize_text(text: str) -> str:
    """Lower-case, straighten quotes, collapse spaces, so small formatting differences don't matter."""
    text = (text or "").translate(_CHAR_MAP)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_text(quote: str, text: str, threshold: float = 0.9) -> bool:
    """True if `quote` appears in `text` (exactly, or almost exactly for longer quotes)."""
    nq, nt = normalize_text(quote), normalize_text(text)
    if not nq:
        return False
    if nq in nt:
        return True
    if len(nq) < 12 or len(nt) > 20000:      # short quotes must match exactly
        return False
    length = len(nq)
    if length >= len(nt):
        return SequenceMatcher(None, nq, nt, autojunk=False).ratio() >= threshold
    step = max(1, length // 10)
    starts = list(range(0, len(nt) - length + 1, step)) + [len(nt) - length]
    return any(
        SequenceMatcher(None, nq, nt[s: s + length], autojunk=False).ratio() >= threshold
        for s in starts
    )


def numbers_in(text: str) -> list[str]:
    return _NUMBER_RE.findall(_TBD_RE.sub(" ", text or ""))


def sanitize_rewrite(original: str, new_text: str, allowed_extra: str = "") -> tuple[str, list[str]]:
    """Replace any number that is not in the original (or allowed_extra) by [TBD: value]."""
    allowed = set(numbers_in(f"{original} {allowed_extra}"))
    invented: list[str] = []

    def replace(match: re.Match) -> str:
        token = match.group(0)
        if token in allowed:
            return token
        invented.append(token)
        return "[TBD: value]"

    parts = _TBD_RE.split(new_text)          # keep existing [TBD ...] placeholders untouched
    parts = [p if p.startswith("[TBD") else _NUMBER_RE.sub(replace, p) for p in parts]
    notes = []
    if invented:
        notes.append(
            "The AI suggested number(s) not found in the source (" + ", ".join(invented)
            + "); they were replaced with [TBD: value]. Please fill in the real value."
        )
    return "".join(parts), notes


def check_rewrite(original: str, new_text: str, require_modal: bool = True) -> tuple[bool, list[str]]:
    """Return (ok, notes). ok=False means the suggestion is unusable."""
    notes: list[str] = []
    if not new_text or not new_text.strip():
        return False, ["The suggestion is empty."]
    if original and normalize_text(original) == normalize_text(new_text):
        return False, ["The suggestion is identical to the original text."]
    vague = find_vague_terms(new_text)
    if vague:
        notes.append("Suggestion still contains vague word(s): " + ", ".join(vague) + ".")
    if require_modal and not has_modal_verb(new_text):
        notes.append('Suggestion does not use "shall", "must" or "will".')
    if original and len(original) > 20 and len(new_text) > 4 * len(original):
        notes.append("Suggestion is much longer than the original; check it did not add extra scope.")
    return True, notes
