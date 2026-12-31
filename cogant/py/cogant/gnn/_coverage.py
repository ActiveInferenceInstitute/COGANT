"""Semantic node coverage shared by both GNN representations."""

from typing import Any

from cogant.schemas.graph import ProgramGraph


def semantic_coverage(graph: ProgramGraph, mappings: dict[str, Any]) -> tuple[int, float]:
    """Return the number and percentage of distinct mapped nodes in this graph."""
    if not graph.nodes:
        return 0, 0.0
    covered = {
        node_id
        for mapping in mappings.values()
        for node_id in getattr(mapping, "graph_fragment_node_ids", ())
        if node_id in graph.nodes
    }
    return len(covered), len(covered) / len(graph.nodes) * 100
