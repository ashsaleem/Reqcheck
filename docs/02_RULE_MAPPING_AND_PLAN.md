# ReqCheck AI — Phase 2 & 3: Rule Checklist, Feature Mapping, Architecture, Plan

**Status legend** — `EXISTS` = implemented and covered by a passing test today. `PARTIAL` = exists but incomplete or flawed (see audit ID). `PLANNED` = nothing implemented yet. **No row is marked implemented unless a test passes.**
**Method legend** — `R` rule-based (deterministic Python) · `A` AI-based (Gemini) · `H` human review required · `R+A` rule pre-check, AI semantic confirmation.

> Course-specific rules come from a configurable **rule profile**. Until the instructor's material is supplied, the profile is `default` (the brief + ISO/IEC/IEEE 29148 wording), and every report says so.

## A. Rule checklist → feature mapping

### A1. PRD checker (`reqcheck/checkers/prd.py`)

| Rule ID | Rule | Method | Status | Planned test |
|---|---|---|---|---|
| PRD-S01…S19 | Section present: Overview, Problem, Vision, Business Objectives, Goals & Metrics, Target Users, User Needs, Stakeholders, Scope, In-Scope, Out-of-Scope, FR, NFR, Business Rules, Constraints & Assumptions, Dependencies, Risks, Acceptance Criteria, Release | R (heading synonyms) + A (content located under non-standard headings) | PLANNED | complete PRD → all pass; PRD missing Risks → S17 fails; renamed heading → found by synonym |
| PRD-S20 | Sections are *evaluated against the profile*, not one fixed template (required/optional per profile) | R | PLANNED | profile switch changes verdicts |
| PRD-Q01 | Problem clearly defined | A, H | PARTIAL (built-in checklist rule 1) | positive + vague-problem negative |
| PRD-Q02 | Business objectives measurable (number/unit/date present) | R+A | PLANNED | "increase attendance" fails; "increase by 20 % by Q4" passes |
| PRD-Q03 | Target users identified | R+A | PARTIAL | |
| PRD-Q04 | Features supported by user needs | A, H | PLANNED | |
| PRD-Q05 | In-scope vs out-of-scope distinguishable | R (both lists non-empty) + A | PLANNED | |
| PRD-Q06 | Requirements unambiguous | R (vague words, fixed D3) + A | PARTIAL | |
| PRD-Q07 | Acceptance criteria measurable/testable | R+A | PARTIAL | |
| PRD-Q08 | Success metrics meaningful | A, H | PLANNED | |
| PRD-Q09 | Assumptions / constraints explicit | R (section + items) | PARTIAL | |
| PRD-Q10 | Dependencies and risks addressed | R+A | PARTIAL | |
| PRD-Q11 | Contradictions between sections | A, H | PLANNED | |
| PRD-Q12 | Duplicate/redundant requirements | R (normalised + similarity, full set) + A | PARTIAL (D10) | |
| PRD-Q13 | Business goal → requirement traceable | R (ID refs) + A | PLANNED | via traceability module |
| PRD-REF | Compliance with a user-supplied reference/instructor rules | A + exact-quote verification | EXISTS (D7, D8 caveats) | `test_prd_validation_against_reference` |

### A2. SRS checker (`reqcheck/checkers/srs.py`)

| Rule ID | Rule | Method | Status | Planned test |
|---|---|---|---|---|
| SRS-S01…S20 | Sections: Introduction, Purpose, Scope, Definitions, References, Overall Description, Product Perspective, Product Functions, User Classes, Operating Environment, Constraints, Assumptions & Dependencies, External Interfaces, FR, NFR, Data Requirements, Business Rules, System Constraints, Acceptance Criteria, Appendices | R + A | PLANNED | complete / missing-section fixtures |
| SRS-X01 | Cross-section consistency (e.g. user classes used in FR are defined) | R (term lookup) + A | PLANNED | |

### A3. Individual requirement quality (`checkers/requirement_quality.py`)

