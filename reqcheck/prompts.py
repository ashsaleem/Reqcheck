"""All prompts sent to Gemini, in one place.

Each prompt starts with a "TASK:" line so it is easy to read in logs and to test.
Placeholders look like <<NAME>> and are filled by the small functions at the bottom.
"""
from __future__ import annotations

import json

SYSTEM = """You are a careful, conservative requirements-engineering reviewer (IEEE 830 / ISO 29148 style).
STRICT RULES:
1. Use ONLY the text given to you in the prompt. Do not use outside knowledge about the project.
2. NEVER invent requirements, features, numbers, names, technologies, deadlines or standards.
3. Every quote you return must be copied EXACTLY, character for character, from the given text.
4. When information needed for a fix is missing, write a placeholder such as [TBD: response time in seconds] instead of guessing.
5. When unsure, report less. Do not pad the answer.
6. Reply with valid JSON only. No markdown fences, no commentary."""

EXTRACT = """TASK: EXTRACT_REQUIREMENTS
Below is part of a software document. Each line starts with a block id in square brackets.
Find every individual requirement (something the system or product must do or satisfy).

Return JSON exactly like:
{"requirements": [{"block_id": "B3", "text": "...", "type": "FR", "subtype": "functional"}]}

Rules:
- "text" must be copied EXACTLY from that block (a contiguous part of it). Do not paraphrase, fix typos or merge blocks.
- If one block contains several separate requirements, return one entry for each.
- type: FR (functional), NFR (non-functional) or CONSTRAINT.
- subtype: for FR use "functional". For NFR/CONSTRAINT use one of: performance, security, usability, reliability, availability, maintainability, portability, compatibility, interface, data, legal, other.
- Skip titles, headings, tables of contents, introductions, definitions and any text that is not a requirement.

DOCUMENT:
<<TEXT>>
"""

ANALYZE = """TASK: ANALYZE_REQUIREMENTS
Review each requirement below for quality problems.

REQUIREMENTS (JSON):
<<REQS>>

RULE-BASED HINTS (JSON, vague words already found by a simple word list; they may help you):
<<HINTS>>

Return JSON exactly like:
{"results": [{"req_id": "R1",
  "scores": {"clarity": 4, "consistency": 5, "completeness": 3, "feasibility": 4, "testability": 2},
  "issues": [{"category": "untestable", "severity": "high",
              "evidence_quote": "exact words from the requirement",
              "explanation": "why this is a problem",
              "recommendation": "how to fix it"}],
  "suggested_rewrite": "improved requirement text"}]}

Rules:
- Include one result for EVERY requirement.
- scores are integers 1-5 (5 = best): clarity, consistency, completeness, feasibility, testability.
- category must be one of: ambiguous, incomplete, untestable, infeasible, inconsistent, compound.
  (ambiguous = vague or open to several readings; incomplete = missing actor, condition, value or detail;
   untestable = no measurable or verifiable criterion; infeasible = unrealistic or impossible;
   inconsistent = terminology or style differs inside the requirement; compound = several requirements in one.)
- severity must be: high, medium or low.
- "evidence_quote" must be the exact words (copied from that requirement's text) that show the problem. For an incompleteness problem, quote the whole requirement.
- Only report real problems. If a requirement is fine: "issues": [] and "suggested_rewrite": "".
- "suggested_rewrite": ONE improved version that fixes all listed issues. Keep the same meaning, actor and function. Use "shall". Do NOT invent numbers, names or technologies: where a value is needed write [TBD: what is needed]. If the requirement is compound you may split it into two sentences inside the same string.
"""

CROSS = """TASK: FIND_DUPLICATES_AND_CONFLICTS
Compare the requirements below with each other.

REQUIREMENTS (JSON):
<<REQS>>

Return JSON exactly like:
{"issues": [{"category": "duplicate", "severity": "medium",
  "primary_req_id": "R7", "other_req_ids": ["R1"],
  "evidence": [{"req_id": "R1", "quote": "exact words"}, {"req_id": "R7", "quote": "exact words"}],
  "explanation": "why they are duplicates or conflict",
  "recommendation": "what the author should do"}]}

Rules:
- category "duplicate": two or more requirements that say the same thing. "primary_req_id" is the one that should be removed (the later or less detailed one).
- category "conflicting": requirements that cannot all be true together (different values, contradictory behaviour). "primary_req_id" is the one you consider most likely to need changing.
- Provide one evidence quote for EVERY requirement involved, copied exactly from that requirement's text.
- Only report cases you are certain about. If there are none return {"issues": []}.
"""

