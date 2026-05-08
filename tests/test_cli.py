from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from conftest import PERSON_SCHEMA, create_bpg_container, valid_nodes, write_bpg_dir


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path.cwd() / "src")
    return subprocess.run(
        [sys.executable, "-m", "bpg_pgs_validator", *args],
        check=False,
        cwd=Path.cwd(),
        env=env,
        text=True,
        capture_output=True,
    )


def test_cli_detects_bpg_directory(tmp_path: Path) -> None:
    schema = tmp_path / "schema.pg-schema"
    schema.write_text(PERSON_SCHEMA, encoding="utf-8")
    data = write_bpg_dir(tmp_path / "graph")

    result = _run_cli("--schema", str(schema), "--data", str(data), "--format", "json")
    payload = json.loads(result.stdout)

    assert result.returncode == 0
    assert payload["valid"] is True
    assert payload["summary"]["nodes_checked"] == 2
    assert payload["summary"]["edges_checked"] == 1
    assert result.stderr == ""


def test_cli_validates_bpg_container(tmp_path: Path) -> None:
    schema = tmp_path / "schema.pg-schema"
    schema.write_text(PERSON_SCHEMA, encoding="utf-8")
    data_dir = write_bpg_dir(tmp_path / "graph")
    container = create_bpg_container(data_dir, tmp_path / "graph.bpg")

    result = _run_cli("--schema", str(schema), "--data", str(container))

    assert result.returncode == 0
    assert "Validation result: valid" in result.stdout
    assert "Nodes checked: 2" in result.stdout
    assert result.stderr == ""


def test_cli_invalid_json_output(tmp_path: Path) -> None:
    schema = tmp_path / "schema.pg-schema"
    schema.write_text(PERSON_SCHEMA, encoding="utf-8")
    nodes = valid_nodes()
    nodes[0]["properties"] = [{"key": "age", "values": ["30"]}]
    data = write_bpg_dir(tmp_path / "graph", nodes=nodes)

    result = _run_cli("--schema", str(schema), "--data", str(data), "--format", "json")
    payload = json.loads(result.stdout)

    assert result.returncode == 1
    assert payload["valid"] is False
    assert payload["errors"][0]["kind"] == "node_property_missing"
    assert result.stderr == ""


def test_cli_missing_schema_exits_2_without_traceback(tmp_path: Path) -> None:
    data = tmp_path / "graph"
    data.mkdir()
    (data / "nodes.parquet").write_bytes(b"placeholder")
    (data / "edges.parquet").write_bytes(b"placeholder")

    result = _run_cli("--schema", str(tmp_path / "missing.pgs"), "--data", str(data))

    assert result.returncode == 2
    assert "schema file does not exist" in result.stderr
    assert "Traceback" not in result.stderr


def test_cli_missing_bpg_directory_file_exits_2(tmp_path: Path) -> None:
    schema = tmp_path / "schema.pg-schema"
    schema.write_text("CREATE GRAPH TYPE G STRICT {}", encoding="utf-8")
    data = tmp_path / "graph"
    data.mkdir()
    (data / "nodes.parquet").write_bytes(b"placeholder")

    result = _run_cli("--schema", str(schema), "--data", str(data))

    assert result.returncode == 2
    assert "edges.parquet" in result.stderr


def test_cli_unsupported_file_extension_exits_2(tmp_path: Path) -> None:
    schema = tmp_path / "schema.pg-schema"
    schema.write_text("CREATE GRAPH TYPE G STRICT {}", encoding="utf-8")
    data = tmp_path / "graph.txt"
    data.write_text("not bpg", encoding="utf-8")

    result = _run_cli("--schema", str(schema), "--data", str(data))

    assert result.returncode == 2
    assert "unsupported data file extension" in result.stderr
