"""Compare ranked graph reports with an independent directed-multiset oracle."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cogant.api._run_graph import compare_graphs, summarize_graph

pytestmark = pytest.mark.property
type Edge = tuple[int, str, int]
type Report = dict[str, Any]
type Case = tuple[set[int], list[Edge], dict[int, set[str]]]


@st.composite
def _cases(draw: st.DrawFn) -> Case:
    nodes = draw(st.sets(st.integers(0, 12), min_size=1, max_size=10))
    ref = st.sampled_from(sorted(nodes))
    edge = st.tuples(ref, st.sampled_from(["calls", "reads", "writes"]), ref)
    edges = draw(st.lists(edge, max_size=34))
    roles = draw(
        st.dictionaries(
            ref, st.sets(st.sampled_from(["action", "observation", "constraint"]), max_size=3)
        )
    )
    return nodes, edges, roles


def _bundle(case: Case, prefix: str, *, reverse: bool = False) -> Report:
    nodes, edges, roles = case
    rows = {
        prefix + str(i): {"kind": "function", "qualified_name": f"module.f{i}", "path": "module.py"}
        for i in sorted(nodes, reverse=reverse)
    }
    links = {
        str(j): {"kind": kind, "source_id": prefix + str(a), "target_id": prefix + str(b)}
        for j, (a, kind, b) in enumerate(reversed(edges) if reverse else edges)
    }
    mappings = {
        f"{i}:{role}": {
            "kind": role,
            "confidence_tier": "static_only",
            "graph_fragment_node_ids": [prefix + str(i)],
        }
        for i, assignments in roles.items()
        for role in sorted(assignments)
    }
    return {
        "artifacts": {
            "_program_graph": {"nodes": rows, "edges": links},
            "_semantic_mappings": mappings,
        }
    }


@given(_cases(), _cases())
@settings(max_examples=150, derandomize=True, deadline=None)
def test_multiset_delta_is_independent_of_ids_and_iteration_order(
    before: Case, after: Case
) -> None:
    a, b = _bundle(before, "old"), _bundle(after, "new")
    left, right = Counter(before[1]), Counter(after[1])
    result = compare_graphs(a, b)
    assert result == compare_graphs(
        _bundle(before, "x", reverse=True), _bundle(after, "y", reverse=True)
    )
    assert result["added_nodes"] == len(after[0] - before[0])
    assert result["removed_nodes"] == len(before[0] - after[0])
    assert result["added_edges"] == (right - left).total()
    assert result["removed_edges"] == (left - right).total()
    changes = sum(before[2].get(n, set()) != after[2].get(n, set()) for n in before[0] & after[0])
    assert result["role_changes"] == changes
    grouped = len(before[0] ^ after[0]) + len(right - left) + len(left - right) + changes
    assert result["truncated"] == (grouped > 40)
    assert len(result["changes"]) == min(40, grouped)
    inverse = compare_graphs(b, a)
    assert inverse["added_edges"] == result["removed_edges"]
    assert inverse["removed_edges"] == result["added_edges"]
    assert inverse["role_changes"] == changes


@given(_cases())
@settings(max_examples=100, derandomize=True, deadline=None)
def test_preview_preserves_all_small_graph_relationships(case: Case) -> None:
    graph = summarize_graph(_bundle(case, "n"))
    nodes, edges, roles = case
    assert graph["nodes"] == len(nodes)
    assert graph["edges"] == len(edges)
    assert graph["mapped_nodes"] == sum(bool(v) for v in roles.values())
    preview = graph["preview"]
    ids = [int(n["symbol"].split(".f")[1]) for n in preview["nodes"]]
    assert set(ids) == nodes
    recovered = Counter(
        {(ids[e["source"]], e["kind"], ids[e["target"]]): e["count"] for e in preview["edges"]}
    )
    assert recovered == Counter(edges)
    assert sum(row["incoming"] for row in preview["nodes"]) == len(edges)
    assert sum(row["outgoing"] for row in preview["nodes"]) == len(edges)
