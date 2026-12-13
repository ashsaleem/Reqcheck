# ReqCheck AI — Phase 1 Audit Report

Scope: every source file in the uploaded project (`app.py`, 14 modules in `reqcheck/`, `tests/`, `sample_docs/`, config files).
Method: full read-through, then the existing test suite was executed and suspected defects were reproduced with small scripts.
Nothing below is claimed to work unless it was executed.

## 0. Baseline (executed)

| Check | Result |
|---|---|
| `python -m pytest -q` on the original code | **13 passed, 0 failed** (Python 3.12, offline, fake LLM) |
| Live Gemini calls | **Not executed** (no API key in this sandbox, and I did not use yours). Real-model behaviour is therefore untested. |
| Streamlit UI | Not launched in this audit. UI findings come from reading `app.py`. |

## 1. What exists and works (as far as tests show)

| Area | Evidence |
|---|---|
| PDF / DOCX / TXT parsing into addressable blocks (page numbers, DOCX locators, tables) | `test_docx_parsing_keeps_tables_and_order`, `test_pdf_parsing_has_page_numbers` |
| SRS pipeline: extract → quality → duplicates/conflicts → missing topics | `test_srs_pipeline_detects_and_protects` (with a **fake** LLM) |
| Anti-hallucination layer: quotes must exist in the source, invented numbers become `[TBD: value]` | `test_quote_checker_and_sanitizer` |
| PRD validation against a reference (file / link / pasted text) or a built-in checklist | `test_prd_validation_against_reference`, `test_prd_without_reference_uses_builtin_checklist` |
| Requirement-to-reference alignment mode | `test_alignment_requires_verifiable_reference_evidence` |
| Accept / reject per change; improved DOCX built from accepted changes only | `test_improved_docx_applies_only_accepted_changes` |
| SQLite history, DOCX report, API key kept in `.env` | code read |

These are worth preserving. The architecture (single LLM module, dataclass models, validator layer) is sound and I will build on it rather than rewrite it.

## 2. Missing functionality (vs. the brief)

| # | Missing | Brief section |
|---|---|---|
| M1 | **Use Case Checker entirely absent**: no diagram upload (PNG/JPG/PDF), no image handling, no UML model, no written use-case parser | §5 |
| M2 | **Traceability checker absent** | §6 |
| M3 | **No "Edit" action** on suggestions; only Accept / Reject / Pending. No separate record of AI suggestion vs user-edited text | §8 |
| M4 | **No PDF export** of revised documents or reports (DOCX only) | §9 |
| M5 | **No structural PRD/SRS section checks** (the PRD checker only asks the LLM about reference rules; the SRS checker has no section-presence check at all) | §2A, §3A |
| M6 | **No requirement-ID validation** (duplicate / missing / inconsistent / broken cross-references) | §3D |
| M7 | **No FR/NFR classification review**; classification is whatever the LLM returned during extraction | §3C |
| M8 | **No NFR measurability checker** (quality attribute, metric, threshold, conditions, verification method) | §4 |
| M9 | **No per-finding provenance beyond `ai`/`rule`**: no "human review required" state, no review indicator | §11 |
| M10 | **No document-type check** (an SRS uploaded into PRD mode is silently analysed as a PRD) | §1 |
| M11 | UI lacks Dashboard, Issues & Suggestions, Traceability, Use Case sections; single linear tab flow | §13 |
| M12 | No compliance matrix, no test-case catalogue for the checkers that do not exist yet | §14–15 |

## 3. Incorrect or unreliable functionality (reproduced)

