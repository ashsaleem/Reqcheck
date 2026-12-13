# Building and Testing the ReqCheck PRD Assessment Agent

**Project:** ReqCheck AI

**Tutorial revision:** 1.0

**Updated:** 14 December 2026

**Audience:** BSSE students and product teams building a repeatable PRD reviewer

## 1. Purpose and operating boundary

The ReqCheck PRD Assessment Agent reads an uploaded or pasted Product Requirements Document (PRD) and returns two complementary assessments:

- **Validation:** Does the PRD provide evidence for a real user problem, a target customer, a product-market-fit hypothesis, and business value? Does every feature trace to a stated customer pain and business objective?
- **Verification:** Is the PRD complete, clear, measurable, internally consistent, and specific enough for engineering and QA to act on?

The agent assesses the evidence *in the document*. A PRD cannot by itself prove that product-market fit exists in the real world. Market claims therefore remain hypotheses unless the PRD cites customer research, usage data, experiments, or other evidence. Human product, design, engineering, and research owners make the final decision.

The agent must not invent customer facts, baselines, targets, dates, owners, technical choices, or acceptance thresholds. When the PRD does not provide a decision, the recommendation uses a visible `[TBD: ...]` placeholder.

<!-- PDF_PAGE_BREAK -->

## 2. What the assessment covers

| Area | Questions the agent asks |
|---|---|
| Problem and market evidence | Is the user pain specific? Is there evidence and a falsifiable product-market-fit hypothesis, rather than a claim of proven fit? |
| Customers and business value | Are target personas clear? Do user stories reflect them? Is each feature tied to a user pain and business objective? |
| Completeness | Are Problem Statement, Target Personas, User Stories, Functional Scope, Out-of-Scope, Success Metrics/KPIs, Dependencies, Risks, and Rollout Plan present and substantive? |
| Journeys and edge cases | Are primary and failure journeys described, including recovery, errors, empty states, permissions, and boundary conditions? |
| Requirements and scope | Are requirements unambiguous and testable? Are exclusions explicit? Is scope feasible against the stated MVP and timeline? |
| Acceptance criteria | Can QA decide pass/fail from observable, measurable Given/When/Then behavior? |
| Metrics | Does each KPI measure the product goal and include a baseline, target, time window, source, and owner? |
| Consistency | Do personas match stories, metrics match goals, and schedule/rollout match the proposed feature set and dependencies? |

ReqCheck also retains its existing checklist/reference-rules validation. The assessment report presents the evidence-focused review separately from rule compliance so a score does not hide a missing citation or an external guideline.

<!-- PDF_PAGE_BREAK -->

## 3. Repeatable build process

The following process is the implementation used in this repository. A student can reproduce the same design in another Python agent framework by keeping the same input rules, output contract, and tests.

### Step 1 — Define the agent role and boundaries

Use a narrow role: *“You are a conservative product-management and requirements-engineering reviewer. Evaluate only the supplied PRD. Cite exact source text. Separate market/customer validation from document verification. Never turn an assumption into a fact.”*

Define allowed behavior before writing a long prompt:

1. Assess only evidence supplied in the PRD.
2. Cite exact text or explicitly label content as missing.
3. Offer a concrete recommendation and rewrite; use `[TBD: ...]` for unknown decisions.
4. Do not mark real-world product-market fit as proven from a PRD.
5. Prioritize material gaps and avoid duplicate findings.
6. Leave acceptance/rejection and final readiness decisions to human owners.

The repository keeps the prompt in `reqcheck/prompts.py` and the assessment logic in `reqcheck/prd_assessor.py`. Keeping prompts in one module makes changes reviewable and testable.

### Step 2 — Separate validation from verification

Do not combine all questions into one “PRD quality” score.

**Validation questions**

- What user pain is being solved, for which persona, and what evidence supports it?
- What business outcome should change?
- Does each proposed feature connect to a user pain and business outcome?
- Is the product-market-fit statement a testable hypothesis or an unsupported conclusion?
- Are feature additions solution-first, outside the MVP, or unsupported by evidence?

**Verification questions**

- Are the required sections present and useful, not merely headings?
- Are stories and requirements specific, singular, and testable?
- Are acceptance criteria observable and pass/fail?
- Are success metrics measurable and aligned to the stated goal?
- Are dependencies, risks, edge cases, rollout, and cross-section conflicts addressed?

<!-- PDF_PAGE_BREAK -->

### Step 3 — Create the completeness checklist

Check all nine core sections individually: Problem Statement, Target Personas, User Stories, Functional Scope, Out-of-Scope, Success Metrics/KPIs, Dependencies, Risks, and Rollout Plan. Treat a heading with only `TBD` as an unresolved gap, not as a completed section.

Also inspect primary and failure journeys, edge cases, assumptions, acceptance criteria, release sequencing, and the relationship between target personas and stories.

### Step 4 — Score consistently

Score each dimension from 1 to 5 using the same evidence rubric:

