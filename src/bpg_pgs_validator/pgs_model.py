from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TypeReference:
    name: str


LabelExpression = str | TypeReference | tuple[Any, ...] | None


@dataclass(frozen=True)
class PropertySpec:
    name: str
    type_name: str
    optional: bool = False


@dataclass(frozen=True)
class LabelPropertySpec:
    labels: LabelExpression = None
    label_open: bool = False
    properties: tuple[PropertySpec, ...] = ()
    property_open: bool = False
    label_spec_present: bool = False
    property_spec_present: bool = False


@dataclass(frozen=True)
class NodeType:
    name: str
    spec: LabelPropertySpec
    abstract: bool = False


@dataclass(frozen=True)
class EdgeType:
    name: str
    spec: LabelPropertySpec
    source: LabelPropertySpec
    target: LabelPropertySpec
    abstract: bool = False


@dataclass(frozen=True)
class GraphType:
    name: str
    form: str
    elements: tuple[str | NodeType | EdgeType, ...] = ()

    @property
    def strict(self) -> bool:
        return self.form.upper() == "STRICT"


@dataclass(frozen=True)
class GraphSchema:
    node_types: dict[str, NodeType] = field(default_factory=dict)
    edge_types: dict[str, EdgeType] = field(default_factory=dict)
    graph_types: tuple[GraphType, ...] = ()

    def default_graph_type(self) -> GraphType:
        if self.graph_types:
            return self.graph_types[0]
        elements: list[str] = [*self.node_types, *self.edge_types]
        return GraphType("default", "STRICT", tuple(elements))
