from __future__ import annotations

import sys
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

PROPERTY_TYPE = pa.list_(
    pa.struct(
        [
            pa.field("key", pa.string()),
            pa.field("values", pa.list_(pa.string())),
        ]
    )
)

NODE_SCHEMA = pa.schema(
    [
        pa.field("id", pa.int64(), nullable=False),
        pa.field("label", pa.list_(pa.string())),
        pa.field("properties", PROPERTY_TYPE),
    ]
)

EDGE_SCHEMA = pa.schema(
    [
        pa.field("id", pa.int64(), nullable=False),
        pa.field("source_node_id", pa.int64(), nullable=False),
        pa.field("target_node_id", pa.int64(), nullable=False),
        pa.field("label", pa.list_(pa.string())),
        pa.field("properties", PROPERTY_TYPE),
    ]
)

PERSON_SCHEMA = """
CREATE GRAPH TYPE PersonGraph STRICT {
  (PersonType: Person {name STRING, OPTIONAL age INT}),
  (:PersonType)-[KnowsType: knows {since INT}]->(:PersonType)
}
"""


def write_bpg_dir(
    path: Path,
    *,
    nodes: list[dict] | None = None,
    edges: list[dict] | None = None,
) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    nodes = nodes if nodes is not None else valid_nodes()
    edges = edges if edges is not None else valid_edges()
    pq.write_table(pa.Table.from_pylist(nodes, schema=NODE_SCHEMA), path / "nodes.parquet")
    pq.write_table(pa.Table.from_pylist(edges, schema=EDGE_SCHEMA), path / "edges.parquet")
    return path


def create_bpg_container(source_dir: Path, output_path: Path) -> Path:
    project_src = Path.cwd() / "projects" / "bpg-container" / "src"
    sys.path.insert(0, str(project_src))
    try:
        from bpg_container import create_bpg
    finally:
        sys.path.pop(0)

    create_bpg(
        source_dir / "nodes.parquet",
        source_dir / "edges.parquet",
        output_path,
        overwrite=True,
    )
    return output_path


def valid_nodes() -> list[dict]:
    return [
        {
            "id": 1,
            "label": ["Person"],
            "properties": [
                {"key": "name", "values": ["Alice"]},
                {"key": "age", "values": ["30"]},
            ],
        },
        {
            "id": 2,
            "label": ["Person"],
            "properties": [{"key": "name", "values": ["Bob"]}],
        },
    ]


def valid_edges() -> list[dict]:
    return [
        {
            "id": 1,
            "source_node_id": 1,
            "target_node_id": 2,
            "label": ["knows"],
            "properties": [{"key": "since", "values": ["2020"]}],
        }
    ]
