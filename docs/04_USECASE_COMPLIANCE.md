# Use Case Checker — compliance matrix (only rows with an executed, passing test)

Run: `python -m pytest -q` → **116 passed** (includes Streamlit page smoke tests). Rule profile: default (instructor material not yet supplied).

| Rule / Requirement | Checker | Implementation | Test case(s) | Result |
|---|---|---|---|---|
| UCD-U01 Verb + Noun (good names pass) | Diagram | `checkers/uml_rules.py::check_use_case_name` | `test_good_verb_noun_names_pass` (5 names) | Pass |
| UCD-U01 noun-only names fail | Diagram | same | `test_noun_only_names_fail` (User Registration, Application, Report, Payment, Login) | Pass |
| UCD-U02 vague verbs warn, not fail | Diagram | same | `test_vague_verbs_warn_but_do_not_fail`, `test_profile_management_flagged_for_review_not_failed` | Pass |
| UCD-U03 duplicate names | Diagram | `validate_model` | `test_duplicate_use_case_names_fail`, `test_distinct_names_not_flagged_duplicate` | Pass |
| UCD-U04 compound goal | Diagram | same | `test_compound_goal_warns` | Pass |
| UCD-A02 actor shape / internal component / use case as actor | Diagram | same | `test_internal_component_as_actor_fails`, `test_external_system_actor_passes`, `test_use_case_drawn_as_actor_is_flagged` | Pass |
| UCD-A03 / R06 generalization validity + cycles | Diagram | same | `test_valid_actor_generalization_passes`, `test_generalization_between_actor_and_use_case_fails`, `test_generalization_cycle_detected` | Pass |
| UCD-R01 actor associations | Diagram | same | `test_actor_association_passes`, `test_association_between_use_cases_warns` | Pass |
| UCD-R02 include direction | Diagram | same | `test_correct_include_direction_passes`, `test_reversed_include_fails` | Pass |
| UCD-R03 extend direction | Diagram | same | `test_correct_extend_direction_passes`, `test_reversed_extend_fails` | Pass |
| Direction never guessed (base unconfirmed → Needs Review) | Diagram | same | `test_direction_not_guessed_when_base_unconfirmed` | Pass |
| UCD-R04 mandatory vs optional misuse | Diagram | same | `test_include_used_for_optional_behaviour_fails`, `test_extend_used_for_mandatory_behaviour_fails` | Pass |
| UCD-R05 extension condition | Diagram | same | `test_extend_without_condition_warns` | Pass |
| UCD-R07 include/extend with actor | Diagram | same | `test_include_with_actor_is_invalid` | Pass |
| UCD-R08 include cycle | Diagram | same | `test_include_cycle_detected` | Pass |
| UCD-B01/B02 system boundary | Diagram | same | `test_missing_boundary_fails_and_named_boundary_passes`, `test_use_case_outside_boundary_and_actor_inside_boundary_fail` | Pass |
| UCD-Q01 unconnected = Needs Review | Diagram | same | `test_unconnected_elements_need_review_not_fail` | Pass |
| UCD-Q02/Q03 unreadable / low-res reported, not guessed | Diagram | `uc_diagram.py`, `uml_rules.py` | `test_low_resolution_image_is_refused_not_guessed`, `test_unreadable_connection_is_reported_not_guessed`, `test_image_extraction_returns_validated_model_with_review_warning` | Pass (fake vision model) |
| Image / PDF input (PNG, JPG, PDF) | Diagram | `uc_diagram.load_images` | `test_pdf_pages_are_rendered`, `test_unsupported_format_rejected` | Pass |
| Model validation (dropped/dangling items reported) | Diagram | `uc_diagram.model_from_dict` | `test_invalid_model_items_dropped_and_reported` | Pass |
| UCS-F01..F10 required fields, duplicate IDs | Spec | `checkers/uc_spec.py` | `test_missing_trigger_detected`, `test_duplicate_ids_detected`, `test_no_alt_or_exception_flows_is_needs_review_not_fail` | Pass |
| Spec parsing (label text and Word table layout) | Spec | `parse_specs` | `test_two_specs_parsed_with_all_fields`, `test_table_layout_docx_is_parsed` | Pass |
| UCS-N01 spec name Verb + Noun | Spec | `validate_spec` | `test_noun_name_detected` | Pass |
| UCS-M01 main-flow numbering | Spec | same | `test_numbering_gap_detected` | Pass |
| UCS-M02/M04 multi-action steps, UI detail | Spec | same | `test_ui_detail_and_multi_action_step_detected` | Pass |
| UCS-A01 flow linked to existing step | Spec | same | `test_alt_flow_pointing_to_missing_step_fails` | Pass |
| UCS-A02 condition / response / return | Spec | same | `test_alt_flow_without_condition_response_return_is_warned` | Pass |
| UCS-P01/P02 pre/postconditions are states | Spec | same | `test_action_style_pre_and_postconditions_warned` | Pass |
| UCS-C01 name/actor vs behaviour | Spec | same | `test_primary_actor_missing_from_flow_is_warned` | Pass |
| Well-formed spec produces no failures (positive) | Spec | same | `test_good_spec_has_no_failures` | Pass |
| UCS-C02/C03 diagram ↔ spec (names, actors, association, include/extend) | Consistency | `check_consistency` | 6 tests: consistent / missing UC / unknown actor / no association / spec missing / include not in flow | Pass |
| AI claims restricted to existing elements; always Needs Review | AI review | `checkers/uc_ai.py` | `test_ai_concerns_are_labelled_and_invented_elements_dropped`, `test_ai_review_of_spec_is_never_a_pass` | Pass (fake LLM) |
| §5C output columns (rule, status, evidence, method, severity, correction), separate diagram and spec reports (DOCX) | Reports | `reporting_uc.py`, `ui_usecase.py` | UI smoke tests build the pages; report generator exercised in `test_use_case_page_loads_example_and_runs_checks` | Pass (page level); report **content not asserted yet** |
| App pages run, session-state safe on a fresh session | UI | `ui_usecase.py`, `app.py` | `tests/test_ui_smoke.py` (4) — this caught and fixed a real per-session init bug | Pass |

## Known limitations (honest list)
* Gemini vision reading of real diagram images is **untested** (only a fake vision model was used). Arrow-direction misreads are exactly why the model must be confirmed in the UI.
* Naming check = shape only; ~250-word verb list; unknown first words give Needs Review.
* Flow/step heuristics (single action, actor vs system, condition/response/return, UI detail) are keyword-based; expect false positives/negatives. Semantic checks (goal achieved, contradictions) are AI + human only.
* Parser needs recognisable labels (`Use Case ID:`, `Main Success Scenario:` ...) or a 2-column Word table; free-form prose specs will not parse (the UI says so).
* **Not yet built for use cases:** per-finding Accept / Reject / **Edit** and revised-spec DOCX/PDF generation, re-verification of a revised spec, traceability links (use case ↔ requirement), PDF export of reports.