MISSING = """TASK: FIND_MISSING_REQUIREMENTS
Below are the requirements of an SRS (shortened) and a checklist of topics a complete SRS normally covers.

REQUIREMENTS (JSON):
<<REQS>>

CHECKLIST (JSON):
<<CHECKLIST>>

Return JSON exactly like:
{"missing": [{"checklist_key": "security", "title": "short title", "severity": "medium",
  "explanation": "why this topic is not covered by any requirement above",
  "suggested_requirement": "The system shall ... [TBD: ...]"}]}

Rules:
- Report a checklist item ONLY if no requirement above covers it, even partly.
- At most one entry per checklist_key. Use only keys from the checklist.
- "suggested_requirement" must be generic and must NOT invent project specifics, numbers or technologies; use [TBD: ...] placeholders for anything unknown.
- If everything is covered return {"missing": []}.
"""

RULES = """TASK: EXTRACT_RULES
Below is text from a REFERENCE document (for example a university's PRD guidelines or template).
Extract the rules, criteria and required items that a PRD must satisfy according to this reference.

Return JSON exactly like:
{"rules": [{"text": "The PRD includes a risk analysis section.", "source_quote": "exact words from the reference", "category": "content"}]}

Rules:
- Extract only what the reference itself asks for. Do NOT add general best practices of your own.
- Each rule must be one short, checkable statement.
- "source_quote" must be copied EXACTLY from the reference text.
- category: structure, content, format, process or other.

REFERENCE TEXT:
<<TEXT>>
"""

CHECK_PRD = """TASK: CHECK_PRD_AGAINST_RULES
Check the PRD below against each rule. Each PRD line starts with a block id in square brackets.

RULES (JSON):
<<RULES>>

PRD:
<<TEXT>>

Return JSON exactly like:
{"checks": [{"rule_id": "P1", "status": "partial",
  "evidence_block_id": "B4", "evidence_quote": "exact words from the PRD",
  "explanation": "why the rule is met, partly met or not met",
  "fix_type": "rewrite", "target_block_id": "B4",
  "original_text": "exact words from that block", "suggested_text": "improved or new text"}]}

Rules:
- One check for EVERY rule. status: met, partial or not_met.
- "met" is allowed ONLY if you can quote evidence from the PRD. Quotes must be copied exactly.
- If status is not_met the rule's content is absent, so evidence_quote is "" and evidence_block_id is "".
- fix_type: "rewrite" = change existing PRD text (give target_block_id and the exact original_text from that block);
  "add" = new content must be added (suggested_text is ready-to-paste text); "none" = nothing to fix (status met).
- Never invent facts, numbers, names or decisions about the product. Use placeholders like [TBD: owner name].
"""

