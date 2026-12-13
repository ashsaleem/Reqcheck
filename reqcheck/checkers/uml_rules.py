"""Deterministic UML use-case validation (rules UCD-*). No AI.

What this module CAN decide: naming shape, element/relationship type validity, direction against a
confirmed `base`, cycles, boundary placement, duplicates, unconnected elements.
What it CANNOT decide (and therefore marks `needs_review`): whether a goal is meaningful, whether
behaviour is truly optional/mandatory when no `behavior` was supplied, whether a verb is the best
choice. A passing naming check is evidence of *shape*, never of semantic correctness.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from ..models import Finding
from ..usecase_model import UseCaseModel

VERBS = set("""
add allow analyse analyze apply approve archive ask assign attach audit authenticate authorize back up
block book borrow browse buy calculate cancel capture change charge check close collect compare complete
configure confirm connect convert create customize declare delete deliver deploy design detect disable
display download edit email enable enter escalate evaluate execute export extract fetch file filter find
forward generate get grant import issue label link list load locate lock log login logout look make mark
match merge monitor move notify open order pay place plan post prepare print provide publish purchase
query rate read receive recover refund register reject release remove rename renew reorder reply report
request reserve reset resolve restore retrieve return review revoke save schedule search select send
set share show sign submit subscribe suspend switch synchronize sync take track transfer translate
unlock update upload validate verify view withdraw write
""".split())
VAGUE_VERBS = {"handle", "process", "manage", "do", "perform", "deal", "operate", "use", "support",
               "maintain", "control", "administer", "execute"}
NOUN_SUFFIXES = ("tion", "sion", "ment", "ness", "ity", "ance", "ence", "ing", "ship", "age")
STOP = {"a", "an", "the", "of", "for", "to", "in", "on", "by", "with", "and", "or"}
SUGGEST = {"manage": "Create / Update / Delete <noun> (pick the specific goals)",
           "handle": "a specific verb such as Resolve, Route or Respond to <noun>",
           "process": "a specific verb such as Validate, Approve or Calculate <noun>"}


def _tokens(name: str) -> list[str]:
    return re.findall(r"[A-Za-z][A-Za-z'-]*", name or "")


def check_use_case_name(name: str) -> tuple[str, str, str]:
    """Return (status, explanation, suggestion). Deterministic shape check of 'Verb + Noun'."""
    tokens = _tokens(name)
    if not tokens:
        return "fail", "The name is empty.", ""
    first = tokens[0].lower()
    rest = [t for t in tokens[1:] if t.lower() not in STOP]
    if first in VAGUE_VERBS:
        if not rest:
            return "fail", f'"{name}" is only a vague verb with no object.', ""
        return ("warning", f'"{tokens[0]}" is a vague verb; a more specific action usually exists. '
                "Judge it in context.", SUGGEST.get(first, ""))
    if first in VERBS:
        if not rest:
            return "fail", f'"{name}" has a verb but no noun (what is acted upon?).', ""
        if any(t.lower() in ("and", "or") for t in tokens[1:]) or "/" in name:
            return ("warning", f'"{name}" joins several actions or objects with and/or; a use case '
                    "should express one goal.", "Split into separate use cases if the goals differ.")
        return "pass", f'"{name}" starts with the action verb "{tokens[0]}" followed by a noun phrase.', ""
    if first.endswith(NOUN_SUFFIXES) and first not in VERBS:
        return ("fail", f'"{name}" starts with "{tokens[0]}", which looks like a noun/gerund, '
                "not an action verb (the convention is Verb + Noun).", "Rewrite with a leading action verb.")
    if len(tokens) == 1:
        return "fail", f'"{name}" is a single word; it has no verb + noun structure.', ""
    last = tokens[-1].lower()
    if last in ("management", "handling", "processing", "administration"):
        return ("needs_review", f'"{name}" is a noun phrase ending in "{tokens[-1]}" (e.g. "Profile Management"), '
                "which hides the real goals. Flagged for review where the convention is strict.",
                "Use specific verb + noun goals, e.g. Update Profile.")
    if last.endswith(NOUN_SUFFIXES):
        return ("fail", f'"{name}" is a noun phrase ("{tokens[0]} ... {tokens[-1]}"), not Verb + Noun; '
                f'"{tokens[0]}" is not an action verb.', "Rewrite with a leading action verb, e.g. Register User.")
    return ("needs_review", f'"{tokens[0]}" is not in the built-in action-verb list, so a program cannot '
            "confirm it is a verb.", "")


def _f(rule: str, status: str, severity: str, element: str, evidence: str, explanation: str,
       recommendation: str = "", review: bool = False) -> Finding:
    return Finding(category="uc_diagram", severity=severity, explanation=explanation,
                   evidence_quote=evidence, recommendation=recommendation, detected_by="rule",
                   rule_id=rule, checker="uml_rules", method="rule", status=status, element=element,
                   review_required=review or status == "needs_review")


def _name(model: UseCaseModel, eid: str) -> str:
    el = model.element(eid)
    return el.name if el else f"<unknown {eid}>"


def _find_cycle(edges: dict[str, set[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def dfs(node: str):
        state[node] = 1
        stack.append(node)
        for nxt in edges.get(node, ()):
            if state.get(nxt, 0) == 1:
                return stack[stack.index(nxt):] + [nxt]
            if state.get(nxt, 0) == 0:
                found = dfs(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for n in list(edges):
        if state.get(n, 0) == 0:
            cyc = dfs(n)
            if cyc:
                return cyc
    return None


def validate_model(model: UseCaseModel) -> list[Finding]:
    """Run every UCD rule. Returns findings of ALL statuses (pass entries included)."""
    out: list[Finding] = []
    actor_ids = {a.id for a in model.actors}
    uc_ids = {u.id for u in model.use_cases}

    for lim in model.limitations:
        out.append(_f("UCD-Q03", "needs_review", "high", "diagram", lim,
                      f"Diagram limitation: {lim}. ReqCheck does not guess unreadable parts.",
                      "Provide a clearer image or structured input."))

    # ---- system boundary ------------------------------------------------------------------
    if not model.has_boundary:
        out.append(_f("UCD-B01", "fail", "medium", "system boundary", "(no boundary drawn)",
                      "No system boundary is shown.", "Draw a rectangle around the use cases and label it."))
    elif not model.system_name.strip():
        out.append(_f("UCD-B01", "fail", "medium", "system boundary", "(unnamed)",
                      "The system boundary has no name.", "Name the system."))
    else:
        out.append(_f("UCD-B01", "pass", "low", "system boundary", model.system_name,
                      "A named system boundary exists."))
    for uc in model.use_cases:
        if not uc.inside_boundary and model.has_boundary:
            out.append(_f("UCD-B02", "fail", "medium", uc.name, uc.name,
                          "This use case is drawn outside the system boundary.", "Move it inside."))
    for a in model.actors:
        if a.inside_boundary and model.has_boundary:
            out.append(_f("UCD-B02", "fail", "medium", a.name, a.name,
                          "This actor is drawn inside the system boundary; actors are external.",
                          "Move it outside the boundary."))

    # ---- actors ---------------------------------------------------------------------------
    for a in model.actors:
        tokens = _tokens(a.name)
        if not tokens:
            out.append(_f("UCD-A01", "fail", "high", a.id, "", "An actor has no name.", "Name the actor."))
            continue
        if a.kind == "internal_component":
            out.append(_f("UCD-A02", "fail", "high", a.name, a.name,
                          "This actor is modelled as an internal component of the system; actors must be "
                          "external to it.", "Remove it from the actors or model it as a use case/subsystem."))
        elif tokens[0].lower() in VERBS | VAGUE_VERBS and len(tokens) > 1:
            out.append(_f("UCD-A02", "warning", "medium", a.name, a.name,
                          "This actor name looks like an action (verb + noun), i.e. a use case drawn as an actor.",
                          "Actors are roles or external systems (e.g. Customer, Payment Gateway).", review=True))
        else:
            out.append(_f("UCD-A02", "pass", "low", a.name, a.name,
                          "The name has the shape of a role/external-system noun. (Shape check only.)"))
    names = [a.name.strip().lower() for a in model.actors]
    for n in {x for x in names if names.count(x) > 1}:
        out.append(_f("UCD-A01", "warning", "low", n, n, "Duplicate actor name.", "Merge or distinguish them."))

    # ---- use-case names -------------------------------------------------------------------
    for uc in model.use_cases:
        status, why, suggestion = check_use_case_name(uc.name)
        out.append(_f("UCD-U01" if status != "warning" or "joins" not in why else "UCD-U04",
                      status, {"fail": "medium", "warning": "low"}.get(status, "low"),
                      uc.name, uc.name, why, suggestion))
        if status == "warning" and "vague verb" in why:
            out[-1].rule_id = "UCD-U02"
    norm = [(u, re.sub(r"\s+", " ", u.name.strip().lower())) for u in model.use_cases]
    seen: set[tuple[str, str]] = set()
    for i, (u1, n1) in enumerate(norm):
        for u2, n2 in norm[i + 1:]:
            ratio = SequenceMatcher(None, n1, n2).ratio()
            if n1 == n2:
                out.append(_f("UCD-U03", "fail", "medium", u1.name, f'"{u1.name}" / "{u2.name}"',
                              "Duplicate use-case name.", "Merge the duplicates or rename one."))
            elif ratio >= 0.9 and (n1, n2) not in seen:
                seen.add((n1, n2))
                out.append(_f("UCD-U03", "warning", "low", u1.name, f'"{u1.name}" / "{u2.name}"',
                              f"Near-duplicate use-case names (similarity {ratio:.2f}).",
                              "Check whether they describe the same goal.", review=True))
    # use case drawn as actor (a role-noun name used as use case is caught by U01); actor/use-case name clash
    for a in model.actors:
        if a.name.strip().lower() in {n for _, n in norm}:
            out.append(_f("UCD-U06", "fail", "high", a.name, a.name,
                          "The same name is used for an actor and a use case.", "Rename one of them."))

    # ---- relationships --------------------------------------------------------------------
    include_edges: dict[str, set[str]] = {}
    gen_edges: dict[str, set[str]] = {}
    for r in model.relationships:
        label = f'{r.type}: "{_name(model, r.source)}" -> "{_name(model, r.target)}"'
        src_actor, tgt_actor = r.source in actor_ids, r.target in actor_ids
        src_uc, tgt_uc = r.source in uc_ids, r.target in uc_ids
        if not (src_actor or src_uc) or not (tgt_actor or tgt_uc):
            out.append(_f("UCD-R09", "fail", "high", r.id, label,
                          "The connection refers to an element that does not exist in the model.",
                          "Fix the connection ends."))
            continue
        if r.unclear:
            out.append(_f("UCD-Q02", "needs_review", "medium", r.id, label,
                          "The extraction could not read this connection reliably (type, ends or direction).",
                          "Confirm it manually.", review=True))
            continue
        if r.source == r.target:
            out.append(_f("UCD-R09", "fail", "medium", r.id, label, "An element is connected to itself.",
                          "Remove the self-connection."))
            continue

        if r.type == "association":
            if src_actor != tgt_actor:           # actor <-> use case
                out.append(_f("UCD-R01", "pass", "low", r.id, label, "Actor-to-use-case association."))
            elif src_uc and tgt_uc:
                out.append(_f("UCD-R01", "warning", "medium", r.id, label,
                              "Plain association between two use cases; UML uses include/extend/generalization here.",
                              "Replace with the intended relationship type.", review=True))
            else:
                out.append(_f("UCD-R01", "warning", "low", r.id, label,
                              "Association between two actors is unusual in a use-case diagram.",
                              "Use generalization if one actor is a kind of the other.", review=True))
        elif r.type in ("include", "extend"):
            rule = "UCD-R02" if r.type == "include" else "UCD-R03"
            if not (src_uc and tgt_uc):
                out.append(_f("UCD-R07", "fail", "high", r.id, label,
                              f"<<{r.type}>> may only connect two use cases, not an actor.",
                              "Connect the actor to a use case with an association instead."))
                continue
            problems = False
            if r.base:
                expected_base = r.source if r.type == "include" else r.target
                if r.base != expected_base:
                    problems = True
                    out.append(_f(rule, "fail", "high", r.id, label,
                                  f'The base use case was confirmed as "{_name(model, r.base)}", but the arrow '
                                  + ("must point FROM the base (including) use case TO the included one."
                                     if r.type == "include" else
                                     "must point FROM the extending use case TO the base one.")
                                  + " The direction is reversed.",
                                  "Reverse the arrow."))
            else:
                out.append(_f(rule, "needs_review", "medium", r.id, label,
                              "Direction cannot be verified because the base use case was not confirmed.",
                              "Confirm which use case is the base.", review=True))
                problems = True
            if r.type == "include" and r.behavior == "optional":
                problems = True
                out.append(_f("UCD-R04", "fail", "medium", r.id, label,
                              "<<include>> means mandatory reused behaviour, but this behaviour was marked optional.",
                              "Use <<extend>> for optional or conditional behaviour."))
            if r.type == "extend":
                if r.behavior == "mandatory":
                    problems = True
                    out.append(_f("UCD-R04", "fail", "medium", r.id, label,
                                  "<<extend>> means optional/conditional behaviour, but this behaviour was marked mandatory.",
                                  "Use <<include>> for mandatory behaviour."))
                if not (r.condition.strip() or r.extension_point.strip()):
                    out.append(_f("UCD-R05", "warning", "low", r.id, label,
                                  "No extension point or condition is given for this <<extend>>.",
                                  "State when the extension happens."))
            if r.type == "include":
                include_edges.setdefault(r.source, set()).add(r.target)
            if not problems:
                out.append(_f(rule, "pass", "low", r.id, label, f"<<{r.type}>> direction is consistent with the confirmed base."))
        elif r.type == "generalization":
            if src_actor and tgt_actor:
                out.append(_f("UCD-A03", "pass", "low", r.id, label, "Valid actor generalization (child -> parent)."))
            elif src_uc and tgt_uc:
                out.append(_f("UCD-R06", "pass", "low", r.id, label, "Valid use-case generalization (child -> parent)."))
            else:
                out.append(_f("UCD-R06", "fail", "high", r.id, label,
                              "Generalization must connect two actors or two use cases, not one of each.",
                              "Use an association between an actor and a use case."))
                continue
            gen_edges.setdefault(r.source, set()).add(r.target)
        else:
            out.append(_f("UCD-R09", "fail", "medium", r.id, label, f"Unknown relationship type '{r.type}'.", ""))

    cyc = _find_cycle(include_edges)
    if cyc:
        out.append(_f("UCD-R08", "fail", "high", "include cycle", " -> ".join(_name(model, c) for c in cyc),
                      "<<include>> relationships form a cycle.", "Break the cycle."))
    cyc = _find_cycle(gen_edges)
    if cyc:
        out.append(_f("UCD-R06", "fail", "high", "generalization cycle", " -> ".join(_name(model, c) for c in cyc),
                      "Generalization hierarchy contains a cycle.", "Break the cycle."))

    # ---- unconnected elements (context-dependent => Needs Review, never auto-fail) ----------
    connected = {r.source for r in model.relationships} | {r.target for r in model.relationships}
    for item in (*model.actors, *model.use_cases):
        if item.id not in connected:
            out.append(_f("UCD-Q01", "needs_review", "low", item.name, item.name,
                          "This element has no connections. That may be intentional (e.g. a partial diagram).",
                          "Confirm it is meant to be isolated.", review=True))
    return out


def problems(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.status != "pass"]
