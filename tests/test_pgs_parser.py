from __future__ import annotations

import pytest

from bpg_pgs_validator.errors import SchemaParseError
from bpg_pgs_validator.pgs_parser import parse_pgschema
from conftest import PERSON_SCHEMA


def test_parse_pg_schema_graph_type() -> None:
    schema = parse_pgschema(PERSON_SCHEMA)

    assert "PersonType" in schema.node_types
    assert "KnowsType" in schema.edge_types
    assert schema.default_graph_type().strict


def test_parse_pg_schema_reports_syntax_error() -> None:
    with pytest.raises(SchemaParseError):
        parse_pgschema("CREATE GRAPH TYPE G STRICT {")
