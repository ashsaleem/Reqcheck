# Progress after Phases 3–4 (executed results only)

**Test run:** `python -m pytest -q` → **85 passed, 0 failed** (original 13 + 72 new). All offline; no live Gemini call has been made.

## Implemented AND tested (library level)

| Rule(s) | What | File | Tests |
|---|---|---|---|
| D1 / X-07 | Re-verification: "resolved" now requires the re-analysis to stop reporting the finding AND deterministic rules to pass on the corrected text; applied changes are used for attribution only (`resolved_by`) | `reqcheck/verifier.py` | `tests/test_reverify.py` (6) |
| D3 | Vague words exempt only when a number is present (`maximum of 100`, `real-time … every 5 seconds`); `fast`/`user-friendly` never exempt | `reqcheck/rules.py` | `tests/test_rules_and_ids.py` |
| D4 / REQ-11 | Explicit modal policy: shall/must = mandatory, should = recommended, may = optional, will = statement of fact | `reqcheck/rules.py` | same |
| D2 / ID-01…ID-06 | Original IDs preserved (`source_id`), generated IDs labelled `GEN-n`; duplicate, missing, inconsistent-format, gap/order (warning), and broken-reference checks | `reqcheck/checkers/requirement_ids.py` | same (9 tests) |
| PRD-S01…S19, SRS-S01…S20, PRD-S20 | Section presence by heading synonym; absence always flagged for human confirmation; required-set is a swappable profile | `reqcheck/checkers/structure.py` | `tests/test_structure_and_nfr.py` |
| NFR-01…NFR-05 | Attribute, measurable condition, threshold, operating conditions, verification method; missing target → clarification, never an invented number | `reqcheck/checkers/nfr.py` | same |
| UCD-A01…A03, U01…U04, U06, R01…R09, B01…B02, Q01…Q03 | Deterministic UML use-case rule engine on a structured model: Verb+Noun, vague verbs (warning), duplicates, actor shape, include/extend direction against a confirmed base, optional/mandatory misuse, include/generalization cycles, boundary, unconnected (needs review), unreadable connections (reported, not guessed) | `reqcheck/checkers/uml_rules.py`, `reqcheck/usecase_model.py` | `tests/test_uml_rules.py` (35) |
| Finding v2 | `rule_id, checker, method, status, review_required, match, element` added to `Finding` (old saved runs still load) | `reqcheck/models.py` | existing tests |

## Wired into the running pipeline

* ID preservation and ID checks run inside `SRSAnalyzer.run` (tested through the existing fake-LLM pipeline test, which still passes).
* Context-aware vague-word rule is used by the analyzer and the rewrite validator.

## NOT yet done (nothing below is claimed to work)

* Structure checker, NFR checker and UML engine are **not yet reachable from the Streamlit UI**.
* Written use-case specification parser/validator (UCS-*), diagram↔spec consistency.
* Image/PDF diagram → model extraction with Gemini vision, and the confirm-the-model screen.
* Traceability checker (TRC-*).
* Edit action + separate original / AI / edited / accepted / rejected records; PDF export; revised use-case spec generation.
* FR/NFR classification review (CLS-01), requirement-quality semantic layers on the new finding model, JSON-schema validation of LLM output.
* The 11-section UI, end-to-end workflow test, compliance matrix.
* Live-Gemini behaviour (needs your key on your machine).

## Known limitations / caveats found while testing

* The naming check is a shape check with a built-in verb list of ~250 words; an unknown first word yields `needs_review`, never `pass`. A profile-specific verb list can be supplied later.
* Direction of `<<include>>`/`<<extend>>` is only *verifiable* when the base use case has been confirmed (by the user or the spec); otherwise the result is `needs_review` by design.
* Heading-based structure detection can miss sections that have no heading (e.g. a PDF whose headings are not title-cased); absence is therefore always marked "please confirm".
* The old test `test_applied_change_marks_original_finding_resolved` still passes, but only because its "after" run contains no matching finding; the new `test_reverify.py` is the authoritative behaviour test.