| Score | Meaning |
|---:|---|
| 1 | Absent or a serious gap; the document gives no usable evidence. |
| 2 | Weak; there is a claim or partial detail, but a material decision is missing. |
| 3 | Partial; there is relevant evidence, with important ambiguity or omissions. |
| 4 | Strong; actionable and mostly complete, with minor gaps. |
| 5 | Specific, measurable, coherent, and supported by clear evidence. |

The ten scored dimensions are problem clarity, product-market-fit evidence, business value, customer alignment, structural completeness, requirement clarity, acceptance criteria, metric measurability, internal consistency, and scope control. Score what the PRD demonstrates, not what the reviewer assumes is true.

<!-- PDF_PAGE_BREAK -->

### Step 5 — Return a structured response

Ask the model for JSON rather than prose. ReqCheck's assessment contract contains:

```json
{
  "summary": "Evidence-based overall assessment",
  "section_scores": {
    "problem_clarity": 1,
    "market_fit_evidence": 1,
    "business_value": 1,
    "customer_alignment": 1,
    "structural_completeness": 1,
    "requirement_clarity": 1,
    "acceptance_criteria": 1,
    "metric_measurability": 1,
    "internal_consistency": 1,
    "scope_control": 1
  },
  "features": [
    {
      "feature_quote": "Exact proposed feature from the PRD",
      "user_pain_quote": "Exact source quote or an empty string",
      "business_objective_quote": "Exact source quote or an empty string",
      "value": "high | medium | low | unproven",
      "assessment": "Evidence-based connection or gap"
    }
  ],
  "findings": [
    {
      "priority": "P0 | P1 | P2",
      "category": "completeness | ambiguity | metric | consistency | scope | ...",
      "title": "Short actionable issue",
      "section": "Section or feature name",
      "source_refs": ["B3"],
      "evidence_quote": "Exact quote or an empty string for absent content",
      "explanation": "Impact and evidence",
      "recommendation": "Concrete next step",
      "rewrite": "Suggested wording with TBD placeholders where needed"
    }
  ]
}
```

The model does not return the readiness verdict. The application calculates it locally from the returned scores and priorities so the same rubric produces the same verdict every time.

### Step 6 — Verify the model’s evidence before display

PRD lines receive stable block identifiers such as `B4`. Before the UI or report displays an assessment:

1. Every non-empty evidence quote must match exact normalized text in the source PRD.
2. Every source block reference must exist and, when evidence is quoted, contain that exact quote.
3. Every feature must include a source-verified feature quote.
4. Unmatched quotes are removed, unknown block references are dropped, and a visible warning is recorded.
5. An absent section is represented with empty evidence and no block reference; the report labels it as missing content.
6. Missing or invalid scores are conservatively set to 1 with a warning.
7. Suggested rewrites remain suggestions. Unknown values stay as `[TBD: ...]`.

These checks do not prove that the interpretation is correct; they prevent the report from presenting invented source quotations as evidence.

<!-- PDF_PAGE_BREAK -->

### Step 7 — Calculate the readiness verdict

The application computes the mean of the ten section scores:

- **Major Gaps / Re-scope Required** if any finding is P0, any critical dimension (problem clarity, customer alignment, structural completeness, or scope control) scores 1, or the mean score is below 2.
- **Ready for Engineering Handoff** only if the mean is at least 4 and every critical dimension is at least 3.
- **Needs Product Refinement** for all other cases.

Priority definitions: **P0** blocks validation or engineering handoff; **P1** is material and must be resolved before commitment; **P2** is a useful refinement. A strong average cannot cancel a P0 issue.

### Step 8 — Present a reviewable report

Show the verdict and score first, then the ten dimension scores, feature-to-value traceability, and findings sorted P0 → P1 → P2. Each finding should show its section/feature, verified source block, exact quote (or a clear missing-content label), impact, recommendation, and suggested rewrite. The same assessment is included in the downloadable PRD report.

<!-- PDF_PAGE_BREAK -->

## 4. Recreate and run the project

1. Clone the ReqCheck repository and open its project directory.
2. Install Python 3.10+ and create a virtual environment.
3. Install packages with `python -m pip install -r requirements.txt`.
4. Run `python -m pytest -q` to verify the offline suite.
5. Start the app with `python -m streamlit run app.py`.
6. Select **PRD validation**. Choose **Upload file** for a PDF/Word PRD or **Paste text** for plain text.
7. Add optional external rules or use the built-in PRD checklist.
8. Select **Analyse**, then inspect the readiness assessment, feature traceability, findings, source evidence, and suggested rewrites in **Results**.
9. Open **Document & report** to download the report. Review the report and every suggested change before using them.

For live analysis, configure a private `.env` file with `GEMINI_API_KEY` and run without `REQCHECK_OFFLINE_DEMO`. Uploaded or pasted PRD text is sent to Google Gemini. Do not submit confidential customer or company information unless you are permitted to share it with that service.

<!-- PDF_PAGE_BREAK -->

## 5. Repeatable flawed-PRD test

The repository includes `sample_docs/flawed_prd_assessment.txt`. Its intentional defects are:

