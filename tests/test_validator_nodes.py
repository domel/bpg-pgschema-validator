from __future__ import annotations

import pyarrow as pa

from bpg_pgs_validator.bpg_loader import graph_from_tables
from bpg_pgs_validator.pgs_parser import parse_pgschema
from bpg_pgs_validator.validator import validate_graph
from conftest import NODE_SCHEMA, PERSON_SCHEMA, valid_edges, valid_nodes


def _graph(nodes: list[dict]):
    nodes_table = pa.Table.from_pylist(nodes, schema=NODE_SCHEMA)
    from conftest import EDGE_SCHEMA

    edges_table = pa.Table.from_pylist(valid_edges(), schema=EDGE_SCHEMA)
    return graph_from_tables(nodes_table, edges_table)


def _error_kinds(nodes: list[dict]) -> list[str]:
    result = validate_graph(_graph(nodes), parse_pgschema(PERSON_SCHEMA))
    return [error.kind for error in result.errors]


def test_valid_node_properties_pass() -> None:
    result = validate_graph(_graph(valid_nodes()), parse_pgschema(PERSON_SCHEMA))

    assert result.valid
    assert result.summary.nodes_checked == 2


def test_missing_required_node_property_is_reported() -> None:
    nodes = valid_nodes()
    nodes[0]["properties"] = [{"key": "age", "values": ["30"]}]

    assert "node_property_missing" in _error_kinds(nodes)


def test_wrong_node_property_type_is_reported() -> None:
    nodes = valid_nodes()
    nodes[0]["properties"] = [
        {"key": "name", "values": ["Alice"]},
        {"key": "age", "values": ["not-int"]},
    ]

    assert "node_property_type_mismatch" in _error_kinds(nodes)


def test_unknown_node_label_is_reported() -> None:
    nodes = valid_nodes()
    nodes[0]["label"] = ["Person", "Company"]

    assert "node_label_unknown" in _error_kinds(nodes)
