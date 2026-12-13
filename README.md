# ReqCheck AI

ReqCheck AI is a Streamlit application that helps review software requirements and product requirement documents (PRDs). It combines deterministic checks with Google's Gemini API to find potential issues and suggest improvements. Treat AI findings as suggestions and review them before making changes.

## What it does

- **SRS review:** Extracts requirements and flags issues such as ambiguity, incompleteness, untestability, infeasibility, duplication, conflicts, and missing requirements.
- **PRD validation and verification:** Accepts an uploaded or pasted PRD, assesses problem/customer/business evidence and feature-to-value alignment, checks completeness, clarity, measurable criteria and internal consistency, and returns a readiness verdict with prioritized fixes.
- **Reference checks:** Checks a PRD against supplied reference material (a text file, URL, or pasted text), or a built-in checklist when no reference is supplied.
- **Review and export:** Shows evidence for findings, lets you accept or reject proposed changes, and exports revised Word documents and verification reports.
- **Local history:** Stores analysis history in a local SQLite database under `data/`.

## Requirements

- Python 3.10 or newer
- A Google Gemini API key for AI-powered analysis
- Windows, macOS, or Linux

The project tests do not need an API key.

## Install

Clone the repository and change into its directory:

```shell
git clone https://github.com/ashsaleem/Reqcheck.git
cd Reqcheck
```

Create and activate a virtual environment, then install dependencies.

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**macOS / Linux**

```shell
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Configure Gemini

Copy the example environment file and add your API key:

```powershell
Copy-Item .env.example .env
```

On macOS or Linux, use `cp .env.example .env`. Then edit `.env`:

```dotenv
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

Get an API key from [Google AI Studio](https://aistudio.google.com/apikey). Keep the key private: `.env` is intentionally excluded from Git, and you must never replace the placeholder in `.env.example` with a real key. If a key is accidentally exposed, revoke it and create a replacement.

`GEMINI_MODEL` is optional; the default is `gemini-2.5-flash`. Change it in `.env` if that model is unavailable to your account.

## Run the application

From the project directory with the virtual environment activated:

```shell
python -m streamlit run app.py
```

Streamlit prints a local URL (usually `http://localhost:8501`) to open in your browser. Upload a document in the app and choose the SRS or PRD workflow.

## Try the sample documents

- For SRS review, upload [`sample_docs/sample_srs.docx`](sample_docs/sample_srs.docx).
- For PRD review, upload [`sample_docs/sample_prd.docx`](sample_docs/sample_prd.docx) and use [`sample_docs/sample_reference_rules.txt`](sample_docs/sample_reference_rules.txt) as the reference.
- For the assessment-agent exercise, open [`sample_docs/flawed_prd_assessment.txt`](sample_docs/flawed_prd_assessment.txt), copy its text into PRD **Paste text**, and run the offline scripted demo below.

## Reproduce the PRD assessment demo offline

The included flawed QuickCart PRD deliberately contains an unsupported product-market-fit claim, a vanity metric, vague stories and criteria, undefined out-of-scope boundaries, feature creep, and rollout/dependency gaps. The offline demo exercises the real assessment/result UI with a fixed, clearly disclosed test response; it does **not** make a Gemini request and is not a live model-quality evaluation.

**Windows PowerShell**

```powershell
$env:REQCHECK_OFFLINE_DEMO = "1"
python -m streamlit run app.py
```

In the app, select **PRD validation**, choose **Paste text**, paste the contents of `sample_docs/flawed_prd_assessment.txt`, then select **Analyse**. Offline demo mode accepts only this included sample. Close the app and turn the demo off before running live analysis:

```powershell
Remove-Item Env:REQCHECK_OFFLINE_DEMO
```

For a real Gemini assessment, configure `.env` as described above and run without `REQCHECK_OFFLINE_DEMO`.

## Run tests

Run the test suite from the project directory:

```shell
python -m pytest -q
```

The tests use offline/fake AI paths and do not require a Gemini key.

## Project layout

```text
app.py                  Streamlit interface and user workflows
reqcheck/               Analysis, validation, parsing, and export logic
  analyzer.py           SRS analysis pipeline
  prd_validator.py      PRD checks against reference rules
  prd_assessor.py       PRD validation, readiness scoring, and evidence checks
  offline_demo.py       Fixed, clearly labelled offline sample assessment
  llm.py                Gemini API integration
  prompts.py            Prompts used for AI analysis
  rules.py              Deterministic requirement checks
  validator.py          Validates AI evidence against source text
  verifier.py           Re-checks and compares revised documents
  parsers.py            Reads supported input documents
  exporter.py           Creates Word reports and revised documents
  database.py           Local SQLite history
  checkers/             Focused structural and use-case checks
tests/                  Automated tests and fixtures
sample_docs/            Example input documents
docs/                   Audit, implementation, and compliance notes
docs/PRD_ASSESSMENT_AGENT_TUTORIAL.pdf  Step-by-step agent tutorial and app screenshots
docs/PRD_ASSESSMENT_AGENT_TUTORIAL.md   Accessible source for the tutorial
docs/build_prd_assessment_pdf.py       Rebuild the PDF after updating the tutorial or screenshots
data/                   Local application data (database is not committed)
```

## Privacy and limitations

- Document text sent for AI analysis is sent to Google's Gemini API. Do not upload documents unless you are permitted to share their contents with that service.
- The application history database is local to your checkout and is excluded from Git.
- Scanned/image-only PDFs are not OCR-processed.
- PDF layout is not preserved; PDF input is exported as a rebuilt Word document.
- Long documents are processed in batches. Duplicate/conflict comparisons are limited to groups of requirements.
- AI output can be incorrect. Review findings and proposed edits before accepting them.

## Troubleshooting

- **Missing API key:** Check that `.env` exists in the project root and contains `GEMINI_API_KEY`.
- **Model not found:** Set `GEMINI_MODEL` in `.env` to a model available to your Gemini API account.
- **Module not found:** Activate the virtual environment and run `python -m pip install -r requirements.txt`.
- **Streamlit command not found:** Run `python -m streamlit run app.py` from the project root.

## Additional documentation

- [`docs/01_AUDIT_REPORT.md`](docs/01_AUDIT_REPORT.md) — project audit notes
- [`docs/02_RULE_MAPPING_AND_PLAN.md`](docs/02_RULE_MAPPING_AND_PLAN.md) — rule mapping and architecture notes
- [`docs/03_PROGRESS.md`](docs/03_PROGRESS.md) — implementation status and known caveats
- [`docs/04_USECASE_COMPLIANCE.md`](docs/04_USECASE_COMPLIANCE.md) — use-case checker compliance notes
- [`docs/PRD_ASSESSMENT_AGENT_TUTORIAL.pdf`](docs/PRD_ASSESSMENT_AGENT_TUTORIAL.pdf) — repeatable tutorial with screenshots of the labelled offline demo, not a live Gemini run
- Rebuild the tutorial PDF after editing its source or screenshots: `python docs/build_prd_assessment_pdf.py`.
