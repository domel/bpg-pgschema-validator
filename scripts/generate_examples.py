from __future__ import annotations

import binascii
import json
import shutil
import struct
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"

BPG_MAGIC = b"BPG" + bytes(5)
BPG_HEADER_SIZE = 256
BPG_HEADER_STRUCT = struct.Struct("<8sHHIQQQQQQ48s8s48s8s48s8s24s")

LABEL_GQL_TYPE = "list<string>"
PROPERTY_GQL_TYPE = "list<record{key:string,values:list<string>}>"
LABEL_PHYSICAL_TYPE = "LIST<BYTE_ARRAY(STRING)>"
PROPERTY_PHYSICAL_TYPE = "LIST<STRUCT{key:BYTE_ARRAY(STRING),values:LIST<BYTE_ARRAY(STRING)>}>"

LABEL_TYPE = pa.list_(pa.field("element", pa.string(), nullable=False))
PROPERTY_TYPE = pa.list_(
    pa.field(
        "element",
        pa.struct(
            [
                pa.field("key", pa.string(), nullable=False),
                pa.field(
                    "values",
                    pa.list_(pa.field("element", pa.string(), nullable=False)),
                    nullable=False,
                ),
            ]
        ),
        nullable=False,
    )
)

NODE_SCHEMA = pa.schema(
    [
        pa.field("id", pa.int64(), nullable=False, metadata={b"gql:type": b"int64"}),
        pa.field("label", LABEL_TYPE, metadata={b"gql:type": LABEL_GQL_TYPE.encode()}),
        pa.field("properties", PROPERTY_TYPE, metadata={b"gql:type": PROPERTY_GQL_TYPE.encode()}),
    ]
)

EDGE_SCHEMA = pa.schema(
    [
        pa.field("id", pa.int64(), nullable=False, metadata={b"gql:type": b"int64"}),
        pa.field("source_node_id", pa.int64(), nullable=False, metadata={b"gql:type": b"int64"}),
        pa.field("target_node_id", pa.int64(), nullable=False, metadata={b"gql:type": b"int64"}),
        pa.field("label", LABEL_TYPE, metadata={b"gql:type": LABEL_GQL_TYPE.encode()}),
        pa.field("properties", PROPERTY_TYPE, metadata={b"gql:type": PROPERTY_GQL_TYPE.encode()}),
    ]
)

SCHEMA_TEXT = """CREATE GRAPH TYPE PersonGraph STRICT {
  (PersonType: Person {name STRING, OPTIONAL age INT}),
  (CompanyType: Company {name STRING}),
  (:PersonType)-[KnowsType: knows {since INT}]->(:PersonType)
}
"""


def main() -> None:
    EXAMPLES.mkdir(exist_ok=True)
    (EXAMPLES / "schema.pg-schema").write_text(SCHEMA_TEXT, encoding="utf-8")
    _clean_generated_examples()
    (EXAMPLES / "bpg").mkdir(parents=True, exist_ok=True)
    (EXAMPLES / "containers").mkdir(parents=True, exist_ok=True)

    for name, nodes, edges in _cases():
        case_dir = EXAMPLES / "bpg" / name
        case_dir.mkdir(parents=True, exist_ok=True)
        _write_bpg_directory(case_dir, nodes, edges)
        _write_container(case_dir, EXAMPLES / "containers" / f"{name}.bpg")


def _cases() -> list[tuple[str, list[dict], list[dict]]]:
    return [
        ("valid", _valid_nodes(), _valid_edges()),
        (
            "invalid_missing_required_property",
            [
                {"id": 1, "label": ["Person"], "properties": [{"key": "age", "values": ["30"]}]},
                {"id": 2, "label": ["Person"], "properties": [{"key": "name", "values": ["Bob"]}]},
            ],
            [],
        ),
        (
            "invalid_bad_node_property_type",
            [
                {
                    "id": 1,
                    "label": ["Person"],
                    "properties": [
                        {"key": "name", "values": ["Alice"]},
                        {"key": "age", "values": ["not-int"]},
                    ],
                },
                {"id": 2, "label": ["Person"], "properties": [{"key": "name", "values": ["Bob"]}]},
            ],
            [],
        ),
        (
            "invalid_unknown_node_label",
            [
                {"id": 1, "label": ["Alien"], "properties": [{"key": "name", "values": ["Alice"]}]},
                {"id": 2, "label": ["Person"], "properties": [{"key": "name", "values": ["Bob"]}]},
            ],
            [],
        ),
        ("invalid_unknown_edge_label", _valid_nodes(), [_edge(label="likes")]),
        (
            "invalid_bad_edge_endpoint_type",
            [
                {
                    "id": 1,
                    "label": ["Person"],
                    "properties": [{"key": "name", "values": ["Alice"]}],
                },
                {
                    "id": 2,
                    "label": ["Company"],
                    "properties": [{"key": "name", "values": ["ACME"]}],
                },
            ],
            _valid_edges(),
        ),
        ("invalid_bad_edge_property_type", _valid_nodes(), [_edge(since="not-int")]),
        ("invalid_missing_edge_property", _valid_nodes(), [_edge(properties=[])]),
    ]


