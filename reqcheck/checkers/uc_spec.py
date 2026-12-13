"""Written use-case specification: parser + deterministic validator (UCS-*), plus diagram<->spec
consistency (UCS-C02/C03). No AI in this file; semantic questions live in checkers/uc_ai.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..models import Document, Finding
from ..usecase_model import UseCaseModel
from .uml_rules import VERBS, check_use_case_name

# field key -> label spellings accepted (case-insensitive)
LABELS = {
    "id": ["use case id", "uc id", "id"],
    "name": ["use case name", "use case", "uc name", "name", "title"],
    "primary_actor": ["primary actor", "actor", "main actor"],
    "secondary_actors": ["secondary actors", "secondary actor", "supporting actors", "supporting actor"],
    "description": ["description", "summary", "goal", "brief description"],
    "preconditions": ["preconditions", "precondition", "pre-conditions", "pre-condition"],
    "trigger": ["trigger", "triggers", "trigger event"],
    "main_flow": ["main success scenario", "main flow", "basic flow", "normal flow", "main scenario",
                  "success scenario"],
    "alt_flows": ["alternative flows", "alternative flow", "alternate flows", "alternate flow", "extensions",
                  "alternatives"],
    "exception_flows": ["exception flows", "exception flow", "exceptions", "error flows", "failure flows"],
    "postconditions": ["postconditions", "postcondition", "post-conditions", "post-condition",
                       "success guarantee", "end condition"],
    "business_rules": ["business rules", "business rule"],
    "special": ["special requirements", "special requirement", "non-functional requirements"],
}
_LABEL_TO_KEY = {l: k for k, ls in LABELS.items() for l in ls}
_LABEL_RE = re.compile(r"^\s*(" + "|".join(sorted((re.escape(l) for l in _LABEL_TO_KEY), key=len, reverse=True))
                       + r")\s*(?:[:\-–]\s*(.*))?$", re.I)
_STEP_RE = re.compile(r"^\s*((?:\d+[a-z]?(?:\.\d+)*)|(?:[A-Za-z]{1,3}-?\d+[a-z]?))\s*[.)\]:]\s+(.*\S)\s*$")
_BULLET_RE = re.compile(r"^\s*[-*•]\s+(.*\S)\s*$")


@dataclass
class Step:
    num: str
    text: str


@dataclass
class UseCaseSpec:
    id: str = ""
    name: str = ""
    primary_actor: str = ""
    secondary_actors: list[str] = field(default_factory=list)
    description: str = ""
    preconditions: list[str] = field(default_factory=list)
    trigger: str = ""
    main_flow: list[Step] = field(default_factory=list)
    alt_flows: list[Step] = field(default_factory=list)
    exception_flows: list[Step] = field(default_factory=list)
    postconditions: list[str] = field(default_factory=list)
    business_rules: list[str] = field(default_factory=list)
    special: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)       # field key -> raw text, used as evidence

    @property
    def label(self) -> str:
        return f"{self.id or '(no ID)'} {self.name or '(no name)'}".strip()


def _items(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        m = _BULLET_RE.match(line)
        out.append((m.group(1) if m else line).strip())
    return [x for x in out if x]


def _steps(lines: list[str]) -> list[Step]:
    steps: list[Step] = []
    for line in lines:
        m = _STEP_RE.match(line)
        if m:
            steps.append(Step(m.group(1), m.group(2).strip()))
        elif steps and line.strip():
            steps[-1].text += " " + line.strip()          # wrapped continuation line
        elif line.strip():
            steps.append(Step("", line.strip()))           # unnumbered line (flagged by UCS-M01)
    return steps


def parse_specs(doc: Document) -> list[UseCaseSpec]:
    """Parse label/value text, bullet text or 2-column Word tables into specs. A new spec starts at each ID/name label
    that repeats an already-filled field."""
    blocks = [b.text for b in doc.blocks]
    records: list[dict[str, list[str]]] = []
    current: dict[str, list[str]] | None = None
    key: str | None = None
    i = 0
    while i < len(blocks):
        text = blocks[i]
        m = _LABEL_RE.match(text)
        # a heading like "Use Case: Register User" or table cell "Use Case ID"
        if m:
            new_key = _LABEL_TO_KEY[m.group(1).lower()]
            value = (m.group(2) or "").strip()
            if not value and doc.file_type == "docx" and i + 1 < len(blocks) and not _LABEL_RE.match(blocks[i + 1]) \
                    and new_key not in ("main_flow", "alt_flows", "exception_flows", "preconditions", "postconditions"):
                i += 1                                     # table layout: label cell, then value cell
                value = blocks[i].strip()
            starts_new = current is None or (new_key in ("id", "name") and current.get(new_key))
            if starts_new:
                current = {}
                records.append(current)
            key = new_key
            current.setdefault(key, [])
            if value:
                current[key].append(value)
        elif current is not None and key is not None:
            current[key].append(text)
        i += 1

    specs: list[UseCaseSpec] = []
    for rec in records:
        s = UseCaseSpec(raw={k: "\n".join(v) for k, v in rec.items()})
        one = lambda k: " ".join(x.strip() for x in rec.get(k, [])).strip()      # noqa: E731
        s.id, s.name = one("id"), one("name")
        s.primary_actor = one("primary_actor")
        s.secondary_actors = [a.strip() for a in re.split(r"[;,\n]|\band\b", "\n".join(rec.get("secondary_actors", [])))
                              if a.strip() and a.strip().lower() not in ("none", "n/a", "-")]
        s.description, s.trigger = one("description"), one("trigger")
        s.preconditions, s.postconditions = _items(rec.get("preconditions", [])), _items(rec.get("postconditions", []))
        s.main_flow = _steps(rec.get("main_flow", []))
        s.alt_flows = _steps(rec.get("alt_flows", []))
        s.exception_flows = _steps(rec.get("exception_flows", []))
        s.business_rules, s.special = _items(rec.get("business_rules", [])), _items(rec.get("special", []))
        specs.append(s)
    return specs


# ------------------------------------------------------------------------------ validation
_UI_DETAIL = re.compile(r"\b(clicks?|taps?|double-click\w*|button|textbox|text box|dropdown|drop-down|checkbox|"
                        r"radio button|scroll\w*|sql|query|table|database|api|json|http|class|method|colou?r|pixel|"
                        r"font|screen\s+\d)\b", re.I)
_ACTION_PRE = re.compile(r"^(?:the\s+)?(?:user|actor|customer|admin\w*|student|librarian|\w+)?\s*"
                         r"(clicks?|enters?|selects?|presses?|opens?|types?|submits?|logs?\s+in|navigates?|chooses?)\b", re.I)
_CONDITION = re.compile(r"\b(if|when|unless|in case|where|whenever|after|once|otherwise|fails?|invalid|"
                        r"not (?:found|valid|available)|expired|cannot|unable)\b", re.I)
_RESPONSE = re.compile(r"\b(system|displays?|shows?|notifies|notif\w+|sends?|rejects?|prompts?|returns?|"
                       r"records?|logs?|redirects?|informs?|updates?|saves?|stores?|generates?)\b", re.I)
_RETURN = re.compile(r"\b(return(?:s)? to|resum\w+|rejoin\w*|go(?:es)? (?:back )?to|continues? (?:at|from|with)|"
                     r"(?:use case|flow) (?:ends|terminates|fails)|ends|terminates|aborts?|exits?)\b", re.I)
_STEP_REF = re.compile(r"\bstep\s+(\d+[a-z]?)\b", re.I)
_SYSTEM_SUBJ = re.compile(r"^\s*(the\s+)?(system|application|app|platform|software|server)\b", re.I)


def _f(spec: UseCaseSpec, rule, status, sev, element, evidence, explanation, rec="", review=False) -> Finding:
    return Finding(category="uc_spec", severity=sev, explanation=explanation, evidence_quote=evidence,
                   recommendation=rec, detected_by="rule", rule_id=rule, checker="uc_spec", method="rule",
                   status=status, element=f"{spec.label} / {element}", review_required=review or status == "needs_review",
                   requirement_id=spec.id)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s.lower())).strip()


def validate_spec(spec: UseCaseSpec, all_specs: list[UseCaseSpec] | None = None) -> list[Finding]:
    out: list[Finding] = []
    A = lambda *a, **k: out.append(_f(spec, *a, **k))      # noqa: E731

    # ---- UCS-F fields ----
    required = [("id", "Use Case ID", spec.id), ("name", "Use Case Name", spec.name),
                ("primary_actor", "Primary Actor", spec.primary_actor), ("description", "Description", spec.description),
                ("preconditions", "Preconditions", spec.preconditions), ("trigger", "Trigger", spec.trigger),
                ("main_flow", "Main Success Scenario", spec.main_flow), ("postconditions", "Postconditions", spec.postconditions)]
    for n, (_, label, value) in enumerate(required, start=1):
        if value:
            A(f"UCS-F{n:02d}", "pass", "low", label, str(value)[:80] if isinstance(value, str) else f"{len(value)} item(s)",
              f"{label} is present.")
        else:
            A(f"UCS-F{n:02d}", "fail", "high" if label in ("Use Case Name", "Main Success Scenario", "Primary Actor") else "medium",
              label, "(missing)", f"The field '{label}' is missing or empty.", f"Add the {label}.")
    for label, value, rule in (("Alternative Flows", spec.alt_flows, "UCS-F09"), ("Exception Flows", spec.exception_flows, "UCS-F10")):
        if not value:
            A(rule, "needs_review", "medium", label, "(none documented)",
              f"No {label.lower()} are documented. Confirm that there really are none; most use cases have at least "
              "one failure or variation.", f"Add {label.lower()} or state explicitly that none exist.", review=True)
    if not spec.secondary_actors:
        A("UCS-F05", "needs_review", "low", "Secondary Actors", "(none listed)",
          "No secondary actors are listed. This is fine if only the primary actor and the system take part.", review=True)

    # ---- UCS-N01 name ----
    if spec.name:
        status, why, sug = check_use_case_name(spec.name)
        A("UCS-N01", status, {"fail": "medium"}.get(status, "low"), "Name", spec.name, why, sug)

    # ---- UCS-M main flow ----
    steps = spec.main_flow
    if steps:
        nums = [s.num for s in steps]
        expected = [str(i) for i in range(1, len(steps) + 1)]
        if nums != expected:
            A("UCS-M01", "fail", "medium", "Main flow numbering", ", ".join(n or "(unnumbered)" for n in nums),
              f"Steps are not numbered 1..{len(steps)} in sequence.", "Number the steps 1, 2, 3 ... without gaps.")
        else:
            A("UCS-M01", "pass", "low", "Main flow numbering", ", ".join(nums), "Steps are numbered sequentially.")
        actor_words = {_norm(spec.primary_actor)} | {_norm(a) for a in spec.secondary_actors}
        actor_words.discard("")

        def is_system(t: str) -> bool:
            return bool(_SYSTEM_SUBJ.match(t))

        def is_actor(t: str) -> bool:
            n = _norm(t)
            return any(n.startswith(a) or n.startswith("the " + a) for a in actor_words)

        has_sys = any(is_system(s.text) for s in steps)
        has_act = any(is_actor(s.text) for s in steps)
        if has_sys and has_act:
            A("UCS-M02", "pass", "low", "Actor / system steps", "", "Both actor actions and system responses are present.")
        else:
            A("UCS-M02", "warning" if (has_sys or has_act) else "needs_review", "medium", "Actor / system steps",
              "; ".join(f"{s.num}. {s.text}" for s in steps[:3]),
              "Actor actions and system responses are not clearly distinguishable (every step should start with "
              "the actor or 'The system').", "Start each step with its subject.", review=True)
        for s in steps:
            if len(re.findall(r"[.!?](?:\s|$)", s.text)) > 1 or re.search(r";|\band then\b|,\s*then\b|\bthen\b", s.text, re.I):
                A("UCS-M02", "warning", "low", f"Step {s.num}", s.text,
                  "This step seems to contain more than one action.", "Split it into separate numbered steps.")
            ui = _UI_DETAIL.search(s.text)
            if ui:
                A("UCS-M04", "warning", "low", f"Step {s.num}", s.text,
                  f'The step contains a UI/implementation detail ("{ui.group(0)}"). Use cases describe intent, not mechanism.',
                  "Rewrite in terms of what the actor wants and what the system does.")
        first = steps[0]
        if is_system(first.text) and not spec.trigger:
            A("UCS-M03", "warning", "medium", "Step 1", first.text,
              "The flow starts with a system action and no trigger is stated; use cases begin with a trigger or an actor action.",
              "Add a trigger or start with the actor's action.")
        elif spec.name:
            key_nouns = [t for t in _norm(spec.name).split()[1:] if t not in ("a", "an", "the", "of", "to", "for")]
            if key_nouns and not any(any(_norm(n) in _norm(s.text) or _norm(n).rstrip("s") in _norm(s.text) for n in key_nouns) for s in steps):
                A("UCS-C01", "warning", "medium", "Name vs. behaviour", spec.name,
                  "None of the main-flow steps mention the object named in the use-case title "
                  f"({', '.join(key_nouns)}). The behaviour may not match the name.", "Check name and flow agree.", review=True)
            else:
                A("UCS-C01", "needs_review", "low", "Goal achieved", steps[-1].text,
                  "A program cannot confirm that the main flow actually achieves the goal; please confirm.", review=True)

    # ---- UCS-A alternative / exception flows ----
    main_nums = {s.num for s in steps}
    for kind, flows in (("Alternative", spec.alt_flows), ("Exception", spec.exception_flows)):
        for fl in flows:
            ref = re.match(r"(\d+)", fl.num)
            ref_step = ref.group(1) if ref else None
            if ref_step is None:
                m = _STEP_REF.search(fl.text)
                ref_step = re.match(r"\d+", m.group(1)).group(0) if m else None
            label = f"{kind} flow {fl.num or '?'}"
            if ref_step is None:
                A("UCS-A01", "fail", "medium", label, fl.text, "The flow is not linked to a main-flow step (use ids like 3a or 'at step 3').",
                  "Reference the main-flow step where the flow branches.")
            elif ref_step not in main_nums:
                A("UCS-A01", "fail", "high", label, fl.text, f"It refers to main-flow step {ref_step}, which does not exist.",
                  "Point it at an existing step.")
            else:
                A("UCS-A01", "pass", "low", label, fl.text, f"Linked to main-flow step {ref_step}.")
            if not _CONDITION.search(fl.text):
                A("UCS-A02", "warning", "medium", label, fl.text, "No condition is stated (when does this flow happen?).",
                  "Start with the condition, e.g. 'If the password is invalid, ...'.")
            if not _RESPONSE.search(fl.text):
                A("UCS-A02", "warning", "medium", label, fl.text, "No system response is described.", "Say how the system reacts.")
            if not _RETURN.search(fl.text):
                A("UCS-A02", "warning", "medium", label, fl.text,
                  "It does not say where the flow resumes or that the use case ends.", "Add e.g. 'Return to step 2' or 'The use case ends'.")
            m = re.findall(r"step\s+(\d+)", fl.text, re.I)
            bad = [x for x in m if x not in main_nums]
            if bad and ref_step in main_nums:
                A("UCS-A01", "fail", "medium", label, fl.text, f"It returns to step {', '.join(bad)}, which does not exist.")

    # ---- UCS-P pre/postconditions ----
    for kind, items, rule in (("Precondition", spec.preconditions, "UCS-P01"), ("Postcondition", spec.postconditions, "UCS-P02")):
        for item in items:
            if _ACTION_PRE.match(item) or (item.split() and item.split()[0].lower() in VERBS):
                A(rule, "warning", "medium", kind, item,
                  f"This {kind.lower()} is written as an action step; it should describe a state that is (or will be) true.",
                  "Rewrite as a state, e.g. 'The user is registered' instead of 'The user registers'.")
            else:
                A(rule, "pass", "low", kind, item, f"{kind} is phrased as a condition/state. (Wording check only.)")
    if spec.exception_flows and spec.postconditions and not any(re.search(r"fail|unsuccess|error|not |unchanged|rejected", p, re.I)
                                                                for p in spec.postconditions):
        A("UCS-P02", "needs_review", "low", "Postconditions", "; ".join(spec.postconditions),
          "Exception flows exist but no postcondition describes the failure outcome. Confirm whether a failure guarantee is needed.",
          review=True)

    # ---- UCS-C primary actor participates ----
    if spec.primary_actor and steps and not any(_norm(spec.primary_actor) in _norm(s.text) or
                                                (_norm(spec.primary_actor).split() and _norm(s.text).startswith(_norm(spec.primary_actor).split()[0])) for s in steps):
        A("UCS-C01", "warning", "medium", "Primary actor", spec.primary_actor,
          "The primary actor is never mentioned in the main flow.", "Make the actor's actions explicit.", review=True)

    if all_specs:
        same_id = [s for s in all_specs if spec.id and s.id.lower() == spec.id.lower()]
        if len(same_id) > 1:
            A("UCS-F01", "fail", "high", "Use Case ID", spec.id, f"The ID {spec.id} is used by {len(same_id)} specifications.", "Make IDs unique.")
    return out


def validate_specs(specs: list[UseCaseSpec]) -> list[Finding]:
    out = []
    for s in specs:
        out += validate_spec(s, specs)
    return out


# ------------------------------------------------------------------------------ diagram <-> spec
def check_consistency(model: UseCaseModel, specs: list[UseCaseSpec]) -> list[Finding]:
    """UCS-C02 / UCS-C03: names and actors agree, include/extend appear in the specs. Deterministic set comparison."""
    out: list[Finding] = []
    uc_by_norm = {_norm(u.name): u for u in model.use_cases}
    actor_by_norm = {_norm(a.name): a for a in model.actors}
    spec_by_norm = {_norm(s.name): s for s in specs if s.name}
    ghost = UseCaseSpec(id="", name="(diagram)")

    def match(name: str, pool: dict) -> str | None:
        n = _norm(name)
        if n in pool:
            return n
        best = max(pool, key=lambda k: SequenceMatcher(None, n, k).ratio(), default=None)
        return best if best and SequenceMatcher(None, n, best).ratio() >= 0.85 else None

    for s in specs:
        k = match(s.name, uc_by_norm) if s.name else None
        if s.name and k is None:
            out.append(_f(s, "UCS-C02", "fail", "high", "Diagram", s.name, "This specification has no matching use case in the diagram.",
                          "Add it to the diagram or fix the name."))
            continue
        if s.name and _norm(s.name) != k:
            out.append(_f(s, "UCS-C02", "warning", "low", "Diagram name", f'spec "{s.name}" / diagram "{uc_by_norm[k].name}"',
                          "The names are almost, but not exactly, the same.", "Use one spelling in both.", review=True))
        if s.primary_actor:
            ak = match(s.primary_actor, actor_by_norm)
            if ak is None:
                out.append(_f(s, "UCS-C03", "fail", "high", "Primary actor", s.primary_actor,
                              "The primary actor does not exist in the diagram.", "Add the actor or correct the spec."))
            elif k:
                actor_id, uc_id = actor_by_norm[ak].id, uc_by_norm[k].id
                linked = any(r.type == "association" and {r.source, r.target} == {actor_id, uc_id} for r in model.relationships)
                if not linked:
                    out.append(_f(s, "UCS-C02", "fail", "high", "Actor association", f'{s.primary_actor} - {s.name}',
                                  "The diagram has no association between the primary actor and this use case.",
                                  "Draw the association or change the primary actor."))
        for a in s.secondary_actors:
            if match(a, actor_by_norm) is None:
                out.append(_f(s, "UCS-C03", "fail", "medium", "Secondary actor", a, "This secondary actor does not exist in the diagram."))
        if k:   # include / extend mentioned in the specification text?
            uc = uc_by_norm[k]
            flow_text = _norm(" ".join(x.text for x in s.main_flow + s.alt_flows + s.exception_flows))
            for r in model.relationships:
                if r.type == "include" and r.source == uc.id:
                    inc = model.element(r.target)
                    if inc and _norm(inc.name) not in flow_text and (not inc.name or inc.name.lower() not in flow_text):
                        out.append(_f(s, "UCS-C02", "warning", "medium", "Include", f'<<include>> "{inc.name}"',
                                      "The diagram says this use case includes another one, but the flow never mentions it.",
                                      "Add a step that invokes the included use case.", review=True))
                if r.type == "extend" and r.target == uc.id:
                    ext = model.element(r.source)
                    if ext and _norm(ext.name) not in flow_text:
                        out.append(_f(s, "UCS-C02", "needs_review", "low", "Extend", f'<<extend>> "{ext.name}"',
                                      "The diagram has an extension of this use case; the specification does not mention an extension point.",
                                      "Mention the extension point in the alternative flows.", review=True))
    spec_norms = set(spec_by_norm)
    for u in model.use_cases:
        if match(u.name, {k: 1 for k in spec_norms}) is None and specs:
            out.append(_f(ghost, "UCS-C02", "needs_review", "medium", "Specification", u.name,
                          "This diagram use case has no written specification (it may simply not have been written yet).", review=True))
    return out