| Rule ID | Characteristic | Method | Status |
|---|---|---|---|
| REQ-01 | Correctness | A, H | PARTIAL |
| REQ-02 | Clarity / unambiguity (vague terms, with numeric context exemption) | R+A | PARTIAL (D3) |
| REQ-03 | Completeness (actor, action, condition) | R (subject/modal pattern) + A | PARTIAL |
| REQ-04 | Consistency | A, H | PARTIAL |
| REQ-05 | Feasibility | A, H | PARTIAL |
| REQ-06 | Verifiability / testability | R+A | PARTIAL |
| REQ-07 | Traceability (source/rationale present) | R (ID/source field) | PLANNED |
| REQ-08 | Necessity | A, H | PLANNED |
| REQ-09 | Atomicity (multiple `and`/`or` actions, multiple modals) | R heuristic + A | PARTIAL (`compound`) |
| REQ-10 | Modifiability (unique ID, no duplication) | R | PLANNED |
| REQ-11 | Modal-verb policy shall/should/may/will (D4) | R, profile-driven | PARTIAL |
| REQ-12 | Implementation detail leakage | A, H | PLANNED |
| REQ-13 | Undefined terms (glossary lookup) | R + A | PLANNED |
| REQ-14 | Contradiction / semantic duplication | A, H, with deterministic exact-duplicate pre-filter | PARTIAL (D10) |

### A4. Classification, IDs, NFRs

| Rule ID | Rule | Method | Status |
|---|---|---|---|
| CLS-01 | FR/NFR classification reviewed by meaning, mismatches flagged with reason | A + H (never keyword-only; a keyword hint is shown as a *hint*) | PLANNED |
| CLS-02 | NFR sub-attribute assigned (performance, security, …) | A, H | PARTIAL |
| ID-01 | Duplicate IDs | R | PLANNED |
| ID-02 | Missing IDs | R | PLANNED |
| ID-03 | Inconsistent ID format (`FR-1` vs `FR_2` vs `REQ3`) | R | PLANNED |
| ID-04 | Numbering gaps / out-of-order | R (reported as warning) | PLANNED |
| ID-05 | References to non-existent IDs | R | PLANNED |
| ID-06 | Original IDs preserved; generated IDs labelled `GEN-n` (D2) | R | PLANNED |
| NFR-01…05 | Quality attribute named; measurable condition; threshold/target; operating conditions; verification method | R (pattern slots) + A; missing target → *clarification request*, never an invented value | PLANNED |

### A5. Use Case Diagram checker (`checkers/uc_diagram.py`, `uml_rules.py`)

**Design decision (important for honesty).** Image → structured model is an *AI perception* step and is not deterministic. The pipeline is therefore:

1. Upload PNG/JPG/PDF (PDF pages rasterised with PyMuPDF) **or** supply structured input (JSON / PlantUML-subset text).
2. For images: Gemini vision extracts a `UseCaseModel` (actors, use cases, system boundary, relationships with direction & stereotype). It must flag anything it cannot read as `unclear`; low-resolution images are refused with a message, not guessed (§5C).
3. The user **reviews/edits the extracted model** in the UI (human-in-the-loop). This is where arrow-direction misreads are caught.
4. **Deterministic validators** run on the confirmed model. Direction rules are enforced on data, never "inferred from appearance".
5. AI is used only for semantic questions (is this a real goal? is this "actor" actually an internal component?).

| Rule ID | Rule | Method | Status | Planned test (positive / negative) |
|---|---|---|---|---|
| UCD-A01 | Actor present, named, non-empty | R | PLANNED | |
| UCD-A02 | Actor name is a role noun, not a verb phrase/system component | R (shape) + A, H | PLANNED | "Customer" ✔ / "Process Payment" as actor ✘ |
| UCD-A03 | Actor generalization valid (actor→actor only, hollow triangle to parent, no cycles) | R | PLANNED | |
| UCD-A04 | Primary vs supporting actors distinguishable | A, H | PLANNED | |
| UCD-U01 | Use-case name = Verb + Noun (start verb from lexicon, ≥1 noun token) | R | PLANNED | Register User ✔; User Registration ✘; Report ✘ |
| UCD-U02 | Vague verbs (`handle`, `process`, `manage`, `do`, `perform`) → *Warning / Needs Review*, not auto-fail; suggest specific alternative | R + A | PLANNED | "Manage Inventory" → Warning |
| UCD-U03 | Duplicate / near-duplicate use-case names | R (normalised + similarity) | PLANNED | |
| UCD-U04 | Single coherent goal (no "and"/"or" joining unrelated actions) | R heuristic + A | PLANNED | "Register And Pay" → Warning |
| UCD-U05 | Use case is a goal within system scope, observable | A, H | PLANNED | |
| UCD-U06 | Use case wrongly drawn as actor (or vice-versa) | R+A | PLANNED | |
| UCD-R01 | Actor–use-case association: solid line, no arrowhead requirement | R | PLANNED | |
| UCD-R02 | `<<include>>`: direction including → included | R | PLANNED | reversed include → Fail |
| UCD-R03 | `<<extend>>`: direction extending → base | R | PLANNED | reversed extend → Fail |
| UCD-R04 | Include used for optional behaviour / extend used for mandatory behaviour | A, H (rule can only surface candidates) | PLANNED | |
| UCD-R05 | Extension point / condition stated for extend | R (field present) | PLANNED | |
| UCD-R06 | Use-case generalization: UC→UC only, arrow to parent; actor–UC generalization invalid | R | PLANNED | |
| UCD-R07 | Include/extend between actor and use case invalid | R | PLANNED | |
| UCD-R08 | Include cycles | R | PLANNED | |
| UCD-R09 | Unnecessary / meaningless connections | A, H | PLANNED | |
| UCD-B01 | System boundary exists, named | R | PLANNED | |
| UCD-B02 | Use cases inside, actors outside; external systems as actors | R (model flags) | PLANNED | |
| UCD-Q01 | Unconnected actor / use case → *Needs Review* (context-dependent, never auto-fail) | R | PLANNED | |
| UCD-Q02 | Missing labels, overlaps, inconsistent notation | A on image, H | PLANNED | |
| UCD-Q03 | Unreadable / low-resolution image → report limitation, do not guess | R (pixel-size gate) + A | PLANNED | tiny image → limitation |

