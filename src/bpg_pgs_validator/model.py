from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

PropertyValues = tuple[object, ...]


@dataclass(frozen=True)
class BpgNode:
    id: str
    labels: tuple[str, ...] = ()
    properties: Mapping[str, PropertyValues] = field(default_factory=dict)


@dataclass(frozen=True)
class BpgEdge:
    id: str | None
    source: str
    target: str
    labels: tuple[str, ...] = ()
    properties: Mapping[str, PropertyValues] = field(default_factory=dict)


@dataclass(frozen=True)
class BpgGraph:
    nodes: Sequence[BpgNode]
    edges: Sequence[BpgEdge]

    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def edge_count(self) -> int:
        return len(self.edges)
