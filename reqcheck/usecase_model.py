"""Structured use-case diagram model.

Direction convention (single source of truth, matches UML arrow direction):
  Relationship.source -> Relationship.target means the arrow points from source to target.
    include        : source = INCLUDING (base) use case,  target = INCLUDED use case
    extend         : source = EXTENDING use case,        target = BASE use case
    generalization : source = CHILD,                     target = PARENT (hollow triangle at target)
    association    : undirected; source/target order carries no meaning

An image is never validated directly. Gemini (or the user) fills this model, the user confirms it,
and only the confirmed model is checked by the deterministic rules in checkers/uml_rules.py.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields


@dataclass
class Actor:
    id: str
    name: str
    kind: str = "human"            # human | external_system | internal_component | unknown
    role: str = "unknown"          # primary | supporting | unknown
    inside_boundary: bool = False  # actors must be outside the system boundary


@dataclass
class UseCase:
    id: str
    name: str
    inside_boundary: bool = True


@dataclass
class Relationship:
    id: str
    type: str                      # association | include | extend | generalization
    source: str                    # element id (arrow tail)
    target: str                    # element id (arrow head)
    stereotype: str = ""           # text label as drawn, e.g. "<<include>>"
    condition: str = ""            # extend: condition text
    extension_point: str = ""      # extend: named extension point
    base: str = ""                 # id of the use case the modeller confirms is the BASE one
    behavior: str = ""             # "" | mandatory | optional  (confirmed by a human / the spec)
    unclear: bool = False          # extraction could not read this connection reliably


@dataclass
class UseCaseModel:
    system_name: str = ""
    actors: list[Actor] = field(default_factory=list)
    use_cases: list[UseCase] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    has_boundary: bool = True
    source: str = "structured"     # structured | image-extracted
    limitations: list[str] = field(default_factory=list)   # e.g. "low resolution"

    def element(self, element_id: str):
        for item in (*self.actors, *self.use_cases):
            if item.id == element_id:
                return item
        return None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "UseCaseModel":
        def build(klass, items):
            names = {f.name for f in fields(klass)}
            return [klass(**{k: v for k, v in i.items() if k in names}) for i in items or []]
        return cls(system_name=data.get("system_name", ""), actors=build(Actor, data.get("actors")),
                   use_cases=build(UseCase, data.get("use_cases")),
                   relationships=build(Relationship, data.get("relationships")),
                   has_boundary=data.get("has_boundary", True), source=data.get("source", "structured"),
                   limitations=list(data.get("limitations", [])))
