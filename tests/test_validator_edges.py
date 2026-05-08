from __future__ import annotations

import pyarrow as pa

from bpg_pgs_validator.bpg_loader import graph_from_tables
from bpg_pgs_validator.pgs_parser import parse_pgschema
from bpg_pgs_validator.validator import validate_graph
from conftest import EDGE_SCHEMA, NODE_SCHEMA, PERSON_SCHEMA, valid_edges, valid_nodes


def _graph(*, nodes: list[dict] | None = None, edges: list[dict] | None = None):
    nodes_table = pa.Table.from_pylist(nodes or valid_nodes(), schema=NODE_SCHEMA)
    edges_table = pa.Table.from_pylist(edges or valid_edges(), schema=EDGE_SCHEMA)
    return graph_from_tables(nodes_table, edges_table)


def _error_kinds(*, nodes: list[dict] | None = None, edges: list[dict] | None = None) -> list[str]:
    result = validate_graph(_graph(nodes=nodes, edges=edges), parse_pgschema(PERSON_SCHEMA))
    return [error.kind for error in result.errors]


def test_unknown_edge_label_is_reported() -> None:
    edges = valid_edges()
    edges[0]["label"] = ["likes"]

    assert "edge_label_unknown" in _error_kinds(edges=edges)


def test_edge_endpoint_mismatch_is_reported() -> None:
    nodes = valid_nodes()
    nodes[1]["label"] = ["Company"]

    assert "edge_endpoint_mismatch" in _error_kinds(nodes=nodes)


def test_edge_property_type_mismatch_is_reported() -> None:
    edges = valid_edges()
    edges[0]["properties"] = [{"key": "since", "values": ["not-int"]}]

    assert "edge_property_type_mismatch" in _error_kinds(edges=edges)


def test_edge_missing_target_node_is_reported() -> None:
    edges = valid_edges()
    edges[0]["target_node_id"] = 99

    assert "edge_endpoint_unknown" in _error_kinds(edges=edges)