| # | Defect | Evidence | Impact |
|---|---|---|---|
| **D1** | **Re-verification marks a finding "resolved" without re-checking the corrected text.** `verifier._accepted_change_was_applied` short-circuits to *resolved* whenever the change was accepted and applied. | Reproduced: rewrite `quickly` → `in a timely manner`; re-analysis reports the same untestable finding on the same requirement; `compare_results` still returns `resolved: 1, remaining: 0, new: 1`. The existing test `test_applied_change_marks_original_finding_resolved` *enshrines* this behaviour. | Violates §10 ("resolved only when the corrected content actually satisfies the rule"). **Highest-priority defect.** |
| **D2** | **Original requirement IDs are discarded.** Requirements get generated IDs `R1…Rn`; an original `FR-3` survives only inside the text. | grep: no ID handling anywhere; `analyzer._extract_requirements` assigns `R{n}`. | Violates §3D (preserve original IDs, label generated ones). Makes traceability and cross-reference checks impossible. |
| **D3** | **Vague-word list produces false positives.** `maximum`, `some`, `few`, `many`, `minimal`, `real-time`, `scalable` are flagged unconditionally. | Reproduced: "…shall support a **maximum** of 100 concurrent users" is flagged as vague; "real-time stock updates every 5 seconds" is flagged. | Noise erodes trust. Needs context rules (a number/unit next to the word clears it). |
| **D4** | **Modal-verb rule is incoherent.** `will` counts as a mandatory modal, `should` does not (so "The system should export reports" is flagged, which is arguably right, but "The system will …" is silently accepted, which is wrong in most SRS conventions; the existing sample SRS uses "should"). | Reproduced. | Mandatory/optional semantics (shall/should/may/will) need an explicit, documented policy. |
| **D5** | **`Change.validation_ok` is dead.** It is set nowhere; `app.py` reads it only inside a helper (`only_valid`) that is never called with `True`. | grep. | A change that fails `check_rewrite` is still presented as acceptable. |
| **D6** | **AI output is trusted for classification, severity, scores and statuses.** Only *quotes* are verified. FR/NFR type, 1–5 quality scores, severity and "partial/not_met" come straight from the LLM. | `analyzer._read_scores`, `_extract_requirements`. | Violates §11. The averaged "scores" are uncalibrated numbers displayed as facts. |
| **D7** | **Fuzzy quote matching can accept altered evidence.** `quote_in_text` accepts ≥12-char quotes at similarity ≥ 0.9 and ≥ 0.95 for extraction. A quote that differs in a number or a negation by one token can pass. | code read (`validator.quote_in_text`). | Evidence must be exact; near-matches should be flagged "approximate", never silently accepted. |
| **D8** | **PRD "met" status is only evidence-gated, not content-checked.** Any real quote from the PRD upgrades a rule to *met*, even if the quote is irrelevant to the rule. | code read (`prd_validator._handle_check`). | Possible false "met". Needs a deterministic section/keyword pre-check plus a "human review" flag. |
| **D9** | **PDF input never yields a PDF/in-place edit**; it is rebuilt as a new DOCX, losing layout. Disclosed in README, but conflicts with §9. | code read. | Known limitation; PDF *output* will be added, in-place PDF editing will be documented as unsupported. |
| **D10** | **Cross-requirement comparison is capped** at groups of 80 requirements; distant duplicates/conflicts are missed (a warning is shown). | `analyzer._find_cross_issues`. | Needs a deterministic pre-filter (normalised-text / similarity) across the full set, LLM only for semantics. |
| **D11** | **Streamlit state:** decisions are re-written to SQLite on every rerun (`database.update_run` runs inside the render loop), and the "improved" bytes live only in `session_state` (lost on reload). `result.verification = None` is set as a side effect of generating the document. | `app.py` read. | Works, but fragile; will be moved to explicit save points. |
| **D12** | **Private method reuse:** `AlignmentValidator` calls `SRSAnalyzer._extract_requirements` (underscore method). | code read. | Refactor into a shared extractor module. |

## 4. Technical / repository problems

| # | Problem | Action |
|---|---|---|
| T1 | **`.env` is inside the zip and contains a real-looking `GEMINI_API_KEY`.** | **Rotate that key** if the zip was shared anywhere. I did not print or use it. `.env` is correctly git-ignored, but it should not be zipped. |
| T2 | `data/reqcheck.db` (10.6 MB) is shipped and contains 15 stored runs, including full copies of a BugTrace Live SRS. | Excluded from the deliverable; DB recreated on first run. |
| T3 | `.venv/` (≈460 MB, Windows binaries) and `__pycache__` are in the zip. | Not carried over. |
| T4 | `requirements.txt` has no upper bounds and no PDF-generation or image library. | Add `Pillow`, a PDF writer; pin minimums. |
| T5 | No `docs/`, no compliance matrix, no instructor rule file. | Created in this phase. |

## 5. Requirement-checking weaknesses (summary)

1. Deterministic checks are limited to vague words, `TBD`, and a modal-verb test. Everything else is LLM judgement (§11 violation).
2. No structural validation of PRD or SRS sections.
3. No ID, cross-reference, or traceability logic.
4. No NFR measurability logic (the brief's own example, "the system should be fast", is caught only by the vague-word list and the LLM).
5. Findings carry no explicit *method* label beyond `ai`/`rule`, and no "needs human review" state.
6. Re-verification is not independent of the change log (D1).

## 6. Inputs I expected but did not find

* **Instructor's instructions, lecture material, SRE guidelines, and sample documents are not in the zip.** The only reference file is `sample_reference_rules.txt`, which is explicitly labelled "for testing only".
* No use-case diagram samples, no use-case specification samples.

Consequence: every course-specific rule (strict "Verb + Noun" naming, required PRD sections, required SRS template, whether "Manage X" is allowed) will be implemented as a **configurable rule profile** (`rules/profiles/*.yaml`-style data), defaulting to the brief's wording plus ISO/IEC/IEEE 29148, and clearly labelled "default profile, not the instructor's". Once you supply the instructor material I will tune the profile rather than rewrite code.

## 7. Recommended corrections (priority order)

1. Fix D1 (independent re-verification) — everything in §10 depends on it.
2. Introduce a shared **finding model v2** (method = rule / ai / human-review, rule id, status, evidence with exact-match flag) — prerequisite for all new checkers.
3. Preserve source IDs (D2) and add the ID validator.
4. Add the deterministic structural, NFR and ID checkers.
5. Build the Use Case checker (rule engine first, AI second).
6. Add traceability, edit-able suggestions, PDF export, new UI.
7. Replace D1's test with tests that assert the *correct* behaviour.