def _valid_nodes() -> list[dict]:
    return [
        {
            "id": 1,
            "label": ["Person"],
            "properties": [
                {"key": "name", "values": ["Alice"]},
                {"key": "age", "values": ["30"]},
            ],
        },
        {"id": 2, "label": ["Person"], "properties": [{"key": "name", "values": ["Bob"]}]},
    ]


def _valid_edges() -> list[dict]:
    return [_edge()]


def _edge(
    label: str = "knows",
    source: int = 1,
    target: int = 2,
    since: str = "2020",
    properties: list[dict] | None = None,
) -> dict:
    edge_properties = (
        properties if properties is not None else [{"key": "since", "values": [since]}]
    )
    return {
        "id": 1,
        "source_node_id": source,
        "target_node_id": target,
        "label": [label],
        "properties": edge_properties,
    }


def _write_bpg_directory(path: Path, nodes: list[dict], edges: list[dict]) -> None:
    node_table = pa.Table.from_pylist(nodes, schema=NODE_SCHEMA).replace_schema_metadata(
        _file_metadata(_node_manifest())
    )
    edge_table = pa.Table.from_pylist(edges, schema=EDGE_SCHEMA).replace_schema_metadata(
        _file_metadata(_edge_manifest())
    )
    pq.write_table(node_table, path / "nodes.parquet")
    pq.write_table(edge_table, path / "edges.parquet")


def _file_metadata(manifest: dict) -> dict[bytes, bytes]:
    return {
        b"name": b"BPG",
        b"version": b"1.0",
        b"gql": json.dumps(manifest, separators=(",", ":")).encode("utf-8"),
    }


def _node_manifest() -> dict:
    return {
        "version": "1.0.1",
        "columns": {
            "id": {"originalType": "int64", "physical": "INT64", "nullable": False},
            "label": _list_manifest(LABEL_GQL_TYPE, LABEL_PHYSICAL_TYPE),
            "properties": _list_manifest(PROPERTY_GQL_TYPE, PROPERTY_PHYSICAL_TYPE),
        },
    }


def _edge_manifest() -> dict:
    return {
        "version": "1.0.1",
        "columns": {
            "id": {"originalType": "int64", "physical": "INT64", "nullable": False},
            "source_node_id": {
                "originalType": "int64",
                "physical": "INT64",
                "nullable": False,
            },
            "target_node_id": {
                "originalType": "int64",
                "physical": "INT64",
                "nullable": False,
            },
            "label": _list_manifest(LABEL_GQL_TYPE, LABEL_PHYSICAL_TYPE),
            "properties": _list_manifest(PROPERTY_GQL_TYPE, PROPERTY_PHYSICAL_TYPE),
        },
    }


def _list_manifest(original_type: str, physical_type: str) -> dict:
    return {
        "originalType": original_type,
        "physical": physical_type,
        "nullable": True,
        "list": {"elementNullable": False, "depth": 1},
    }


def _write_container(source_dir: Path, output_path: Path) -> None:
    metadata = _metadata_yaml(source_dir.name)
    nodes = (source_dir / "nodes.parquet").read_bytes()
    edges = (source_dir / "edges.parquet").read_bytes()
    header = BPG_HEADER_STRUCT.pack(
        BPG_MAGIC,
        1,
        0,
        BPG_HEADER_SIZE,
        len(metadata),
        len(nodes),
        len(edges),
        BPG_HEADER_SIZE,
        BPG_HEADER_SIZE + len(metadata),
        BPG_HEADER_SIZE + len(metadata) + len(nodes),
        _fixed_text("metadata"),
        _fixed_text("yaml", size=8),
        _fixed_text("nodes"),
        _fixed_text("parquet", size=8),
        _fixed_text("edges"),
        _fixed_text("parquet", size=8),
        bytes(24),
    )
    payload = header + metadata + nodes + edges
    output_path.write_bytes(payload + struct.pack("<I", binascii.crc32(payload) & 0xFFFFFFFF))


def _fixed_text(value: str, *, size: int = 48) -> bytes:
    raw = value.encode("utf-8")
    if len(raw) > size:
        raise ValueError(f"fixed text value is too long: {value}")
    return raw.ljust(size, bytes(1))


def _metadata_yaml(case_name: str) -> bytes:
    return (
        f"graph_name: {case_name}\n"
        "generator: scripts/generate_examples.py\n"
        "schema: examples/schema.pg-schema\n"
    ).encode()


def _clean_generated_examples() -> None:
    for path in (EXAMPLES / "bpg", EXAMPLES / "containers"):
        if path.exists():
            shutil.rmtree(path)


if __name__ == "__main__":
    main()