PRD_ASSESSMENT = """TASK: ASSESS_PRD_READINESS
Assess this Product Requirements Document using ONLY the PRD text below. Treat this as two distinct jobs:
VALIDATION asks whether the user problem, customer evidence, product-market fit hypothesis, and business value are
clearly supported by evidence in the PRD. Do not claim real-world product-market fit is proven by a document alone.
VERIFICATION checks the PRD itself for completeness, clarity, testable acceptance criteria, measurable metrics,
scope boundaries, edge cases, journeys, dependencies, risks, rollout, and cross-section consistency.

PRD (each source line starts with a block id):
<<TEXT>>

Return JSON exactly like:
{"summary":"Concise evidence-based assessment.",
 "section_scores":{"problem_clarity":1,"market_fit_evidence":1,"business_value":1,
   "customer_alignment":1,"structural_completeness":1,"requirement_clarity":1,
   "acceptance_criteria":1,"metric_measurability":1,"internal_consistency":1,"scope_control":1},
 "features":[{"feature_quote":"exact feature text from the PRD",
   "user_pain_quote":"exact supporting quote, or empty string if none",
   "business_objective_quote":"exact supporting quote, or empty string if none",
   "value":"high","assessment":"Why the evidence does or does not connect this feature to value."}],
 "findings":[{"priority":"P0","category":"completeness","title":"Short actionable title",
   "section":"Exact section name, feature name, or missing section",
   "source_refs":["B3"],"evidence_quote":"exact quote from the PRD, or empty if the section/item is absent",
   "explanation":"Specific impact and why the evidence is insufficient.",
   "recommendation":"Concrete next step.",
   "rewrite":"A concrete replacement or addition; use [TBD: ...] for unknown decisions."}]}

Scoring: integer 1-5 for every dimension (1 = absent/serious gap, 2 = weak, 3 = partial, 4 = strong with minor gaps,
5 = specific, well-supported and coherent). Missing evidence is not proof of failure in the real market; score only
what this document demonstrates. Include the following in the assessment:
- Problem Statement, Target Personas, User Stories, Functional Scope, Out-of-Scope, Success Metrics/KPIs,
  Dependencies, Risks, and Rollout Plan; mention absent sections explicitly.
- Edge cases and end-to-end user journeys.
- Contradictions between timeline and scope, personas and stories, product goals and KPIs, or other sections.
- Vague claims ("seamless", "intuitive", "fast", "etc."), unquantified goals, and missing/untestable acceptance criteria.
- A feature-by-feature connection to an explicitly stated user pain and business objective. Flag feature creep,
  solution-first requirements, unsupported value, or features without a clear user outcome.
- Concrete rewrites without inventing product decisions. Use [TBD: ...] for values, baselines, owners, or policies
  the PRD does not provide.

Finding priority: P0 = blocks validation or engineering handoff; P1 = material gap to resolve before commitment;
P2 = useful refinement. Report the highest-impact findings first and avoid duplicate findings. Every non-empty
evidence_quote and feature/user_pain/business_objective quote MUST be copied exactly from the PRD. source_refs may
contain only provided block ids. For missing content use an empty evidence_quote and an empty source_refs list.
Do not silently infer that a section exists from a heading alone if it contains no substantive content.
Return valid JSON only. Do not produce a verdict; the application computes it from these scores and P0 findings.
"""


def _fill(template: str, **values: str) -> str:
    for key, value in values.items():
        template = template.replace(f"<<{key}>>", value)
    return template


def _json(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1)


def extract_prompt(numbered_text: str) -> str:
    return _fill(EXTRACT, TEXT=numbered_text)


def analyze_prompt(reqs: list[dict], hints: dict) -> str:
    return _fill(ANALYZE, REQS=_json(reqs), HINTS=_json(hints))


def cross_prompt(reqs: list[dict]) -> str:
    return _fill(CROSS, REQS=_json(reqs))


def missing_prompt(reqs: list[dict], checklist: list[dict]) -> str:
    return _fill(MISSING, REQS=_json(reqs), CHECKLIST=_json(checklist))


def rules_prompt(text: str) -> str:
    return _fill(RULES, TEXT=text)


def check_prd_prompt(rules: list[dict], numbered_prd: str) -> str:
    return _fill(CHECK_PRD, RULES=_json(rules), TEXT=numbered_prd)


def prd_assessment_prompt(numbered_prd: str) -> str:
    return _fill(PRD_ASSESSMENT, TEXT=numbered_prd)


ALIGN_REQUIREMENTS = """TASK: ALIGN_REQUIREMENTS_TO_REFERENCE
Compare each requirement in the source document with the supplied reference document.
Determine whether the requirement is supported, partly supported or absent in the reference.

REQUIREMENTS (JSON):
<<REQS>>

REFERENCE DOCUMENT:
<<TEXT>>

Return JSON exactly like:
{"checks": [{"requirement_id": "R1", "status": "met",
  "evidence_block_id": "B4", "evidence_quote": "exact words from the reference",
  "explanation": "why the requirement aligns with the reference"}]}

Rules:
- One check for EVERY requirement.
- status: met, partial or not_met.
- met = the reference clearly and completely supports the requirement.
- partial = the reference only covers part of the requirement or uses meaningfully different scope/details.
- not_met = the requirement is absent or contradicted by the reference.
- Evidence quotes must be copied exactly from the reference and are required for met or partial.
- For not_met evidence_quote and evidence_block_id must be empty.
- Do not use outside knowledge. When uncertain, use partial or not_met rather than inventing alignment.
"""


def align_requirements_prompt(requirements: list[dict], numbered_reference: str) -> str:
    return _fill(ALIGN_REQUIREMENTS, REQS=_json(requirements), TEXT=numbered_reference)
