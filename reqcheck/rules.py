"""Simple, fast checks that need NO AI: vague words, placeholders, missing "shall".

These are 100% deterministic and easy to explain in your viva:
the same text always gives the same result.
"""
from __future__ import annotations

import re

from . import config

_VAGUE_RE = re.compile(
    r"(?<![\w-])("
    + "|".join(re.escape(t) for t in sorted(config.VAGUE_TERMS, key=len, reverse=True))
    + r")(?![\w-])",
    re.IGNORECASE,
)
_MODAL_RE = re.compile(r"\b(shall|must|will)\b", re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r"\b(TBD|TBC|TBA|to be determined|to be decided)\b", re.IGNORECASE)


def find_vague_terms(text: str) -> list[str]:
    """Return the distinct vague words found, in order of appearance."""
    found: list[str] = []
    for match in _VAGUE_RE.finditer(text):
        word = match.group(1).lower()
        if word not in found:
            found.append(word)
    return found


def find_placeholders(text: str) -> list[str]:
    return [m.group(1) for m in _PLACEHOLDER_RE.finditer(text)]


def has_modal_verb(text: str) -> bool:
    """True if the text uses shall / must / will."""
    return bool(_MODAL_RE.search(text))


# ---------------------------------------------------------------------------
# Context-aware vague-word check (fixes audit D3) and modal-verb policy (D4)
# ---------------------------------------------------------------------------
# Words that are only vague when NO measurable figure accompanies them:
# "maximum of 100 users" or "real-time ... every 5 seconds" are acceptable.
CONTEXT_EXEMPT_TERMS = {"maximum", "minimal", "real-time", "real time", "scalable", "optimal",
                        "timely", "many", "several", "few"}
_DIGIT_RE = re.compile(r"\d")


def find_vague_terms_in_context(text: str) -> list[str]:
    """Like find_vague_terms, but context-exempt words are ignored when the text has a number."""
    words = find_vague_terms(text)
    if _DIGIT_RE.search(text):
        words = [w for w in words if w not in CONTEXT_EXEMPT_TERMS]
    return words


MODAL_POLICY = {"shall": "mandatory", "must": "mandatory", "should": "recommended",
                "may": "optional", "will": "statement-of-fact"}
_MODAL_ALL_RE = re.compile(r"\b(shall|must|should|may|will)\b", re.IGNORECASE)


def classify_modal(text: str) -> list[str]:
    """Return the modal classes used in the text, in order. [] means no modal verb at all.

    Policy (documented, profile-overridable): shall/must = mandatory, should = recommended,
    may = optional, will = statement of fact or future intent (not a requirement obligation).
    """
    return [MODAL_POLICY[m.group(1).lower()] for m in _MODAL_ALL_RE.finditer(text)]
