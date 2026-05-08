from __future__ import annotations

from pathlib import Path

from bpg_pgs_validator.bpg_loader import load_bpg
from conftest import create_bpg_container, write_bpg_dir


def test_load_bpg_directory_normalizes_nodes_and_edges(tmp_path: Path) -> None:
    data = write_bpg_dir(tmp_path / "graph")

    graph = load_bpg(data)

    assert graph.node_count == 2
    assert graph.edge_count == 1
    assert graph.nodes[0].id == "1"
    assert graph.nodes[0].labels == ("Person",)
    assert graph.nodes[0].properties["name"] == ("Alice",)
    assert graph.edges[0].source == "1"
    assert graph.edges[0].target == "2"
    assert graph.edges[0].labels == ("knows",)


def test_load_bpg_container_created_by_project_tool(tmp_path: Path) -> None:
    data_dir = write_bpg_dir(tmp_path / "graph")
    container = create_bpg_container(data_dir, tmp_path / "graph.bpg")

    graph = load_bpg(container)

    assert graph.node_count == 2
    assert graph.edge_count == 1
    assert graph.edges[0].properties["since"] == ("2020",)
