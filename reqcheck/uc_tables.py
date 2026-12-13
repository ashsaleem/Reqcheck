"""Convert a UseCaseModel to/from editable tables (names instead of ids) for the review screen."""
from __future__ import annotations

import pandas as pd

from .usecase_model import Actor, Relationship, UseCase, UseCaseModel

REL_TYPES = ["association", "include", "extend", "generalization"]
ACTOR_KINDS = ["human", "external_system", "internal_component", "unknown"]
BEHAVIOR = ["", "mandatory", "optional"]


def model_to_frames(model: UseCaseModel) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    name = lambda eid: getattr(model.element(eid), "name", eid)      # noqa: E731
    actors = pd.DataFrame([{"Name": a.name, "Kind": a.kind, "Inside boundary": a.inside_boundary} for a in model.actors],
                          columns=["Name", "Kind", "Inside boundary"])
    ucs = pd.DataFrame([{"Name": u.name, "Inside boundary": u.inside_boundary} for u in model.use_cases],
                       columns=["Name", "Inside boundary"])
    rels = pd.DataFrame([{"Type": r.type, "From (arrow tail)": name(r.source), "To (arrow head)": name(r.target),
                          "Base use case": name(r.base) if r.base else "", "Behaviour": r.behavior,
                          "Condition / extension point": r.condition or r.extension_point, "Unclear": r.unclear}
                         for r in model.relationships],
                        columns=["Type", "From (arrow tail)", "To (arrow head)", "Base use case", "Behaviour",
                                 "Condition / extension point", "Unclear"])
    return actors, ucs, rels


def _s(value) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value).strip()


def frames_to_model(system_name: str, has_boundary: bool, actors: pd.DataFrame, ucs: pd.DataFrame,
                    rels: pd.DataFrame, limitations: list[str] | None = None, source: str = "structured") -> UseCaseModel:
    model = UseCaseModel(system_name=system_name.strip(), has_boundary=has_boundary, source=source,
                         limitations=list(limitations or []))
    by_name: dict[str, str] = {}
    for i, row in enumerate(actors.to_dict("records"), start=1):
        if _s(row.get("Name")):
            model.actors.append(Actor(f"A{i}", _s(row["Name"]), _s(row.get("Kind")) or "unknown",
                                      inside_boundary=bool(row.get("Inside boundary", False))))
            by_name.setdefault(_s(row["Name"]), f"A{i}")
    for i, row in enumerate(ucs.to_dict("records"), start=1):
        if _s(row.get("Name")):
            model.use_cases.append(UseCase(f"U{i}", _s(row["Name"]), bool(row.get("Inside boundary", True))))
            by_name.setdefault(_s(row["Name"]), f"U{i}")
    for i, row in enumerate(rels.to_dict("records"), start=1):
        t = _s(row.get("Type"))
        if not t:
            continue
        extra = _s(row.get("Condition / extension point"))
        model.relationships.append(Relationship(
            f"R{i}", t, by_name.get(_s(row.get("From (arrow tail)")), _s(row.get("From (arrow tail)"))),
            by_name.get(_s(row.get("To (arrow head)")), _s(row.get("To (arrow head)"))),
            base=by_name.get(_s(row.get("Base use case")), ""), behavior=_s(row.get("Behaviour")),
            condition=extra if t == "extend" else "", unclear=bool(row.get("Unclear", False))))
    return model
