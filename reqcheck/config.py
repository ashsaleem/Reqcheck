"""Central settings for ReqCheck AI.

Everything you might want to tune (model name, batch sizes, word lists,
checklists) lives here, so you never have to hunt through other files.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")  # reads GEMINI_API_KEY and GEMINI_MODEL from .env

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "reqcheck.db"

# --- Gemini -----------------------------------------------------------------
# If you get a "model not found" error, set GEMINI_MODEL in .env to a current model name.
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OFFLINE_DEMO = os.getenv("REQCHECK_OFFLINE_DEMO", "").strip().lower() in {"1", "true", "yes"}


def get_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


# --- Processing limits ------------------------------------------------------
MAX_CHARS_PER_CHUNK = 12000   # document text sent to Gemini per extraction call
REQS_PER_BATCH = 15           # requirements analysed per Gemini call
MAX_REQS_CROSS = 80           # requirements compared together for duplicates/conflicts
RULES_PER_BATCH = 6           # PRD rules checked per Gemini call
MAX_RULES = 60                # cap on rules taken from a reference document
MAX_PRD_CHARS = 300000        # PRD text limit (very large files are truncated)

# --- Rule-based (non-AI) checks --------------------------------------------
VAGUE_TERMS = [
    "fast", "quick", "quickly", "slow", "easy", "easily", "user-friendly",
    "user friendly", "simple", "intuitive", "flexible", "efficient", "efficiently",
    "robust", "scalable", "modern", "adequate", "appropriate", "appropriately",
    "as needed", "as required", "as appropriate", "if necessary", "where possible",
    "etc", "and so on", "and/or", "various", "several", "many", "some", "few",
    "minimal", "maximum", "optimal", "reasonable", "timely", "seamless",
    "seamlessly", "state-of-the-art", "real-time", "real time", "maintainable",
]

# --- SRS completeness checklist (loosely based on IEEE 830 / ISO 29148) -----
SRS_CHECKLIST = [
    ("authentication", "User authentication, authorization and access control"),
    ("security", "Data security, privacy and protection of sensitive data"),
    ("performance", "Performance (response time, throughput, capacity)"),
    ("availability", "Reliability and availability (uptime, failure handling, recovery)"),
    ("error_handling", "Error handling, input validation and user feedback messages"),
    ("usability", "Usability and accessibility"),
    ("interfaces", "External interfaces (user, hardware, software, communication)"),
    ("data", "Data requirements (storage, retention, backup, integrity)"),
    ("audit", "Logging, auditing and monitoring"),
    ("compatibility", "Compatibility and platform constraints (browsers, devices, OS)"),
    ("maintainability", "Maintainability, portability and scalability"),
    ("legal", "Legal, regulatory and standards compliance"),
    ("constraints", "Design/implementation constraints, assumptions and dependencies"),
    ("acceptance", "Acceptance criteria / verification approach"),
]

# --- Built-in PRD checklist, used when no reference document is supplied ----
DEFAULT_PRD_RULES = [
    ("content", "The PRD states the product purpose or the problem being solved."),
    ("content", "The target users or personas are defined."),
    ("content", "Goals and measurable success metrics (KPIs) are defined."),
    ("content", "The scope is defined, including what is in scope and out of scope."),
    ("content", "Features or user stories are listed and prioritised."),
    ("content", "Each feature or user story has acceptance criteria."),
    ("content", "Functional requirements are described."),
    ("content", "Non-functional requirements (performance, security, usability, etc.) are included."),
    ("content", "Assumptions, dependencies and constraints are documented."),
    ("content", "Risks and their mitigations are identified."),
    ("process", "A timeline or release milestones are specified."),
    ("process", "Stakeholders, owners or approvers are identified."),
    ("structure", "The document has version or revision history."),
    ("structure", "Open questions or TBD items are tracked."),
    ("structure", "A glossary or definitions of key terms is provided."),
]