- a product-market-fit claim without customer evidence or a falsifiable experiment;
- a daily-active-users vanity KPI that does not measure checkout completion;
- a vague “seamless” / “quickly” story and subjective “fast and intuitive” acceptance criteria;
- an undefined Out-of-Scope section;
- a social feed and AI shopping assistant with no demonstrated connection to the stated checkout pain;
- a two-week MVP with several substantial features and a global launch;
- incomplete payment-provider dependency ownership, risk mitigation, rollout gates, and failure journeys.

### Safe offline walkthrough

The repository provides a clearly labelled, fixed-response demo so anyone can run the UI without a Gemini key or network request. This proves the paste flow, output layout, source quote checks, scoring, and report generation; it does **not** evaluate live Gemini reasoning.

In Windows PowerShell, from the project directory:

```powershell
$env:REQCHECK_OFFLINE_DEMO = "1"
python -m streamlit run app.py
```

Choose **PRD validation → Paste text**, paste the contents of `sample_docs/flawed_prd_assessment.txt`, and select **Analyse**. The output is deliberately marked as an offline scripted demonstration and accepts only this sample. Stop the app before turning the mode off:

```powershell
Remove-Item Env:REQCHECK_OFFLINE_DEMO
```

The reproducible fixture returns a **Major Gaps / Re-scope Required** verdict, scores the ten dimensions, maps all three features to the pain/objective evidence (or identifies the missing connection), and raises eight prioritized findings. The app verifies the fixture’s citations against the actual sample before displaying them.

<!-- PDF_PAGE_BREAK -->

### Test and iteration log

| Iteration | Test input or observed gap | Refinement | Verification |
|---|---|---|---|
| 1 — Add an assessment task | The existing PRD checklist returned compliance statuses but no market-evidence review, readiness verdict, or feature-to-value map. | Added a separate structured assessment contract and ten evidence-based scores; the application, not the model, derives the verdict. | PRD pipeline tests cover the added assessment task while preserving reference-rule behavior. |
| 2 — Plant false citations | The assessment test response intentionally returns an invented quote and unknown block `B999`. | The agent removes unmatched quotes and references, emits warnings, and cannot present the fabricated quote as verified evidence. | `tests/test_prd_assessor.py` asserts the quote is removed, only valid block IDs remain, and the warning is present. |
| 3 — Plant scope creep and vanity metrics | The QuickCart sample includes a social feed, an AI assistant, and daily active users despite a checkout-completion goal. | Added feature-by-feature pain/objective mapping and metric-goal consistency checks; recommendations include concrete TBD-safe rewrites. | The offline fixture and sample exercise both mapping and prioritized findings in the actual Streamlit result view. |
| 4 — Keep the demonstration safe and repeatable | A live model run would vary with model output and would send PRD text to an external API. | Added an opt-in, fixed-response offline sample mode with a persistent UI disclaimer and a strict sample guard. It makes no Gemini request. | The test suite verifies the offline verdict, eight findings, report rendering, and data persistence. |
| 5 — Avoid false confidence | A high average could otherwise obscure a blocking gap; model-generated verdicts could vary. | Applied fixed P0 and critical-dimension thresholds in Python, not in the model prompt. | The readiness tests assert a P0 finding always yields the Major Gaps verdict. |

Run the complete offline test suite with:

```powershell
python -m pytest -q
```

The suite exercises the PRD agent with fake model responses. Passing it verifies application logic, not the quality of a live Gemini response. For a live-model evaluation, run the flawed sample with a properly configured key, save the output, review every citation and recommendation, then add a regression test for any missed issue.

<!-- PDF_PAGE_BREAK -->

## 6. Screenshots from the running ReqCheck app

These screenshots were captured from the local Streamlit app in its explicitly labelled offline demonstration mode. The results are fixed sample output, not a live Gemini assessment.

![PRD paste input in ReqCheck](assets/prd-assessment-input.png)

*Figure 1. PRD validation with the Paste text input and the offline-demo disclosure.*

<!-- PDF_PAGE_BREAK -->

![Readiness verdict and section scores](assets/prd-assessment-results.png)

*Figure 2. Readiness verdict, score rubric, and validation-versus-verification explanation.*

<!-- PDF_PAGE_BREAK -->

![Prioritized PRD assessment findings](assets/prd-assessment-findings.png)

*Figure 3. The traceability table and the first prioritized findings shown in the running app.*

<!-- PDF_PAGE_BREAK -->

## 7. Accompanying walkthrough

No walkthrough video is included. The available browser run used fixed offline sample output, so presenting that clip as a live Gemini evaluation could be misleading. To demonstrate live model behavior, follow Section 4 with a locally configured key, then record that run separately and label it accurately.

## 8. Limitations and responsible use

- Product-market fit is a real-world outcome; this agent can assess evidence and testability in the PRD, not certify market success.
- AI can miss contradictions or misunderstand domain language. Product and engineering owners must review high-impact findings.
- The offline demonstration uses fixed example responses and is only for reproducing the UI and assessment contract.
- Live Gemini analysis transmits document text to Google. Protect sensitive PRDs and API credentials.
- Suggested rewrites use placeholders for missing decisions. Do not accept them without assigning an owner and supplying real values.
