"""Tests for DAG validation, cycle detection, and SHA-256 content-addressed partial caching."""

from __future__ import annotations

from pathlib import Path

import pytest

from prismaudio.config import Settings
from prismaudio.dag import GraphValidationError, run_graph, validate_and_sort
from prismaudio.models import GraphEdge, GraphNode, GraphSpec
from prismaudio.processors import register_all

register_all()


def _settings(tmp_path: Path) -> Settings:
    s = Settings(
        root_dir=tmp_path,
        data_dir=tmp_path,
        uploads_dir=tmp_path / "uploads",
        cache_dir=tmp_path / "cache",
        recipes_dir=tmp_path / "recipes",
        exports_dir=tmp_path / "exports",
    )
    for d in (s.uploads_dir, s.cache_dir, s.recipes_dir, s.exports_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s


def test_cycle_detection_rejects_graph() -> None:
    g = GraphSpec(
        id="cycle",
        nodes=[
            GraphNode(id="a", type="wiener_denoise"),
            GraphNode(id="b", type="hum_notch"),
        ],
        edges=[
            GraphEdge(id="e1", source="a", source_port="audio", target="b", target_port="audio"),
            GraphEdge(id="e2", source="b", source_port="audio", target="a", target_port="audio"),
        ],
    )
    with pytest.raises(GraphValidationError, match="cycle"):
        validate_and_sort(g)


def test_port_type_mismatch_rejected() -> None:
    g = GraphSpec(
        id="badport",
        nodes=[
            GraphNode(id="src", type="synthetic_demo"),
            GraphNode(id="eq", type="parametric_eq"),
        ],
        edges=[
            GraphEdge(id="e1", source="src", source_port="reference_stems", target="eq", target_port="audio"),
        ],
    )
    with pytest.raises(GraphValidationError, match="mismatch"):
        validate_and_sort(g)


def test_content_addressed_cache_and_partial_rerun(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    graph = GraphSpec(
        id="cache-test",
        nodes=[
            GraphNode(id="src", type="synthetic_demo", params={"preset": "clean_studio", "duration_sec": 2.0, "sample_rate": 22050}),
            GraphNode(id="eq", type="parametric_eq", params={"low_db": 2.0}),
            GraphNode(id="norm", type="loudness_norm", params={"target_lufs": -14.0}),
        ],
        edges=[
            GraphEdge(id="e1", source="src", source_port="audio", target="eq", target_port="audio"),
            GraphEdge(id="e2", source="eq", source_port="audio", target="norm", target_port="audio"),
        ],
    )

    # First run: all 3 executed
    r1 = run_graph(graph, settings)
    assert r1.status == "completed"
    assert r1.executed_count == 3
    assert r1.cache_hits == 0

    # Second identical run: all 3 cached
    r2 = run_graph(graph, settings)
    assert r2.status == "completed"
    assert r2.executed_count == 0
    assert r2.cache_hits == 3

    # Change ONLY downstream loudness target -> src & eq stay cached, only norm re-runs!
    graph.nodes[2].params["target_lufs"] = -16.0
    r3 = run_graph(graph, settings)
    assert r3.status == "completed"
    assert r3.cache_hits == 2
    assert r3.executed_count == 1
    assert r3.results["src"].status == "cached"
    assert r3.results["eq"].status == "cached"
    assert r3.results["norm"].status == "executed"