### A6. Written Use Case Specification checker (`checkers/uc_spec.py`)

| Rule ID | Rule | Method | Status |
|---|---|---|---|
| UCS-F01…F11 | Fields present: ID, Name, Primary Actor, Secondary Actors, Description, Preconditions, Trigger, Main Success Scenario, Alternative Flows, Exception Flows, Postconditions (+ Business Rules, Special Requirements where applicable) | R | PLANNED |
| UCS-N01 | Spec name follows Verb + Noun (same engine as UCD-U01) | R | PLANNED |
| UCS-M01 | Main flow numbered, sequential, no gaps | R | PLANNED |
| UCS-M02 | Each step single action; actor step vs system response distinguishable | R heuristic + A | PLANNED |
| UCS-M03 | Starts with trigger/actor action; ends achieving the goal | A, H | PLANNED |
| UCS-M04 | No UI/implementation detail ("clicks the blue button", SQL, class names) | R (pattern list) + A | PLANNED |
| UCS-A01 | Alt/exception flow references an existing main-flow step (`2a`, `3.1`) | R | PLANNED |
| UCS-A02 | Alt flow has condition, system response, and a defined return/end | R | PLANNED |
| UCS-P01 | Preconditions are states, not actions (verb-form heuristic) | R + A | PLANNED |
| UCS-P02 | Postconditions are outcomes; success vs failure postconditions consistent with flows | R + A | PLANNED |
| UCS-C01 | Name ↔ behaviour consistency; primary actor participates | A, H | PLANNED |
| UCS-C02 | Diagram ↔ spec agreement: every spec exists in diagram and vice-versa; actors match; include/extend in diagram match steps | R (set comparison) + A | PLANNED |
| UCS-C03 | Referenced actors / use cases exist | R | PLANNED |

### A7. Traceability (`checkers/traceability.py`)

| Rule ID | Link | Method | Status |
|---|---|---|---|
| TRC-01 | Business goal → product requirement | R (explicit refs) + A (suggested links, marked as suggestions) | PLANNED |
| TRC-02 | Product → system requirement | same | PLANNED |
| TRC-03 | System requirement ↔ use case | same | PLANNED |
| TRC-04 | Use case → functional requirement | same | PLANNED |
| TRC-05 | Requirement → acceptance criteria | same | PLANNED |
| TRC-06 | Requirement → test case | same | PLANNED |
| TRC-07 | Orphans: requirements without source, use cases without requirement, requirements not in any use case, acceptance criteria without requirement | R on confirmed links | PLANNED |
| TRC-08 | Broken references | R | PLANNED |

Explicit references found by regex are *facts*; AI-proposed links are *suggestions requiring human confirmation* and never counted as coverage until confirmed. One-to-one is not assumed.

### A8. Cross-cutting

