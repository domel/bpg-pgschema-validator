from __future__ import annotations

import json

import pyarrow as pa

from bpg_pgs_validator.bpg_loader import graph_from_tables
from bpg_pgs_validator.pgs_parser import parse_pgschema
from bpg_pgs_validator.validator import validate_graph
from conftest import EDGE_SCHEMA, NODE_SCHEMA, PERSON_SCHEMA, valid_edges, valid_nodes


def test_json_report_shape_is_stable() -> None:
    nodes = valid_nodes()
    nodes[0]["properties"] = [{"key": "age", "values": ["30"]}]
    graph = graph_from_tables(
        pa.Table.from_pylist(nodes, schema=NODE_SCHEMA),
        pa.Table.from_pylist([], schema=EDGE_SCHEMA),
    )

    payload = validate_graph(graph, parse_pgschema(PERSON_SCHEMA)).to_dict()

    assert json.loads(json.dumps(payload, sort_keys=True)) == payload
    assert payload["valid"] is False
    assert payload["summary"] == {
        "nodes_checked": 2,
        "edges_checked": 0,
        "errors": 1,
        "warnings": 0,
    }
    assert payload["errors"][0]["kind"] == "node_property_missing"


def test_text_report_contains_summary_and_error() -> None:
    nodes = valid_nodes()
    nodes[0]["properties"] = [{"key": "age", "values": ["30"]}]
    graph = graph_from_tables(
        pa.Table.from_pylist(nodes, schema=NODE_SCHEMA),
        pa.Table.from_pylist(valid_edges(), schema=EDGE_SCHEMA),
    )

    text = validate_graph(graph, parse_pgschema(PERSON_SCHEMA)).render_text()

    assert "Validation result: invalid" in text
    assert "Nodes checked: 2" in text
    assert "Missing required property: name" in text
