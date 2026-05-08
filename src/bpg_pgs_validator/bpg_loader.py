from __future__ import annotations

import binascii
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from .errors import DataInputError
from .model import BpgEdge, BpgGraph, BpgNode, PropertyValues

BPG_MAGIC = b"BPG" + bytes(5)
BPG_HEADER_SIZE = 256
BPG_CRC_SIZE = 4
BPG_HEADER_STRUCT = struct.Struct("<8sHHIQQQQQQ48s8s48s8s48s8s24s")


def load_bpg(path: str | Path) -> BpgGraph:
    source = Path(path)
    if source.is_dir():
        return load_bpg_directory(source)
    if source.is_file() and source.suffix.lower() == ".bpg":
        return load_bpg_container(source)
    raise DataInputError(f"unsupported BPG input path: {source}")


def load_bpg_directory(path: str | Path) -> BpgGraph:
    directory = Path(path)
    nodes_path = directory / "nodes.parquet"
    edges_path = directory / "edges.parquet"
    if not nodes_path.is_file():
        raise DataInputError(f"BPG directory is missing required file: {nodes_path}")
    if not edges_path.is_file():
        raise DataInputError(f"BPG directory is missing required file: {edges_path}")
    try:
        nodes = pq.read_table(nodes_path)
        edges = pq.read_table(edges_path)
    except (pa.ArrowInvalid, pa.ArrowIOError, OSError) as exc:
        raise DataInputError(f"cannot read BPG Parquet files from {directory}: {exc}") from exc
    return graph_from_tables(nodes, edges)


def load_bpg_container(path: str | Path) -> BpgGraph:
    container = Path(path)
    try:
        data = container.read_bytes()
    except OSError as exc:
        raise DataInputError(f"cannot read BPG container {container}: {exc}") from exc

    if len(data) < BPG_HEADER_SIZE + BPG_CRC_SIZE:
        raise DataInputError(f"BPG container is too small: {container}")
    header = _parse_container_header(data[:BPG_HEADER_SIZE], path=container)
    _validate_container(data, header, path=container)

    nodes_bytes = data[header["nodes_offset"] : header["nodes_offset"] + header["nodes_size"]]
    edges_bytes = data[header["edges_offset"] : header["edges_offset"] + header["edges_size"]]
    try:
        with TemporaryDirectory(prefix="bpg-pgs-validator-") as tmp:
            tmp_path = Path(tmp)
            nodes_path = tmp_path / "nodes.parquet"
            edges_path = tmp_path / "edges.parquet"
            nodes_path.write_bytes(nodes_bytes)
            edges_path.write_bytes(edges_bytes)
            nodes = pq.read_table(nodes_path)
            edges = pq.read_table(edges_path)
    except (pa.ArrowInvalid, pa.ArrowIOError, OSError) as exc:
        message = f"cannot read Parquet payloads from BPG container {container}: {exc}"
        raise DataInputError(message) from exc
    return graph_from_tables(nodes, edges)


def graph_from_tables(nodes_table: pa.Table, edges_table: pa.Table) -> BpgGraph:
    _require_columns(nodes_table, ("id", "label", "properties"), "nodes")
    _require_columns(edges_table, ("id", "source_node_id", "target_node_id"), "edges")

    nodes = tuple(_node_from_row(row) for row in nodes_table.to_pylist())
    edges = tuple(_edge_from_row(row) for row in edges_table.to_pylist())
    return BpgGraph(nodes=nodes, edges=edges)


def _node_from_row(row: dict[str, Any]) -> BpgNode:
    return BpgNode(
        id=_string_id(row.get("id")),
        labels=_normalize_labels(row.get("label")),
        properties=_normalize_properties(row.get("properties")),
    )


def _edge_from_row(row: dict[str, Any]) -> BpgEdge:
    return BpgEdge(
        id=_string_id(row.get("id")) if row.get("id") is not None else None,
        source=_string_id(row.get("source_node_id")),
        target=_string_id(row.get("target_node_id")),
        labels=_normalize_labels(row.get("label")),
        properties=_normalize_properties(row.get("properties")),
    )


def _normalize_labels(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list | tuple):
        return tuple(str(item) for item in value if item is not None)
    return (str(value),)


def _normalize_properties(value: object) -> dict[str, PropertyValues]:
    if value is None:
        return {}
    if not isinstance(value, list | tuple):
        raise DataInputError("BPG properties column must contain lists of key/values structs")
    properties: dict[str, PropertyValues] = {}
    for item in value:
        if item is None:
            continue
        if not isinstance(item, dict) or "key" not in item:
            raise DataInputError("BPG property entry must contain a key field")
        key = str(item["key"])
        raw_values = item.get("values")
        if raw_values is None:
            values: PropertyValues = ()
        elif isinstance(raw_values, list | tuple):
            values = tuple(raw_values)
        else:
            values = (raw_values,)
        if key in properties:
            properties[key] = (*properties[key], *values)
        else:
            properties[key] = values
    return properties


def _string_id(value: object) -> str:
    if value is None:
        raise DataInputError("BPG id columns must not contain null values")
    return str(value)


def _require_columns(table: pa.Table, columns: tuple[str, ...], table_name: str) -> None:
    missing = [column for column in columns if column not in table.column_names]
    if missing:
        raise DataInputError(
            f"{table_name}.parquet is missing required column(s): {', '.join(missing)}"
        )


def _parse_container_header(raw: bytes, *, path: Path) -> dict[str, int | bytes]:
    if len(raw) != BPG_HEADER_SIZE:
        raise DataInputError(f"BPG header must be {BPG_HEADER_SIZE} bytes: {path}")
    unpacked = BPG_HEADER_STRUCT.unpack(raw)
    return {
        "magic": unpacked[0],
        "version_major": unpacked[1],
        "version_minor": unpacked[2],
        "header_size": unpacked[3],
        "metadata_size": unpacked[4],
        "nodes_size": unpacked[5],
        "edges_size": unpacked[6],
        "metadata_offset": unpacked[7],
        "nodes_offset": unpacked[8],
        "edges_offset": unpacked[9],
    }


def _validate_container(data: bytes, header: dict[str, int | bytes], *, path: Path) -> None:
    if header["magic"] != BPG_MAGIC:
        raise DataInputError(f"invalid BPG magic header: {path}")
    if header["header_size"] != BPG_HEADER_SIZE:
        raise DataInputError(f"unsupported BPG header size in {path}: {header['header_size']}")
    if header["nodes_size"] == 0 or header["edges_size"] == 0:
        raise DataInputError(f"BPG container must contain nodes and edges payloads: {path}")

    expected_size = (
        int(header["header_size"])
        + int(header["metadata_size"])
        + int(header["nodes_size"])
        + int(header["edges_size"])
        + BPG_CRC_SIZE
    )
    if len(data) != expected_size:
        raise DataInputError(
            f"BPG container size mismatch in {path}: expected {expected_size}, got {len(data)}"
        )
    stored_crc = struct.unpack("<I", data[-BPG_CRC_SIZE:])[0]
    computed_crc = binascii.crc32(data[:-BPG_CRC_SIZE]) & 0xFFFFFFFF
    if stored_crc != computed_crc:
        raise DataInputError(f"BPG container CRC32 mismatch: {path}")