| Rule ID | Rule | Method | Status |
|---|---|---|---|
| X-01 | Improvement engine: original, problem, violated rule, correction, why better, assumptions | R+A | PARTIAL (`Change` has original/new/rationale) |
| X-02 | No invented business rules / numbers (sanitiser) | R | EXISTS (`test_quote_checker_and_sanitizer`) |
| X-03 | Proposed values marked "example requiring approval" | R | PARTIAL (`[TBD]`) |
| X-04 | Accept / Reject / **Edit**, with 5 separate records (original, AI suggestion, user edit, accepted, rejected) | R | PARTIAL (no Edit; D5) |
| X-05 | Only accepted (or edited-then-accepted) changes enter revised artifact | R | EXISTS (`test_improved_docx_applies_only_accepted_changes`) |
| X-06 | Revised PRD / SRS / Use Case Spec as DOCX **and PDF** | R | PARTIAL (DOCX only) |
| X-07 | **Independent re-verification** (D1) | R+A | **INCORRECT today** |
| X-08 | Comparison: resolved / remaining / new / changed reqs / changed use cases / corrected relationships / accepted-rejected / traceability delta | R | PARTIAL |
| X-09 | Every finding labelled rule / AI / human-review; review indicators without fake "confidence %" | R | PARTIAL (`detected_by`) |
| X-10 | Exact source-evidence matching; fuzzy match flagged "approximate" (D7) | R | PARTIAL |
| X-11 | JSON-schema validation of every LLM response | R | PLANNED |
| X-12 | Dashboard + 11 UI sections; stable state across reruns | — | PARTIAL |
| X-13 | Report download (DOCX + PDF) | R | PARTIAL |

## B. Architecture (Phase 3)

Keep the current package, add a `checkers/` layer and a shared **finding model v2**. No new frameworks.

```
app.py                      thin router → ui/ pages
reqcheck/
  llm.py                    (kept) + generate_json_schema(), generate_vision_json()
  schemas.py                JSON-schema definitions + validate()      [new]
  models.py                 (kept) + FindingV2 fields, Suggestion, Decision, UseCaseModel [extended]
  rulesets/profiles.py      rule profiles: default | instructor (editable data) [new]
  parsers.py                (kept) + image/PDF-page loader, spec parser [extended]
  checkers/
    structure.py            PRD/SRS section presence (synonyms, profile-driven)
    requirement_ids.py      ID-01…ID-06
    requirement_quality.py  REQ-xx rule layer (+ calls analyzer for AI part)
    nfr.py                  NFR-01…05
    prd.py / srs.py         orchestrators (wrap existing PRDValidator / SRSAnalyzer)
    uml_rules.py            deterministic UML relationship/naming validator
    uc_diagram.py           model extraction (vision) + confirmation + run uml_rules
    uc_spec.py              written use case parser + validators
    traceability.py         link graph + orphan analysis
  suggestions.py            Suggestion/Decision store (accept/reject/edit, 5 records)
  docgen.py                 DOCX + PDF generation (replaces exporter.py gradually)
  reverify.py               independent re-check (replaces verifier.py logic)
  reporting.py              reports (DOCX/PDF), compliance matrix
  database.py               (kept) + tables: suggestions, uc_models, trace_links
ui/ (dashboard, prd, srs, uc_diagram, uc_spec, traceability, issues, review, revised, reverify, reports)
tests/ (unit per checker + fixtures/ + test_workflow_e2e.py)
```

**Finding model v2** (extends `Finding`, old fields kept so saved runs still load): `rule_id`, `checker`, `method` (`rule|ai|rule+ai`), `status` (`pass|fail|warning|needs_review`), `review_required` (bool), `evidence` (`quote`, `block_id`, `match` = `exact|approximate`), `artifact_id`, `element`.

**Re-verification v2 (fixes D1):** after generating the revised artifact, re-run the *same* rule IDs on the revised content; a finding is `resolved` only if its `rule_id` passes on the corrected element. Applied-change bookkeeping is used for *attribution* ("resolved by C3"), never as proof.

## C. Phased plan

| Phase | Deliverable | Gate |
|---|---|---|
| 1 | Audit report (this folder) | done |
| 2 | Rule checklist + mapping (this file) | done — awaiting instructor profile |
| 3 | Model/schema + architecture skeleton | tests for schema validation |
| 4 | Structure, ID, NFR, requirement-quality rule layers; UML rule engine; spec parser | unit tests per rule, positive + negative |
| 5 | Vision extraction + AI semantic layers (fake-LLM tests offline; live-model tests marked `live`, run only with your key) | schema-validated outputs |
| 6 | Suggestions with Edit, docgen DOCX/PDF, traceability, re-verification v2 | e2e workflow test |
| 7 | UI integration (11 sections) | manual walkthrough + Streamlit smoke test |
| 8 | Full test run, fix, known-limitations list | all tests green or listed |
| 9 | README, compliance matrix | matrix rows only for tested rules |

**Known limits decided now:** (1) arrow direction read from a raster image is an AI perception step and cannot be guaranteed — hence the confirm-the-model step; (2) in-place editing of PDF inputs stays unsupported (rebuilt as DOCX/PDF); (3) AI "confidence" will not be shown as a percentage — only `review_required` flags with the reason; (4) live-Gemini behaviour can only be verified on your machine with your key.
